"""Diagnostics for the interleaved ALSA stream and its PCM samples."""
import re

import numpy as np

FULL_SCALE = 2**31
# The positive 24-bit rail is left-aligned in the device's 32-bit container.
POSITIVE_RAIL = FULL_SCALE - 256


def channel_metrics(pcm, channels):
    samples = np.frombuffer(pcm, dtype="<i4").reshape(-1, channels)
    values = samples.astype(np.float64)
    rms = np.sqrt(np.mean(values * values, axis=0))
    peak = np.max(np.abs(values), axis=0)
    clipped = np.count_nonzero((samples >= POSITIVE_RAIL) | (samples == -FULL_SCALE), axis=0)

    def dbfs(value):
        return round(float(20 * np.log10(value / FULL_SCALE)), 1) if value else None

    return [{"rms_dbfs": dbfs(r), "peak_dbfs": dbfs(p), "clipped": int(c)}
            for r, p, c in zip(rms, peak, clipped)]


def xrun_info(line):
    if not line.startswith("overrun!!!"):
        return False, None
    match = re.search(r"([0-9.]+) ms", line)
    return True, float(match[1]) if match else None
