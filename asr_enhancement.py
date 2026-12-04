"""Spatial speech enhancement for the six ReSpeaker microphones."""
import subprocess
import wave

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

RATE = 16000
FFT_SIZE = 512
HOP = 128
WINDOW = np.sqrt(np.hanning(FFT_SIZE)).astype(np.float32)
FREQUENCIES = np.fft.rfftfreq(FFT_SIZE, 1 / RATE)
SPEECH_BAND = (FREQUENCIES >= 750) & (FREQUENCIES < 4400)
EQ_REFERENCE_BAND = (FREQUENCIES > 700) & (FREQUENCIES < 1600)
BAND_LIMIT = np.minimum(1, (FREQUENCIES / 150) ** 3) * np.minimum(
    1, (7500 / np.maximum(FREQUENCIES, 1)) ** 8)


def covariance(spectrum, mask):
    selected = spectrum[mask]
    return np.einsum("tfi,tfj->fij", selected, selected.conj(), optimize=True) / len(selected)


def enhance_mics(samples, minimum_variance=False):
    """Suppress shared and directional noise while retaining the speech phase."""
    if len(samples) < 2 * RATE:
        return None
    padding = FFT_SIZE + (-len(samples) % HOP)
    padded = np.pad(samples, ((FFT_SIZE, padding), (0, 0)))
    blocks = sliding_window_view(padded, FFT_SIZE, axis=0)[::HOP]
    spectrum = np.fft.rfft(blocks * WINDOW, axis=-1).transpose(0, 2, 1)
    channel_power = np.sum(np.abs(spectrum[:, SPEECH_BAND]) ** 2, axis=1)
    low, high = np.quantile(channel_power, [0.2, 0.9], axis=0)
    best = int(np.argmax(high - low))
    voice = channel_power[:, best]
    quiet_level, speech_level = np.quantile(voice, [0.18, 0.65])
    if speech_level <= 0 or speech_level <= 2 * quiet_level:
        return None

    quiet = voice <= quiet_level
    voiced = voice >= speech_level
    noise = covariance(spectrum, quiet)
    signal = covariance(spectrum, voiced) - noise
    trace = np.trace(noise, axis1=1, axis2=2).real
    loading = np.maximum(2e-9, 0.035 * trace)
    regularized = noise + loading[:, None, None] * np.eye(samples.shape[1])
    if minimum_variance:
        _, directions = np.linalg.eigh(signal)
        direction = directions[:, :, -1]
        phase = direction[:, best] / np.maximum(np.abs(direction[:, best]), 1e-8)
        direction = direction * phase[:, None].conj()
        weights = np.linalg.solve(regularized, direction[:, :, None])[:, :, 0]
        response = np.sum(direction.conj() * weights, axis=1).real
        weights /= np.maximum(response, 1e-9)[:, None]
    else:
        # Solve the generalized eigenproblem in noise-whitened coordinates.
        noise_values, noise_vectors = np.linalg.eigh(regularized)
        whitening = (noise_vectors * (noise_values ** -0.5)[:, None, :]) @ noise_vectors.conj().transpose(0, 2, 1)
        _, directions = np.linalg.eigh(whitening @ signal @ whitening)
        weights = (whitening @ directions[:, :, -1:])[:, :, 0]
        # Match the beam phase to the reference microphone before reconstruction.
        response = (signal @ weights[:, :, None])[:, best, 0]
        phase = response / np.maximum(np.abs(response), 1e-10)
        weights *= phase.conj()[:, None]
    beam = np.sum(spectrum * weights.conj(), axis=2)

    power = np.abs(beam) ** 2
    floor = np.maximum(power[quiet].mean(axis=0), np.quantile(power, 0.12, axis=0))
    nearby = np.pad(power, ((1, 1), (0, 0)), mode="edge")
    smooth = (nearby[:-2] + 2 * power + nearby[2:]) * 0.25
    mask = np.sqrt(np.maximum(1 - 0.7 * floor / np.maximum(smooth, 1e-10), 0.04))
    voice_spectrum = np.sqrt(np.maximum(power[voiced].mean(axis=0) - power[quiet].mean(axis=0), 1e-9))
    envelope = np.exp(np.convolve(np.pad(np.log(voice_spectrum), (5, 5), mode="edge"),
                                  np.ones(11) / 11, mode="valid"))
    target = (np.maximum(FREQUENCIES, 250) / 1000) ** -0.75
    reference = np.median(envelope[EQ_REFERENCE_BAND])
    eq_strength = 0.45 if minimum_variance else 0.85
    equalizer = np.clip((target * reference / envelope) ** eq_strength, 0.25, 5)
    frames = np.fft.irfft(beam * mask * equalizer * BAND_LIMIT, n=FFT_SIZE, axis=1) * WINDOW
    waveform = np.zeros(len(padded), dtype=np.float32)
    scale = np.zeros_like(waveform)
    for shift in range(FFT_SIZE // HOP):
        flat = frames[shift::FFT_SIZE // HOP].ravel()
        start = shift * HOP
        waveform[start:start + len(flat)] += flat
        scale[start:start + len(flat)] += np.tile(WINDOW ** 2, len(flat) // FFT_SIZE)
    region = slice(FFT_SIZE, FFT_SIZE + len(samples))
    waveform = waveform[region] / np.maximum(scale[region], 0.001)
    gain = 0.32 / max(float(np.quantile(np.abs(waveform), 0.98)), 1e-7)
    return np.round(np.clip(waveform * gain, -0.97, 0.97) * 32767).astype("<i2")


def write_beamformed_audio(raw_wav, output, timeout, *, minimum_variance=False):
    """Resample the individual channels once and write beamformed 16 kHz mono PCM."""
    with wave.open(str(raw_wav), "rb") as source:
        if source.getnchannels() != 8 or source.getnframes() < 2 * source.getframerate():
            return False
    result = subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(raw_wav), "-af",
        "pan=6c|c0=c2|c1=c3|c2=c4|c3=c5|c4=c6|c5=c7", "-ar", str(RATE), "-f", "f32le", "pipe:1",
    ], capture_output=True, timeout=timeout, check=True)
    samples = np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 6)
    enhanced = enhance_mics(samples, minimum_variance)
    if enhanced is None:
        return False
    with wave.open(str(output), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "PCM"))
        stream.writeframes(enhanced.tobytes())
    return True
