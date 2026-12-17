"""Background workers.

Daemon Python threads + Qt signals: results are delivered on the GUI thread
(queued connection), and quitting never hangs on a slow HTTP request.
"""
import logging
import threading

from PySide6.QtCore import QObject, Signal

from core.audio_manager import Cancelled, MeetingListener, VoiceRecorder


class TaskWorker(QObject):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn, self._args, self._kwargs = fn, args, kwargs

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # surfaced in the chat, never crashes the app
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(result)


class _Stopped(Exception):
    """Raised inside the stream to abort it (closes the HTTP connection)."""


class StreamWorker(QObject):
    """Streams a model reply: `token` fires for every piece as it arrives.

    cancel() stops it at the next token and suppresses every later signal.
    """
    token = Signal(str)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, engine, messages, system, task="meeting"):
        super().__init__()
        self.engine, self.messages, self.system, self.task = engine, messages, system, task
        self._cancel = threading.Event()
        self._abort = None  # closes the open Ollama connection (set by the engine)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self):
        """Stop now: closing the connection makes Ollama drop the request at once, even while
        it is still reading the prompt, so the next question doesn't wait behind this one."""
        self._cancel.set()
        abort = self._abort
        if abort:
            abort()

    def _set_abort(self, fn):
        self._abort = fn
        if self._cancel.is_set():
            fn()

    def is_cancelled(self):
        return self._cancel.is_set()

    def _on_token(self, piece):
        if self._cancel.is_set():
            raise _Stopped()
        self.token.emit(piece)

    def _run(self):
        try:
            text = self.engine.stream_chat(self.messages, self.system, task=self.task,
                                           on_token=self._on_token, on_abort=self._set_abort)
        except _Stopped:
            return
        except Exception as exc:
            if self._cancel.is_set():
                return
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            if not self._cancel.is_set():
                self.done.emit(text)


class MeetingWorker(QObject):
    """Live Meeting mode: emits `heard` for every transcribed sentence until stopped."""
    heard = Signal(str)
    level = Signal(float)
    error = Signal(str)
    device = Signal(str)   # listening device changed (headset plugged in…)
    finished = Signal()

    def __init__(self, device=None, silence_seconds=0.8, max_utterance=20, language="en-US",
                 source="speakers"):
        super().__init__()
        self.listener = MeetingListener(device, silence_seconds, max_utterance, language, source)
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def is_running(self):
        return bool(self._thread and self._thread.is_alive()) and not self._stop.is_set()

    def _run(self):
        try:
            self.listener.run(self._stop, self.heard.emit, self.level.emit, self.error.emit,
                              self.device.emit)
        except Exception as exc:
            logging.getLogger("interlyq").exception("meeting stopped")
            self.error.emit(str(exc))
        finally:
            self.finished.emit()


class VoiceWorker(QObject):
    level = Signal(float)
    status = Signal(str)
    text = Signal(str)
    error = Signal(str)
    cancelled = Signal()
    finished = Signal()

    def __init__(self, device=None, silence_seconds=2.0, language="en-US"):
        super().__init__()
        self.recorder = VoiceRecorder(device=device, silence_seconds=silence_seconds)
        self.language = language
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def is_running(self):
        return bool(self._thread and self._thread.is_alive())

    def _run(self):
        try:
            self.status.emit("Listening")
            pcm, rate = self.recorder.record(self._stop, on_level=self.level.emit)
            self.status.emit("Transcribing")
            self.text.emit(self.recorder.transcribe(pcm, rate, self.language))
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finished.emit()
