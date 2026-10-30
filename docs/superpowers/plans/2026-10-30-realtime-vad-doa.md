# Realtime VAD, Direction, and ASR Metrics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Detect real speech in the ReSpeaker stream before showing direction or sending a clip to ASR, and expose the latest ASR request size and timing in the dashboard.

**Architecture:** A small `speech_analysis.py` module turns each 100 ms 8-channel S32 window into 16 kHz mono PCM and applies WebRTC VAD in five 20 ms frames with a short hangover. `app.py` keeps capture/queue ownership, attaches VAD metadata to live state and clip jobs, suppresses silent jobs, and records request bytes/timings. Direction becomes eligible only while speech is active; the initial phase estimator stays isolated behind one function so GCC-PHAT can replace the energy estimate without changing the UI contract.

**Tech Stack:** Python 3.9, `webrtcvad`, standard-library `audioop`, Flask, existing ALSA/FFmpeg/curl pipeline, browser JavaScript.

---

### Task 1: Add a testable WebRTC VAD adapter

**Files:**
- Create: `speech_analysis.py`
- Create: `tests/test_speech_analysis.py`
- Modify: `requirements.txt`

- [ ] **Step 1: Write failing frame-conversion and VAD tests**

```python
import unittest
from array import array

from speech_analysis import SpeechActivity, mono_s16le_16khz


class SpeechAnalysisTests(unittest.TestCase):
    def test_mono_converter_downmixes_six_s32_channels_to_16khz_s16(self):
        frames = array("i", [1_000_000, 1_000_000, 1_000_000, 1_000_000,
                             1_000_000, 1_000_000, 0, 0] * 480)
        pcm = mono_s16le_16khz(frames.tobytes())

        self.assertEqual(len(pcm), 320)  # 10 ms at 16 kHz, 16-bit mono

    def test_silence_has_no_active_vad_frames(self):
        detector = SpeechActivity(mode=2, hangover_windows=0)

        result = detector.analyse(bytes(48_000 * 8 * 4 // 10))

        self.assertFalse(result["speech_active"])
        self.assertEqual(result["speech_frames"], 0)

    def test_hangover_keeps_speech_active_for_one_window(self):
        detector = SpeechActivity(mode=2, hangover_windows=1)
        detector._vad = type("Voice", (), {"is_speech": lambda *_: True})()
        self.assertTrue(detector.analyse(bytes(48_000 * 8 * 4 // 10))["speech_active"])
        detector._vad = type("Silence", (), {"is_speech": lambda *_: False})()

        self.assertTrue(detector.analyse(bytes(48_000 * 8 * 4 // 10))["speech_active"])
```

- [ ] **Step 2: Run the test and verify it fails because `speech_analysis` does not exist**

Run: `python3 -m unittest tests.test_speech_analysis -v`

Expected: import failure for `speech_analysis`.

- [ ] **Step 3: Add the minimal dependency declaration and VAD adapter**

```text
# requirements.txt
webrtcvad==2.0.10
```

```python
# speech_analysis.py
import audioop
from array import array
import webrtcvad

INPUT_RATE, INPUT_CHANNELS, OUTPUT_RATE = 48_000, 8, 16_000

def mono_s16le_16khz(raw_s32):
    samples = array("i")
    samples.frombytes(raw_s32)
    mixed = array("i", (sum(samples[offset:offset + 6]) // 6
                        for offset in range(0, len(samples), INPUT_CHANNELS)))
    mono16 = audioop.lin2lin(mixed.tobytes(), 4, 2)
    return audioop.ratecv(mono16, 2, 1, INPUT_RATE, OUTPUT_RATE, None)[0]

class SpeechActivity:
    def __init__(self, mode=2, hangover_windows=5):
        self._vad = webrtcvad.Vad(mode)
        self._hangover = 0
        self._hangover_windows = hangover_windows

    def analyse(self, raw_s32):
        pcm = mono_s16le_16khz(raw_s32)
        frame_bytes = 640
        active = sum(self._vad.is_speech(pcm[i:i + frame_bytes], OUTPUT_RATE)
                     for i in range(0, len(pcm) - frame_bytes + 1, frame_bytes))
        self._hangover = self._hangover_windows if active else max(0, self._hangover - 1)
        return {"speech_active": bool(active or self._hangover), "speech_frames": active}
```

- [ ] **Step 4: Install and verify the focused tests pass**

Run: `python3 -m pip install --user -r requirements.txt && python3 -m unittest tests.test_speech_analysis -v`

Expected: all three tests pass. If compilation is required, install `build-essential` before retrying the same command.

- [ ] **Step 5: Commit the adapter**

```bash
git add requirements.txt speech_analysis.py tests/test_speech_analysis.py
git commit -m "Add realtime WebRTC speech activity detection"
```

### Task 2: Add phase-based direction estimation

**Files:**
- Modify: `tests/test_direction.py`
- Create: `direction_processing.py`

- [ ] **Step 1: Write failing phase-direction tests**

```python
from direction_processing import estimate_phase_direction

def test_phase_estimator_returns_unknown_for_identical_channels(self):
    pcm = array("i", [1_000] * 8 * 480).tobytes()

    result = estimate_phase_direction(pcm)

    self.assertTrue(result["uncertain"])
    self.assertEqual(result["source"], "gcc_phat")

def test_phase_estimator_returns_a_sector_for_delayed_channels(self):
    signal = [0 if sample < 20 else sample * 1_000 for sample in range(480)]
    frames = array("i")
    for sample in range(480):
        frames.extend([signal[max(0, sample - delay)]
                       for delay in (0, 2, 4, 4, 2, 0)] + [0, 0])
    result = estimate_phase_direction(frames.tobytes())

    self.assertFalse(result["uncertain"])
    self.assertIn(result["label"], {"N", "NE", "SE", "S", "SW", "NW"})
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `python3 -m unittest tests.test_direction -v`

Expected: import failure for `direction_processing`.

- [ ] **Step 3: Implement bounded GCC-PHAT direction estimation**

```python
def estimate_phase_direction(raw_s32, channels=8, sample_rate=48_000):
    """Search +/-12 samples of delay on microphone pairs and fit a 2-D arrival vector."""
    # Extract channels 0..5, remove their means, and find the maximum
    # normalized cross-correlation lag for pairs (0, 1), (0, 2), ... (0, 5).
    # Fit the known circular-array microphone coordinates with a 2x2
    # least-squares solve, convert atan2(y, x) to a degree/label result, and
    # mark it uncertain if fewer than two reliable pair correlations exist.
```

Use a maximum lag of 12 samples (about 25 cm acoustic path at 48 kHz), expose
the best correlation as `confidence`, and apply `DIRECTION_OFFSET_DEGREES`
when mapping the physical array orientation to dashboard labels.

- [ ] **Step 4: Run focused direction tests**

Run: `python3 -m unittest tests.test_direction -v`

Expected: existing LED contracts and the two phase-direction tests pass.

- [ ] **Step 5: Commit the direction estimator**

```bash
git add direction_processing.py tests/test_direction.py
git commit -m "Estimate ReSpeaker direction from microphone phase"
```

### Task 3: Gate live direction and ASR jobs on speech activity

**Files:**
- Modify: `app.py:14-100,160-305`
- Modify: `tests/test_live_meter.py`

- [ ] **Step 1: Write failing VAD-gating and ASR-report tests**

```python
def test_live_snapshot_marks_direction_uncertain_without_speech(self):
    app.speech_activity = type("VAD", (), {"analyse": lambda *_: {"speech_active": False, "speech_frames": 0}})()

    snapshot = app.live_audio_snapshot(array("i", [100_000_000] * 8 * 480).tobytes())

    self.assertTrue(snapshot["direction"]["uncertain"])
    self.assertEqual(snapshot["direction"]["reason"], "no_speech")

def test_asr_report_carries_request_bytes(self):
    report = app.asr_report("clip.wav", 12_345, 0.4, 5.0, 1.1, "ok")

    self.assertEqual(report["request_bytes"], 12_345)
    self.assertEqual(report["latency_s"], 1.1)
```

- [ ] **Step 2: Run focused tests and verify they fail**

Run: `python3 -m unittest tests.test_live_meter -v`

Expected: missing VAD-gated behavior and missing `asr_report` helper.

- [ ] **Step 3: Wire VAD and phase direction through capture**

```python
from direction_processing import estimate_phase_direction
from speech_analysis import SpeechActivity

speech_activity = SpeechActivity()

def live_audio_snapshot(pcm, channels=8):
    activity = speech_activity.analyse(pcm)
    direction = estimate_phase_direction(pcm, channels)
    direction.update(activity)
    if not activity["speech_active"]:
        direction.update(uncertain=True, reason="no_speech")
    else:
        direction["reason"] = "speech_direction" if not direction["uncertain"] else "ambiguous"
    return {"levels": levels, "direction": direction}

def asr_report(file_name, request_bytes, queue_wait_s, pipeline_started, latency_s, status):
    return {"file": file_name, "request_bytes": request_bytes,
            "queue_wait_s": queue_wait_s, "latency_s": latency_s, "status": status,
            "end_to_end_s": round(time.monotonic() - pipeline_started, 3)}
```

When a five-second chunk closes, accumulate `speech_active` from its 50 live windows. Enqueue only if at least one window is speech-active; otherwise add `event(clip, "asr_skip", "no_speech", speech_windows=0)`. Preserve raw WAV capture for diagnostics. Pass `asr_wav.stat().st_size` in the queue item, put it in `state["asr"]["in_flight"]`, the completed/failed report, and `asr_request` events.

- [ ] **Step 4: Run all backend tests**

Run: `python3 -m unittest discover -s tests -v`

Expected: all existing tests plus the new VAD and request-metric tests pass.

- [ ] **Step 5: Commit the pipeline change**

```bash
git add app.py tests/test_live_meter.py tests/test_direction.py
git commit -m "Gate direction and ASR on detected speech"
```

### Task 4: Display VAD state and latest ASR request metrics

**Files:**
- Modify: `templates/index.html`
- Create: `tests/test_dashboard_metrics.py`

- [ ] **Step 1: Write a failing template-contract test**

```python
import unittest
from pathlib import Path

class DashboardMetricTests(unittest.TestCase):
    def test_dashboard_displays_request_body_and_latency_fields(self):
        html = Path("templates/index.html").read_text()

        self.assertIn('id="requestBytes"', html)
        self.assertIn('a.last?.request_bytes', html)
        self.assertIn('a.last?.latency_s', html)
        self.assertIn('speech_frames', html)
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `python3 -m unittest tests.test_dashboard_metrics -v`

Expected: missing request-byte field and speech activity rendering.

- [ ] **Step 3: Add dashboard fields without changing the existing polling cadence**

```html
<div class="metric"><span class="tag">REQUEST BODY</span><b id="requestBytes">—</b></div>
```

```javascript
requestBytes.textContent=a.last?.request_bytes?`${(a.last.request_bytes/1024).toFixed(1)} KiB`:'—';
request.textContent=a.in_flight
  ? `REQUEST IN FLIGHT: ${a.in_flight.file} · ${a.in_flight.request_bytes} B`
  : (a.last ? `LAST: ${a.last.status.toUpperCase()} · ${a.last.file} · ${a.last.request_bytes} B · model ${a.last.latency_s}s` : 'No ASR request yet.');
directionDetail.textContent=d.speech_active
  ? `${directionText(d)} · VAD ${d.speech_frames}/5 frames`
  : 'no speech detected — direction withheld';
```

Add `request_bytes` to `eventDetail` so the pipeline trace shows the same request size on queued, started, successful, and failed calls.

- [ ] **Step 4: Run UI contract and full tests**

Run: `python3 -m unittest tests.test_dashboard_metrics -v && python3 -m unittest discover -s tests -v`

Expected: template contract and all backend tests pass.

- [ ] **Step 5: Commit the dashboard update**

```bash
git add templates/index.html tests/test_dashboard_metrics.py
git commit -m "Show ASR request size and VAD metrics"
```

### Task 5: Deploy and validate on Pi-185

**Files:**
- Modify: `README.md` only if one exists; otherwise no source-file change.

- [ ] **Step 1: Install the locked runtime dependency**

Run: `cd /home/pi/respeaker-meeting-agent/web && python3 -m pip install --user -r requirements.txt`

Expected: `webrtcvad` imports successfully under the same `python3` used by the web service.

- [ ] **Step 2: Merge, restart, and check state**

Run:

```bash
git -C /home/pi/respeaker-meeting-agent/web merge --ff-only feature/dashboard-direction
pkill -f '^python3 app.py$' || true
cd /home/pi/respeaker-meeting-agent/web
nohup python3 app.py > web.log 2>&1 </dev/null &
curl --noproxy '*' --fail --silent http://172.16.251.185:8080/api/state
```

Expected: HTTP 200 and a live state object containing VAD fields.

- [ ] **Step 3: Exercise silence and speech**

Run: start recording through `POST /api/start`, observe one quiet window and one spoken window in `GET /api/state`, then stop with `POST /api/stop`.

Expected: quiet windows report `speech_active: false`, `reason: "no_speech"`, and no `asr_request`; spoken windows report `speech_active: true`, display two directional LEDs only when direction confidence is sufficient, and the latest ASR record includes non-zero `request_bytes` and `latency_s`.

- [ ] **Step 4: Push and verify the deployed revision**

Run:

```bash
git -C /home/pi/respeaker-meeting-agent/web push origin master
git -C /home/pi/respeaker-meeting-agent/web status --short
git -C /home/pi/respeaker-meeting-agent/web log -1 --oneline
```

Expected: push succeeds, status is empty, and the displayed commit is the deployed revision.
