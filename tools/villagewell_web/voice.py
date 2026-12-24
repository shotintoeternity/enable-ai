"""Talking to the hub and hearing it answer.

The web tool does not know how to recognise or make speech. It runs two commands the hub is
configured with, and that is the whole contract:

- **listen**: `<command> <audio file>` prints one JSON object, `{"text": ..., "language": ...}`.
- **speak**: `<command> <language code>` reads text on stdin and writes a WAV file to stdout.

`scripts/hub_listen.py` and `scripts/hub_speak.py` are those commands for whisper.cpp and
Piper. A hub with neither configured shows no talk button and no player.
"""

from __future__ import annotations

import json
import re
import os
import shlex
import subprocess
import tempfile
import threading

#: Sized for video, not sound. Tried on the owner's phone on 7 December 2026, the recorder
#: button opened the video camera, and a short clip of someone asking a question is tens of
#: megabytes where the same words as sound would be one. The listen command keeps the sound.
MAX_AUDIO_BYTES = 50 * 1024 * 1024
#: Speech is slow on a small box, but not this slow.
TIMEOUT_SECONDS = 180
#: Spoken answers kept so that pressing play twice does not make the voice twice.
KEPT_SPOKEN = 16

MARKUP = re.compile(r"\[C\d+\]|[*_`#>]+")


def speakable(text):
    """An answer with its Markdown and citation marks taken out, so they are not read aloud."""
    return re.sub(r"[ \t]+", " ", MARKUP.sub("", text or "")).strip()


class Voice:
    def __init__(
        self, listen_command=None, speak_command=None, speak_languages=(), timeout=TIMEOUT_SECONDS
    ):
        self.listen_command = shlex.split(listen_command) if listen_command else None
        self.speak_command = shlex.split(speak_command) if speak_command else None
        self.speak_languages = frozenset(
            code.strip().lower() for code in speak_languages if code.strip()
        ) if self.speak_command else frozenset()
        self.timeout = timeout
        self.max_audio_bytes = MAX_AUDIO_BYTES
        # One at a time each: the model shares this processor.
        self._listening = threading.Lock()
        self._speaking = threading.Lock()
        self._spoken = {}

    @property
    def listens(self):
        return self.listen_command is not None

    def listen(self, filename, data, language=None):
        """What a recording says, as `(text, language code or "")`, or `None`.

        `language` is the reader's own pick, when they made one, handed to the command as
        VILLAGE_WELL_LANGUAGE. Measured 23 December 2026: told the language, Whisper heard
        Vietnamese right where guessing it heard Thai, and took half the time.
        """
        if not self.listens or not data or len(data) > self.max_audio_bytes:
            return None
        extension = (filename or "").rsplit(".", 1)[-1].lower()
        suffix = "." + extension if re.match(r"^[a-z0-9]{1,5}$", extension) else ".audio"
        try:
            # The recording is somebody's voice. It exists on disk only while it is read.
            with tempfile.NamedTemporaryFile(suffix=suffix) as recording:
                recording.write(data)
                recording.flush()
                with self._listening:
                    done = subprocess.run(
                        self.listen_command + [recording.name],
                        capture_output=True,
                        timeout=self.timeout,
                        env=dict(os.environ, VILLAGE_WELL_LANGUAGE=language or ""),
                    )
            heard = json.loads(done.stdout.decode("utf-8")) if done.returncode == 0 else None
            text = " ".join(str(heard["text"]).split())
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            return None
        return (text, str(heard.get("language") or "").strip().lower()) if text else None

    def speak(self, key, text, language):
        """An answer as WAV bytes, or `None`. `key` is what the answer is filed under."""
        language = (language or "").lower()
        text = speakable(text)
        if language not in self.speak_languages or not text:
            return None
        # Filed under the words as well as the key: the same question asked again after the
        # hub forgot it may have a different answer.
        key = (key, text)
        with self._speaking:
            if key in self._spoken:
                return self._spoken[key]
            try:
                done = subprocess.run(
                    self.speak_command + [language],
                    input=text.encode("utf-8"),
                    capture_output=True,
                    timeout=self.timeout,
                )
            except (OSError, subprocess.SubprocessError):
                return None
            if done.returncode != 0 or not done.stdout.startswith(b"RIFF"):
                return None
            while len(self._spoken) >= KEPT_SPOKEN:
                self._spoken.pop(next(iter(self._spoken)))
            self._spoken[key] = done.stdout
            return done.stdout
