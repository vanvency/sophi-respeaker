"""Opt-in Raspberry Pi benchmarks. Run from the repository root; see docs/algorithm-lab.md."""
import argparse
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path
import resource
import subprocess
import tempfile
import time
import unicodedata
import wave

import numpy as np
from opencc import OpenCC
import webrtcvad

from direction_processing import COORDINATES, estimate_phase_direction

RATE = 16000
CONVERT = OpenCC("t2s.json")


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, timeout=180).stdout


def audio(path, rate=RATE, filters=None):
    args = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path)]
    if filters:
        args += ["-af", filters]
    raw = run(*args, "-ac", "1", "-ar", str(rate), "-f", "s16le", "-")
    return np.frombuffer(raw, dtype="<i2")


def save_wav(path, samples, rate=RATE):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "PCM"))
        stream.writeframes(np.asarray(samples, dtype="<i2").tobytes())


def pairs(directory, limit):
    examples = []
    for path in sorted(directory.glob("*.wav")):
        for suffix in (".gt.json", ".txt"):
            reference = path.with_suffix(suffix)
            if reference.is_file():
                examples.append((path, reference))
                break
    if not examples:
        raise ValueError("expected WAV and GT JSON or TXT pairs with the same basename")
    indices = np.linspace(0, len(examples) - 1, min(len(examples), limit), dtype=int)
    return [examples[index] for index in indices]


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", CONVERT.convert(text)).casefold()
                   if c.isalnum())


def reference_text(path):
    content = path.read_text(encoding="utf-8")
    if path.name.endswith(".gt.json"):
        return "\n".join(segment["text"] for segment in json.loads(content)["segments"])
    return content


def edits(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, a in enumerate(reference, 1):
        current = [i]
        for j, b in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def require(path, label):
    if path is None or not path.is_file():
        raise ValueError(f"{label} file is required")
    return str(path)


def sherpa():
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise ValueError("install sherpa-onnx in the experiment environment") from exc
    return sherpa_onnx


def asr_backend(args, temp):
    if args.engine == "cloud":
        from app import transcribe
        return transcribe
    if args.engine == "whisper":
        model = require(args.model, "Whisper GGML model")

        def whisper(path):
            output = temp / "whisper-result"
            output.with_suffix(".txt").unlink(missing_ok=True)
            run(args.executable, "-m", model, "-l", args.language, "-t", str(args.threads),
                "-f", str(path), "-otxt", "-of", str(output), "-nt", "-np")
            return output.with_suffix(".txt").read_text(encoding="utf-8").strip()
        return whisper
    engine = sherpa()
    if args.engine == "sensevoice":
        recognizer = engine.OfflineRecognizer.from_sense_voice(
            model=require(args.model, "SenseVoice model"), tokens=require(args.tokens, "tokens"),
            language=args.language, use_itn=True, num_threads=args.threads)

        def sensevoice(path):
            stream = recognizer.create_stream()
            stream.accept_waveform(RATE, audio(path).astype(np.float32) / 32768)
            recognizer.decode_stream(stream)
            return stream.result.text
        return sensevoice
    recognizer = engine.OnlineRecognizer.from_transducer(
        tokens=require(args.tokens, "tokens"), encoder=require(args.encoder, "encoder"),
        decoder=require(args.decoder, "decoder"), joiner=require(args.joiner, "joiner"),
        num_threads=args.threads, sample_rate=RATE, feature_dim=80, enable_endpoint_detection=False)

    def zipformer(path):
        stream = recognizer.create_stream()
        samples = audio(path).astype(np.float32) / 32768
        # Feed an online model in 100 ms increments, independent of file duration.
        for offset in range(0, len(samples), RATE // 10):
            stream.accept_waveform(RATE, samples[offset:offset + RATE // 10])
            while recognizer.is_ready(stream):
                recognizer.decode_stream(stream)
        stream.accept_waveform(RATE, np.zeros(RATE // 2, dtype=np.float32))
        stream.input_finished()
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        return recognizer.get_result(stream)
    return zipformer


def rnnoise_pcm(executable, temp, data):
    raw_in = temp / "rnnoise-input.pcm"
    raw_out = temp / "rnnoise-output.pcm"
    raw_in.write_bytes(np.pad(data, (0, -len(data) % 480)).astype("<i2").tobytes())
    run(executable, str(raw_in), str(raw_out))
    return np.fromfile(raw_out, dtype="<i2")[:len(data)]


def asr_input(source, temp, args, rng):
    if not args.noise and args.denoise == "none":
        return audio(source)
    rate = 48000
    speech = audio(source, rate).astype(float) / 32768
    if args.noise:
        noise = rng.normal(size=len(speech))
        if args.noise == "hum":
            t = np.arange(len(speech)) / rate
            noise = .3 * noise + np.sin(2*np.pi*120*t) + .5*np.sin(2*np.pi*240*t)
        gain = np.sqrt(np.dot(speech, speech) / np.dot(noise, noise)) * 10**(-args.snr_db / 20)
        speech += noise * gain
    pcm = np.rint(np.clip(speech, -.999, .999) * 32768).astype("<i2")
    if args.denoise == "rnnoise":
        pcm = rnnoise_pcm(args.rnnoise, temp, pcm)
    mix = temp / "asr-preprocess.wav"
    save_wav(mix, pcm, rate)
    filters = "afftdn=nr=8:nf=-42:tn=1" if args.denoise == "afftdn" else None
    return audio(mix, filters=filters)


def benchmark_asr(args):
    rows = []
    rng = np.random.default_rng(179)
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        engine = asr_backend(args, temp)
        wav_path = temp / "input.wav"
        for source, transcript in pairs(args.dataset, args.limit):
            frontend_start = time.perf_counter()
            samples = asr_input(source, temp, args, rng)
            save_wav(wav_path, samples)
            frontend_seconds = time.perf_counter() - frontend_start
            reference = reference_text(transcript).strip()
            expected = normalized(reference)
            started = time.perf_counter()
            hypothesis = engine(wav_path)
            elapsed = time.perf_counter() - started
            output = normalized(hypothesis)
            row = {"sample": source.stem, "reference_characters": len(expected),
                   "edits": edits(expected, output), "empty": not output,
                   "audio_seconds": len(samples) / RATE, "frontend_seconds": frontend_seconds,
                   "elapsed_seconds": elapsed}
            if args.show_text:
                row.update(reference=reference, hypothesis=hypothesis)
            rows.append(row)
    total_chars = sum(row["reference_characters"] for row in rows)
    if not total_chars:
        raise ValueError("the selected reference transcripts contain no letters or numbers")
    return {"engine": args.engine, "sample_count": len(rows),
            "noise": args.noise, "input_snr_db": args.snr_db if args.noise else None, "denoise": args.denoise,
            "cer": sum(r["edits"] for r in rows) / total_chars,
            "rtf": sum(r["elapsed_seconds"] for r in rows) / sum(r["audio_seconds"] for r in rows),
            "samples": rows}


def labeled_audio(args):
    """Construct reproducible trials with independent synthetic noise and labeled silence."""
    rng = np.random.default_rng(179)
    for source, _ in pairs(args.dataset, args.limit):
        spoken = audio(source, args.rate).astype(float) / 32768
        size = args.rate // 20
        blocks = spoken[:len(spoken) // size * size].reshape(-1, size)
        if not len(blocks):
            raise ValueError(f"sample {source.name} needs at least 50 ms of audio")
        energy = np.mean(blocks * blocks, axis=1)
        active = np.flatnonzero(energy > max(float(np.max(energy)) / 100, 1e-9))
        if not len(active):
            raise ValueError(f"no active audio in {source.name}")
        spoken = blocks[active[0]:active[-1]+1].reshape(-1)[:4 * args.rate]
        speech = np.pad(spoken * (0.025 / np.sqrt(np.mean(spoken**2))), args.rate)
        labels = np.arange(len(speech))
        labels = (labels >= args.rate) & (labels < args.rate + len(spoken))
        t = np.arange(len(speech)) / args.rate
        for noise_type in ("white", "hum"):
            background = rng.normal(size=len(speech))
            if noise_type == "hum":
                background = 0.3 * background + np.sin(2*np.pi*120*t) + 0.5*np.sin(2*np.pi*240*t)
            noise = background * (0.025 / np.sqrt(np.mean(background**2)))
            yield speech, noise, labels, noise_type


def silero_backend(path):
    path = require(path, "Silero ONNX model")
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise ValueError("install onnxruntime in the experiment environment") from exc

    options = ort.SessionOptions()
    options.inter_op_num_threads = options.intra_op_num_threads = 1
    session = ort.InferenceSession(path, sess_options=options, providers=["CPUExecutionProvider"])

    def detect(samples):
        result = np.zeros(len(samples), dtype=bool)
        state = np.zeros((2, 1, 128), dtype=np.float32)
        context = np.zeros((1, 64), dtype=np.float32)
        rate = np.array(RATE, dtype=np.int64)
        for offset in range(0, len(samples), 512):
            frame = samples[offset:offset+512].astype(np.float32)
            window = np.concatenate((context, np.pad(frame, (0, 512-len(frame)))[None, :]), axis=1)
            probability, state = session.run(None, {"input": window, "state": state, "sr": rate})
            result[offset:offset+512] = probability.item() >= 0.5
            context = window[:, -64:]
        return result
    return detect


def timed_vad(args):
    def webrtc(samples):
        frames = (samples * 32768).astype("<i2")
        d = webrtcvad.Vad(2)
        result = np.zeros(len(samples), dtype=bool)
        for i in range(0, len(samples) - 319, 320):
            result[i:i + 320] = d.is_speech(frames[i:i+320].tobytes(), RATE)
        return result

    args.rate = RATE
    backends = {"webrtc": webrtc}
    if args.silero_model:
        backends["silero"] = silero_backend(args.silero_model)
    aggregate = {}
    for name, detect in backends.items():
        tp = fp = fn = tn = 0
        elapsed = duration = 0.0
        for speech, noise, gt, _ in labeled_audio(args):
            started = time.perf_counter()
            pred = detect(speech + noise)
            elapsed += time.perf_counter() - started
            duration += len(gt) / RATE
            tp += int(np.count_nonzero(gt & pred))
            fp += int(np.count_nonzero(~gt & pred))
            fn += int(np.count_nonzero(gt & ~pred))
            tn += int(np.count_nonzero(~gt & ~pred))
        aggregate[name] = {"precision": tp / max(1, tp + fp), "recall": tp / max(1, tp + fn),
                           "false_positive_rate": fp / max(1, fp + tn), "rtf": elapsed / duration}
    return aggregate


def aligned_score(reference, estimate, rate):
    margin = rate // 20
    mid = reference[margin:-margin]
    fft_size = 1 << (len(mid) + len(estimate) - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(estimate, fft_size) * np.conj(np.fft.rfft(mid, fft_size)), fft_size)
    shift = np.argmax(corr[:2 * margin + 1])
    predicted = estimate[shift:shift+len(mid)]
    a = mid - mid.mean()
    b = predicted - predicted.mean()
    target = a * (np.dot(a, b) / np.dot(a, a))
    return float(10 * np.log10(max(1e-15, np.dot(target, target)) / max(1e-15, np.sum((b-target)**2))))


def benchmark_denoise(args):
    args.rate = 48000
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory)/"input.wav"
        for speech, noise, _, noise_type in labeled_audio(args):
            data = np.rint(np.clip(speech + noise, -.999, .999) * 32768).astype("<i2")
            save_wav(source, data, args.rate)
            started = time.perf_counter()
            fft = audio(source, args.rate, "afftdn=nr=8:nf=-42:tn=1")
            filters = {"afftdn": (fft, time.perf_counter() - started)}
            if args.rnnoise:
                started = time.perf_counter()
                estimated = rnnoise_pcm(args.rnnoise, Path(directory), data)
                filters["rnnoise"] = (estimated, time.perf_counter() - started)
            target = aligned_score(speech, speech+noise, args.rate)
            for method, (estimated, elapsed) in filters.items():
                normalized_audio = np.pad(estimated.astype(float) / 32768,
                                          (0, max(0, len(speech)-len(estimated))))[:len(speech)]
                rows.append({"method": method, "noise": noise_type,
                             "si_sdr_gain_db": aligned_score(speech, normalized_audio, args.rate)-target,
                             "rtf": elapsed / (len(speech) / args.rate)})
    return {"runs": rows,
            "median_by_method_and_noise": {
                method: {noise: float(np.median([r["si_sdr_gain_db"] for r in rows
                                                 if r["method"] == method and r["noise"] == noise]))
                         for noise in ("white", "hum")}
                for method in sorted({r["method"] for r in rows})}}


def angle_error(target, predicted):
    return abs((target - predicted + 180) % 360 - 180)


def benchmark_array(args):
    rng = np.random.default_rng(179)
    coords = np.array(COORDINATES)
    pairs6 = list(combinations(range(6), 2))
    grid = np.arange(360)
    angles = np.deg2rad(grid)
    expected = -5 * np.column_stack((np.cos(angles), np.sin(angles))) @ coords.T
    axis = np.arange(4800)

    def delay(samples, offset):
        return np.interp(axis-offset, axis, samples, left=0, right=0)

    excerpts = []
    for path, _ in pairs(args.dataset, 3):
        samples = audio(path, 48000).astype(float) / 32768
        frames = samples[:len(samples)//len(axis)*len(axis)].reshape(-1, len(axis))
        for index in np.argsort(np.mean(frames**2, axis=1))[-8:]:
            selected = frames[index]
            excerpts.append(selected * (.015 / max(1e-9, np.sqrt(np.mean(selected**2)))))
    if len(excerpts) < 2:
        raise ValueError("array benchmark needs at least two 100 ms speech excerpts")

    groups = {}
    for kind in ("independent_noise", "interference_and_reflection"):
        records = []
        times = [[], [], []]
        for direction in range(0, 360, 15):
            target = excerpts[direction // 15 % len(excerpts)]
            desired = np.column_stack([delay(target, dt) for dt in expected[direction]])
            noise = rng.normal(0, .012 if kind == "independent_noise" else .002, desired.shape)
            if kind == "interference_and_reflection":
                source = .8 * excerpts[(direction // 15 + 9) % len(excerpts)]
                noise += np.column_stack([delay(source, dt) for dt in expected[(direction+105)%360]])
                echo = .6 * delay(target, 1440)
                noise += np.column_stack([delay(echo, dt) for dt in expected[(direction-65)%360]])
            mix = desired + noise
            interleaved = np.zeros((len(axis), 8), dtype="<i4")
            interleaved[:,2:] = (mix * 2**31).astype("<i4")
            started = time.perf_counter()
            estimate = estimate_phase_direction(interleaved.tobytes())
            times[0].append((time.perf_counter() - started) * 1000)
            started = time.perf_counter()
            fft = np.fft.rfft((mix * np.hanning(len(axis))[:,None]).T, 16384)
            scores = np.zeros(360)
            lags = np.arange(-12, 13)
            for i, j in pairs6:
                cross = fft[j] * fft[i].conj()
                corr = np.fft.irfft(cross / np.maximum(abs(cross), 1e-12), 16384)[lags]
                scores += np.interp(expected[:,j]-expected[:,i], lags, corr)
            best = int(np.argmax(scores))
            times[1].append((time.perf_counter() - started) * 1000)

            def beam(samples):
                return np.mean([delay(samples[:, i], -dt) for i,dt in enumerate(expected[best])], axis=0)

            def power(a):
                return float(np.mean(a[32:-32]**2))

            started = time.perf_counter()
            beam(mix)
            times[2].append((time.perf_counter() - started) * 1000)
            gain = 10*np.log10(power(beam(desired))/power(beam(noise))*power(noise[:,2])/power(desired[:,2]))
            records.append((angle_error(direction, estimate["degree"]+180), angle_error(direction, best), gain,
                            estimate["uncertain"]))
        groups[kind] = {name: float(np.median(np.array(records)[:,i]))
                        for i,name in enumerate(("gcc_180_corrected_error_deg","srp_error_deg","delay_sum_gain_db"))}
        groups[kind]["gcc_uncertain"] = sum(record[-1] for record in records)
        groups[kind]["p95_ms"] = {name: float(np.percentile(timing, 95))
                                  for name, timing in zip(("gcc", "srp", "delay_sum"), times)}
    return groups


def diarization_error(reference, predicted, duration):
    """Frame-level DER at 20 ms, including overlaps and without a boundary collar."""
    centers = np.arange(0.01, duration, 0.02)

    def activity(turns):
        speakers = list(dict.fromkeys(t["speaker"] for t in turns))
        active = np.zeros((len(centers), len(speakers)), dtype=np.int64)
        for turn in turns:
            start, end = turn["start"], turn["end"]
            if not 0 <= start < end <= duration + .02:
                raise ValueError("speaker segment outside the audio duration")
            active[(centers >= start) & (centers < end), speakers.index(turn["speaker"])] = 1
        return active

    ref, pred = activity(reference), activity(predicted)
    overlap = ref.T @ pred
    if overlap.shape[0] > overlap.shape[1]:
        overlap = overlap.T
    n, m = overlap.shape
    if m > 12:
        raise ValueError("the DER evaluator supports at most 12 speakers")

    @lru_cache(maxsize=None)
    def score(row, used):
        if row == n:
            return 0
        return max(int(overlap[row, col]) + score(row + 1, used | (1 << col))
                   for col in range(m) if not used & (1 << col))

    ref_count, pred_count = ref.sum(axis=1), pred.sum(axis=1)
    reference_frames = int(ref_count.sum())
    if not reference_frames:
        raise ValueError("the DER reference has no speech")
    missed = int(np.maximum(0, ref_count - pred_count).sum())
    false_alarm = int(np.maximum(0, pred_count - ref_count).sum())
    confused = int(np.minimum(ref_count, pred_count).sum()) - score(0, 0)
    return {"der": (missed + false_alarm + confused) / reference_frames,
            "miss_seconds": missed * .02, "false_alarm_seconds": false_alarm * .02,
            "confusion_seconds": confused * .02}


def diarize(args):
    engine = sherpa()
    segmentation = engine.OfflineSpeakerSegmentationModelConfig(
        pyannote=engine.OfflineSpeakerSegmentationPyannoteModelConfig(
            model=require(args.segmentation, "speaker segmentation model")))
    embedding = engine.SpeakerEmbeddingExtractorConfig(model=require(args.embedding, "speaker embedding model"))
    clustering = engine.FastClusteringConfig(num_clusters=args.speakers)
    cfg = engine.OfflineSpeakerDiarizationConfig(
        segmentation=segmentation, embedding=embedding, clustering=clustering)
    if not cfg.validate():
        raise ValueError("invalid speaker diarization configuration")
    pipeline = engine.OfflineSpeakerDiarization(cfg)
    rate = pipeline.sample_rate
    samples = audio(args.audio, rate).astype(np.float32) / 32768
    duration = len(samples) / rate
    started = time.perf_counter()
    result = pipeline.process(samples)
    segments = [{"start": row.start, "end": row.end, "speaker": row.speaker} for row in result.sort_by_start_time()]
    report = {"rtf": (time.perf_counter() - started) / duration, "segments": segments}
    if args.reference:
        reference = json.loads(args.reference.read_text(encoding="utf-8"))
        report.update(diarization_error(reference, segments, duration))
    return report


def headline_summary(args):
    import app
    if not args.cloud:
        app.LLM_BASE_URL = args.endpoint.rstrip("/")
        app.LLM_MODEL = args.name
        app.LLM_API_KEY = ""
    if not app.LLM_BASE_URL or not app.LLM_MODEL:
        raise ValueError("configure LLM_BASE_URL and LLM_MODEL for the cloud baseline")
    transcript = args.transcript.read_text(encoding="utf-8")
    started = time.perf_counter()
    text = app.summarize(transcript)
    return {"elapsed_seconds": time.perf_counter() - started, "summary": text}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="task", required=True)
    for name, operation in (("asr", benchmark_asr), ("vad", timed_vad), ("denoise", benchmark_denoise)):
        sub = commands.add_parser(name)
        sub.add_argument("dataset", type=Path)
        sub.add_argument("--limit", type=int, default=5)
        sub.set_defaults(operation=operation)
    asr = commands.choices["asr"]
    asr.add_argument("--engine", choices=("cloud","sensevoice","zipformer","whisper"), default="cloud")
    asr.add_argument("--language", default="zh")
    asr.add_argument("--threads", type=int, default=2)
    asr.add_argument("--executable", default="whisper-cli")
    asr.add_argument("--show-text", action="store_true", help="include reference and hypothesis in the report")
    asr.add_argument("--noise", choices=("white", "hum"))
    asr.add_argument("--snr-db", type=float, default=0)
    asr.add_argument("--denoise", choices=("none", "afftdn", "rnnoise"), default="none")
    asr.add_argument("--rnnoise", help="path to rnnoise_demo for --denoise rnnoise")
    for flag in ("model","tokens","encoder","decoder","joiner"):
        asr.add_argument(f"--{flag}", type=Path)
    commands.choices["vad"].add_argument("--silero-model",type=Path)
    commands.choices["denoise"].add_argument("--rnnoise",help="path to the official rnnoise_demo binary")
    array = commands.add_parser("array")
    array.add_argument("dataset", type=Path)
    array.set_defaults(operation=benchmark_array)
    speakers = commands.add_parser("diarize")
    speakers.add_argument("audio",type=Path)
    speakers.add_argument("--segmentation",type=Path,required=True)
    speakers.add_argument("--embedding",type=Path,required=True)
    speakers.add_argument("--speakers", type=int, default=-1)
    speakers.add_argument("--reference", type=Path, help="JSON list of start/end/speaker objects")
    speakers.set_defaults(operation=diarize)
    summary = commands.add_parser("summary")
    summary.add_argument("transcript",type=Path)
    summary.add_argument("--endpoint",default="http://127.0.0.1:8091/v1")
    summary.add_argument("--name", default="qwen2.5-1.5b")
    summary.add_argument("--cloud", action="store_true")
    summary.set_defaults(operation=headline_summary)
    args = parser.parse_args()
    if hasattr(args, "limit") and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.task == "asr" and args.denoise == "rnnoise" and not args.rnnoise:
        parser.error("--denoise rnnoise requires --rnnoise")
    if args.task == "asr" and args.threads < 1:
        parser.error("--threads must be at least 1")
    try:
        result = args.operation(args)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"benchmark failed: {exc}\n")
    peak = max(resource.getrusage(kind).ru_maxrss for kind in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN))
    print(json.dumps({"task":args.task,"process_peak_rss_kib":peak,"result":result},ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
