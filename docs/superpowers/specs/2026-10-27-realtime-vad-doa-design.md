# Realtime VAD and Direction Design

## Goal

Use speech activity, rather than a fixed absolute audio level, to decide when the
ReSpeaker shows a source direction and when audio is eligible for transcription.

## Chosen approach

Use WebRTC VAD on 20 ms, mono, 16 kHz PCM frames. It is small enough for the
Raspberry Pi 3 and is well suited to real-time speech gating. A short hangover
window keeps speech active across normal word gaps.

Direction estimation remains isolated from the VAD. It consumes the original
six microphone channels and uses GCC-PHAT time-delay estimates, which are less
sensitive to equal microphone amplitudes than the existing RMS comparison.

## Pipeline

1. Capture the existing 8-channel, 48 kHz raw stream.
2. For each 100 ms live window, create a 16 kHz mono analysis signal and run
   WebRTC VAD over five 20 ms frames.
3. If VAD detects speech (or its hangover is active), estimate DOA from the
   six raw microphone channels and display the two red LEDs for that direction.
4. If VAD finds no speech, mark the direction uncertain and show the existing
   full dim-red ring.
5. At chunk boundaries, only enqueue audio for ASR when the chunk contains
   speech. Silent chunks are recorded for diagnostics but are not sent to the
   model.

## API and observability

The live direction object will include `speech_active`, `speech_frames`, and
the direction-estimation source. Trace events will state when a chunk is
skipped because VAD found no speech. This makes it possible to distinguish
audio capture, VAD, direction, and ASR issues in the dashboard.

The dashboard's latest-ASR area will display the multipart audio body size,
queue wait, model request latency, end-to-end latency, and real-time factor.
The same body size and timing fields are included in both successful and
failed ASR request events.

## Failure handling

If VAD cannot initialize, capture continues with direction marked uncertain;
the UI and event stream report the error. Existing start/stop and asynchronous
ASR behavior remain unchanged.

## Tests

Tests cover conversion into VAD-compatible frames, speech activity hysteresis,
silent-chunk ASR suppression, and LED behavior for active versus inactive
speech. Existing capture and LED-direction tests remain part of the suite.
