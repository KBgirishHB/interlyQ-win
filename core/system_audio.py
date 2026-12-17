"""Listen to what the PC PLAYS (speakers, headset, Bluetooth earbuds…), not the microphone.

Uses Windows WASAPI loopback via the `soundcard` package: it records the sound sent to
the current default output device, so Bluetooth headsets work the same as speakers,
and your own voice (mic) is never picked up. No drivers or permissions needed.
"""
import logging
import sys
import threading
import time
from collections import deque

log = logging.getLogger("interlyq.audio")
DEVICE_CHECK_SECONDS = 2.0

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

CAPTURE_RATE = 48000   # what Windows audio devices run at
RATE = 16000           # what we hand to speech-to-text (48 kHz / 3)
CHUNK = 4800           # 100 ms per loopback read


class SystemAudioError(Exception):
    pass


def system_audio_supported():
    """Windows with the `soundcard` package installed."""
    if sys.platform != "win32" or np is None:
        return False
    try:
        import soundcard  # noqa: F401
        return True
    except Exception:
        return False


class SystemAudioStream:
    """Same read() API as sounddevice.InputStream: returns (int16 array (n, 1), overflow)."""

    def __init__(self):
        self.rate = RATE
        self._buf = deque()
        self._have = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._error = None
        self.device_name = ""
        self.on_device = None  # callback(name) when the listening device changes

    # --- audio in (called from the loopback thread) ---
    def push(self, samples):
        """48 kHz float32 -> 16 kHz int16 (average of every 3 samples = simple low-pass)."""
        n = len(samples) - len(samples) % 3
        if n <= 0:
            return
        mono = samples[:n].reshape(-1, 3).mean(axis=1)
        pcm = (np.clip(mono, -1.0, 1.0) * 32767).astype(np.int16)
        with self._lock:
            self._buf.append(pcm)
            self._have += len(pcm)
            while self._have > RATE * 30:  # never keep more than 30 s
                self._have -= len(self._buf.popleft())

    # --- audio out (called by the recorder) ---
    def read(self, frames):
        """Block of `frames` samples. Nothing playing = silence, delivered in real time."""
        if self._error:
            raise SystemAudioError(self._error)
        deadline = time.monotonic() + frames / RATE * 2
        while True:
            with self._lock:
                if self._have >= frames:
                    out, need = [], frames
                    while need:
                        head = self._buf[0]
                        take = head[:need]
                        out.append(take)
                        need -= len(take)
                        if len(take) == len(head):
                            self._buf.popleft()
                        else:
                            self._buf[0] = head[len(take):]
                    self._have -= frames
                    return np.concatenate(out).reshape(-1, 1), False
            if time.monotonic() >= deadline:  # no sound played -> silence
                with self._lock:
                    self._buf.clear()
                    self._have = 0
                return np.zeros((frames, 1), dtype=np.int16), False
            time.sleep(0.01)

    # --- start / stop ---
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()

    def start(self):
        if not system_audio_supported():
            raise SystemAudioError("Listening to the speakers needs the 'soundcard' package "
                                   "(run run.bat again to install it).")
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(ready,), daemon=True)
        self._thread.start()
        ready.wait(5)
        if self._error:
            raise SystemAudioError(self._error)

    def _loop(self, ready):
        try:
            ctypes = __import__("ctypes")
            ctypes.windll.ole32.CoInitializeEx(None, 0)  # COM for WASAPI in this thread
        except Exception:
            pass
        # Follows the Windows default playback device: plugging in a headset (or switching it in
        # Sound settings) restarts loopback on the new device by itself. A device that vanishes
        # mid-meeting is retried instead of ending the meeting (watchdog).
        import soundcard as sc
        started = False
        while not self._stop.is_set():
            try:
                speaker = sc.default_speaker()
                name = speaker.name
                loopback = sc.get_microphone(id=str(name), include_loopback=True)
                with loopback.recorder(samplerate=CAPTURE_RATE, channels=1, blocksize=CHUNK) as rec:
                    if name != self.device_name:
                        self.device_name = name
                        if self.on_device:
                            self.on_device(name)
                    started = True
                    ready.set()
                    next_check = time.monotonic() + DEVICE_CHECK_SECONDS
                    while not self._stop.is_set():
                        data = rec.record(numframes=CHUNK)
                        if data is not None and len(data):
                            samples = data.mean(axis=1) if data.ndim > 1 else data
                            self.push(samples.astype(np.float32))
                        if time.monotonic() >= next_check:
                            next_check = time.monotonic() + DEVICE_CHECK_SECONDS
                            if sc.default_speaker().name != name:
                                break  # default device changed -> reopen on the new one
            except Exception as exc:
                if not started:
                    self._error = (f"Could not listen to the speakers ({exc}). Check that a playback "
                                   "device is set in Windows Sound settings.")
                    ready.set()
                    return
                log.warning("speaker capture restarted after: %s", exc)
                self._stop.wait(1.0)

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
