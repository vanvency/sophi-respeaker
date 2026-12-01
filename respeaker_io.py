"""ReSpeaker 6-mic array button and APA102 LED-ring controller."""
import atexit
import threading

import RPi.GPIO as GPIO
import spidev

BUTTON_PIN = 26
LED_POWER_PIN = 5
LED_COUNT = 12
DIM_RED = 5
DIRECTION_MIN_RED = 50
BRIGHT_RED = 150
RECORDING_BRIGHTNESS = 8


def direction_colors(degree, uncertain, level=1.0):
    """Keep a dim red background and brighten the two directional LEDs."""
    colors = [(DIM_RED, 0, 0)] * LED_COUNT
    if uncertain:
        return colors
    start = int((degree % 360) / 30)
    red = round(DIRECTION_MIN_RED + (BRIGHT_RED - DIRECTION_MIN_RED) * min(1.0, max(0.0, level)))
    colors[start] = (red, 0, 0)
    colors[(start + 1) % LED_COUNT] = (red, 0, 0)
    return colors


class ReSpeakerIO:
    def __init__(self, on_button):
        self.on_button = on_button
        self.lock = threading.Lock()
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(LED_POWER_PIN, GPIO.OUT, initial=GPIO.HIGH)
        GPIO.setup(BUTTON_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.add_event_detect(BUTTON_PIN, GPIO.FALLING, callback=self._pressed, bouncetime=250)
        self.spi = spidev.SpiDev()
        # The ReSpeaker APA102 ring is wired to SPI0 CE1, not CE0.
        self.spi.open(0, 1)
        self.spi.max_speed_hz = 8_000_000
        self.off()
        atexit.register(self.close)

    def _pressed(self, _pin):
        threading.Thread(target=self.on_button, daemon=True).start()

    def _pixels_locked(self, colors, brightness=8):
        frame = [0, 0, 0, 0]
        prefix = 0b11100000 | max(1, min(31, brightness))
        for red, green, blue in colors:
            frame.extend([prefix, blue, green, red])
        frame.extend([255, 255, 255, 255])
        self.spi.xfer2(frame)

    def pixels(self, colors, brightness=8):
        with self.lock:
            self._pixels_locked(colors, brightness)

    def off(self):
        self.pixels([(0, 0, 0)] * LED_COUNT)

    def standby(self):
        self.pixels([(0, 32, 8)] * LED_COUNT, 5)

    def recording(self):
        self.direction(0, uncertain=True, level=0.0)

    def direction(self, degree, uncertain, level):
        self.pixels(direction_colors(degree, uncertain, level), RECORDING_BRIGHTNESS)

    def close(self):
        try:
            self.off()
        finally:
            try:
                self.spi.close()
            finally:
                GPIO.cleanup()
