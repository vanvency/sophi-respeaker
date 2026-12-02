"""Phase-based direction estimation for the ReSpeaker 6-microphone ring."""
import math
import os

import numpy as np

SAMPLE_RATE = 48_000
CHANNELS = 8
MICROPHONES = 6
MIC_START_CHANNEL = 2
MAX_DELAY_SAMPLES = 12
DIRECTION_OFFSET_DEGREES = float(os.environ.get("DIRECTION_OFFSET_DEGREES", "0"))
LABELS = ("N", "NE", "SE", "S", "SW", "NW")
COORDINATES = tuple((math.cos(math.radians(index * 60)), math.sin(math.radians(index * 60)))
                    for index in range(MICROPHONES))


def _gcc_phat_delay(reference, signal):
    """Return the signed integer delay and normalized correlation for one pair."""
    size = len(reference)
    fft_size = 1 << (size * 2 - 1).bit_length()
    spectrum = np.fft.rfft(signal, fft_size) * np.conj(np.fft.rfft(reference, fft_size))
    spectrum /= np.maximum(np.abs(spectrum), 1e-12)
    correlation = np.fft.irfft(spectrum, fft_size)
    limited = np.concatenate((correlation[-MAX_DELAY_SAMPLES:], correlation[:MAX_DELAY_SAMPLES + 1]))
    delay = int(np.argmax(np.abs(limited)) - MAX_DELAY_SAMPLES)
    if delay >= 0:
        left, right = reference[:size - delay], signal[delay:]
    else:
        left, right = reference[-delay:], signal[:size + delay]
    denominator = math.sqrt(float(np.dot(left, left) * np.dot(right, right)))
    confidence = abs(float(np.dot(left, right)) / denominator) if denominator else 0.0
    return delay, confidence


def estimate_phase_direction(raw_s32, channels=CHANNELS):
    """Estimate a coarse sector from six microphone arrival-time differences."""
    samples = np.frombuffer(raw_s32, dtype=np.int32)
    frame_count = len(samples) // channels
    if frame_count < 64:
        raise ValueError("direction estimate requires at least 64 audio frames")
    microphones = samples[:frame_count * channels].reshape(frame_count, channels)[:, MIC_START_CHANNEL:MIC_START_CHANNEL + MICROPHONES]
    microphones = microphones.astype(np.float64)
    microphones -= microphones.mean(axis=0)
    reference = microphones[:, 0]
    rows, targets, confidences = [], [], []
    for index in range(1, MICROPHONES):
        delay, confidence = _gcc_phat_delay(reference, microphones[:, index])
        if confidence >= 0.20:
            x0, y0 = COORDINATES[0]
            x1, y1 = COORDINATES[index]
            rows.append((x1 - x0, y1 - y0))
            targets.append(delay)
            confidences.append(confidence)
    if len(rows) < 2:
        return {"available": True, "degree": 0, "label": "WAITING", "confidence": 0.0,
                "uncertain": True, "source": "gcc_phat"}
    matrix = np.asarray(rows)
    vector, _, _, _ = np.linalg.lstsq(matrix, np.asarray(targets), rcond=None)
    magnitude = float(np.linalg.norm(vector))
    confidence = round(float(sum(confidences) / len(confidences)), 3)
    if magnitude < 0.5:
        return {"available": True, "degree": 0, "label": "WAITING", "confidence": confidence,
                "uncertain": True, "source": "gcc_phat"}
    degree = (math.degrees(math.atan2(vector[1], vector[0])) + DIRECTION_OFFSET_DEGREES) % 360
    sector = int((degree + 30) // 60) % len(LABELS)
    return {"available": True, "degree": round(degree), "label": LABELS[sector],
            "confidence": confidence, "uncertain": confidence < 0.35, "source": "gcc_phat"}


def angular_delta(target, reference):
    return (target - reference + 180) % 360 - 180


class DirectionTracker:
    """Stabilize GCC-PHAT angles before selecting a pair of LEDs."""

    def __init__(self):
        self.angle = None
        self.led_degree = None
        self.candidate = None
        self.candidate_count = 0
        self.misses = 0

    def update(self, estimate):
        if not estimate["speech_active"]:
            self.__init__()
            return estimate
        if estimate["uncertain"]:
            self.candidate = None
            self.misses += 1
            if self.angle is None or self.misses > 2:
                self.angle = self.led_degree = None
                return estimate
        else:
            self.misses = 0
            degree = estimate["degree"] % 360
            if self.angle is None:
                self.angle = degree
            elif abs(delta := angular_delta(degree, self.angle)) <= 35:
                self.angle = (self.angle + 0.22 * delta) % 360
                self.candidate = None
            else:
                if self.candidate is None or abs(angular_delta(degree, self.candidate)) > 25:
                    self.candidate, self.candidate_count = degree, 1
                else:
                    self.candidate_count += 1
                    self.candidate = (self.candidate + angular_delta(degree, self.candidate)
                                      / self.candidate_count) % 360
                    if self.candidate_count >= 3:
                        self.angle, self.candidate = self.candidate, None
        if self.led_degree is None or abs(angular_delta(self.angle, self.led_degree)) > 21:
            self.led_degree = int(self.angle // 30) * 30 + 15
        sector = int((self.angle + 30) // 60) % len(LABELS)
        return {**estimate, "degree": round(self.angle) % 360, "led_degree": self.led_degree,
                "label": LABELS[sector], "uncertain": False}
