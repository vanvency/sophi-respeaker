"""Run every case in a local ASR manifest and report character-weighted accuracy."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import numpy as np

from algorithm_lab import RATE, audio, edits, normalized, save_wav
from speech_analysis import SpeechActivity, frame_speech_power
from transcription_segments import FRAME_MS, SpeechSegmenter, trim_overlap


def local_file(root, name):
    path = root / name
    if Path(name).is_absolute() or not path.resolve().is_relative_to(root):
        raise ValueError(f"path outside the dataset: {name}")
    if not path.is_file():
        raise ValueError(f"missing dataset file: {name}")
    return path


def load_cases(manifest):
    root = manifest.resolve().parent
    ids = set()
    cases = []
    for number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), 1):
        try:
            case = json.loads(line)
            case_id, group, mode = (case[key] for key in ("id", "group", "input"))
            if (not isinstance(case_id, str) or not case_id or case_id in ids
                    or not isinstance(group, str) or not group or mode not in {"clips", "mix", "respeaker"}):
                raise ValueError("invalid or duplicate id, group or input")
            source = local_file(root, case["audio"])
            gt = local_file(root, case["reference"])
            if source.suffix not in {".wav", ".mp3"} or gt != source.with_suffix(".gt.json"):
                raise ValueError("audio and GT must have the same directory and basename")
            reference = json.loads(gt.read_text(encoding="utf-8"))
            annotation = reference["annotation"]
            if annotation not in {"published", "local_unverified", "automatic_edited"} or not reference["source"]:
                raise ValueError("invalid annotation provenance")
            segments = reference["segments"]
            previous_end = previous_start = 0
            for segment in segments:
                start, end, phrase = (segment[key] for key in ("start", "end", "text"))
                if (not math.isfinite(start) or not math.isfinite(end) or start < previous_start
                        or end <= start or not normalized(phrase)):
                    raise ValueError("invalid segment order, times or text")
                if mode == "clips" and (start < previous_end or end - start > 25):
                    raise ValueError("clip intervals must be non-overlapping and at most 25 seconds long")
                previous_start, previous_end = start, end
            if not segments:
                raise ValueError("empty reference")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{manifest}:{number}: {exc}") from exc
        cases.append((case, source, reference))
        ids.add(case_id)
    if not cases:
        raise ValueError("manifest is empty")
    return cases


def mix_windows(samples):
    """Cut long meeting mixes near pauses, independently of reference boundaries."""
    start = 0
    while len(samples) - start > 25 * RATE:
        window_start, window_end = start + 16 * RATE, start + 23 * RATE
        frames = samples[window_start:window_end].reshape(-1, RATE // 10).astype(np.float32)
        quietest = int(np.argmin(np.mean(frames * frames, axis=1)))
        end = window_start + quietest * (RATE // 10) + RATE // 20
        yield start, end
        start = end
    yield start, len(samples)


def respeaker_transcript(source, directory):
    import app

    detector = SpeechActivity(quiet_rms=app.ASR_VAD_QUIET_RMS)
    segmenter = SpeechSegmenter(app.VAD_RAW_BYTES)
    pcm_frames = app.VAD_FRAME_SAMPLES
    raw = directory / "capture.wav"
    previous, transcript, requests = "", [], 0

    def transcribe(segment):
        nonlocal previous, requests
        app.write_pcm_wav(raw, segment.pcm)
        prepared = app.make_asr_audio(raw)
        text = app.transcribe_final(raw, prepared, (segment.end - segment.start) * FRAME_MS / 1000, {})
        transcript.append(trim_overlap(previous, text) if segment.overlap else text)
        previous = text
        requests += 1

    with wave.open(str(source), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (
                app.CHANNELS, app.SAMPLE_WIDTH, app.SAMPLE_RATE):
            raise ValueError("ReSpeaker input must be 8-channel, 48 kHz, signed 32-bit PCM")
        while data := stream.readframes(pcm_frames * 5):
            usable = len(data) // app.VAD_RAW_BYTES * app.VAD_RAW_BYTES
            block = data[:usable]
            if not block:
                break
            flags = detector.classify_frames(block)
            powers = frame_speech_power(block) if app.ASR_AUDIO_PROFILE == "enhanced" else [None] * len(flags)
            for index, (speech, power) in enumerate(zip(flags, powers)):
                offset = index * app.VAD_RAW_BYTES
                if segment := segmenter.push(block[offset:offset + app.VAD_RAW_BYTES], speech, power):
                    transcribe(segment)
        if segment := segmenter.finish():
            transcribe(segment)
        duration = stream.getnframes() / stream.getframerate()
    return "\n".join(transcript), requests, duration


def score_case(case, source, reference, directory):
    from app import transcribe

    segments = reference["segments"]
    expected = "\n".join(segment["text"] for segment in segments)
    if case["input"] == "respeaker":
        hypothesis, segments_sent, duration = respeaker_transcript(source, directory)
    else:
        samples = audio(source)
        duration = len(samples) / RATE
        windows = ((round(row["start"] * RATE), round(row["end"] * RATE)) for row in segments)
        if case["input"] == "mix":
            windows = mix_windows(samples)
        path = directory / "input.wav"
        results = []
        for start, end in windows:
            if start >= len(samples):
                raise ValueError(f"interval starts outside the audio: {source}")
            save_wav(path, samples[start:end])
            results.append(transcribe(path))
        hypothesis, segments_sent = "\n".join(results), len(results)
    if max(row["end"] for row in segments) > duration + 0.05:
        raise ValueError(f"reference exceeds audio duration: {source}")
    canonical_reference = normalized(expected)
    return {"id": case["id"], "group": case["group"], "input": case["input"],
            "annotation": reference["annotation"], "audio_seconds": duration,
            "asr_segments": segments_sent, "reference_characters": len(canonical_reference),
            "edits": edits(canonical_reference, normalized(hypothesis)),
            "reference": expected, "hypothesis": hypothesis}


def totals(rows):
    characters = sum(row["reference_characters"] for row in rows)
    errors = sum(row["edits"] for row in rows)
    return {"cases": len(rows), "reference_characters": characters, "edits": errors,
            "cer": errors / characters, "character_accuracy": 1 - errors / characters}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        cases = load_cases(args.manifest)
        if args.validate_only:
            print(f"{len(cases)} valid ASR cases")
            return
        groups = defaultdict(list)
        rows = []
        with tempfile.TemporaryDirectory(prefix="sophi-asr-benchmark-") as work:
            for index, (case, source, reference) in enumerate(cases, 1):
                try:
                    row = score_case(case, source, reference, Path(work))
                except (OSError, ValueError, subprocess.SubprocessError, wave.Error) as exc:
                    raise ValueError(f"{case['id']}: {exc}") from exc
                groups[row["group"]].append(row)
                rows.append(row)
                print(f"{index}/{len(cases)} {case['id']}", file=sys.stderr)
        from app import ASR_AUDIO_PROFILE, ASR_MODEL

        report = {"generated_at": datetime.now(timezone.utc).isoformat(),
                  "model": ASR_MODEL, "respeaker_profile": ASR_AUDIO_PROFILE,
                  "overall": totals(rows), "groups": {name: totals(batch) for name, batch in groups.items()},
                  "cases": rows}
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(payload, encoding="utf-8")
        print(payload, end="")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
