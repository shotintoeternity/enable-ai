"""The shared room: messages people on the hub leave for each other, typed or spoken.

One room, no accounts. Everyone on the hub sees every message, the page says so above the box,
and a name is whatever somebody typed -- nothing here checks it, so nothing here may be private.

- Messages and the names of their recordings are in one SQLite file; recordings sit beside it
  under names made here. Nothing is created on disk until somebody sends something.
- Where ffmpeg is installed a recording is turned into a small AAC file: every phone plays
  that, and a phone that opened its video camera instead of a recorder does not end up putting
  a picture of the speaker in front of the village.
- The oldest messages go when there are too many. Anything else is removed by the keeper, the
  person looking after the box, with the code in `keeper-code.txt`.
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

from .uploads import MIB, MIN_FREE_BYTES

MAX_TEXT = 1000
MAX_NAME = 40
#: What a phone may send. Large because some phones hand over a video; see `voice.py`.
MAX_VOICE_BYTES = 50 * MIB
#: What is kept of one recording when there is no ffmpeg to make it small.
MAX_KEPT_BYTES = 10 * MIB
MAX_VOICE_SECONDS = 120
#: The room keeps this many messages, and this much sound, and then forgets the oldest.
KEPT_MESSAGES = 1000
KEPT_VOICE_BYTES = 1024 * MIB
PAGE = 50

#: Kept extension -> content type.
VOICE_TYPES = {
    "m4a": "audio/mp4",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}
VOICE_NAME = re.compile(r"^[0-9a-f]{32}\.(" + "|".join(sorted(VOICE_TYPES)) + r")$")

#: The containers a phone's recorder writes. Named so that a playlist dressed up as a
#: recording cannot make ffmpeg open other files on the hub.
FFMPEG_FORMATS = "mov,matroska,ogg,mp3,wav,aac,amr,caf"

#: Wrong codes allowed before the keeper's page stops listening for `LOCKED_SECONDS`.
WRONG_CODES = 5
LOCKED_SECONDS = 60

CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")


class Messages:
    def __init__(
        self,
        root,
        ffmpeg=None,
        kept_messages=KEPT_MESSAGES,
        kept_voice_bytes=KEPT_VOICE_BYTES,
        min_free_bytes=MIN_FREE_BYTES,
    ):
        self.root = Path(root)
        self.database = self.root / "messages.sqlite3"
        # `ffmpeg=""` means do not use one even if it is installed.
        self.ffmpeg = shutil.which("ffmpeg") if ffmpeg is None else ffmpeg
        self.kept_messages = kept_messages
        self.kept_voice_bytes = kept_voice_bytes
        self.min_free_bytes = min_free_bytes
        self._writing = threading.Lock()
        self._converting = threading.Lock()
        self._checking = threading.Lock()
        self._wrong = 0
        self._locked_until = 0.0

    def _connect(self):
        connection = sqlite3.connect(str(self.database), timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    # -- reading ---------------------------------------------------------------

    def latest(self, before=None, limit=PAGE):
        """`(messages, more)`, newest first. `before` is the id to carry on back from."""
        if not self.database.is_file():
            return [], False
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT id, name, text, voice, sent FROM messages"
                " WHERE id < ? ORDER BY id DESC LIMIT ?",
                (before if before is not None else 2 ** 62, limit + 1),
            ).fetchall()
        now = time.time()
        # An age rather than a time: a box with no battery behind its clock does not know what
        # day it is, but usually knows how long ago something happened.
        messages = [
            dict(row, age=int(now - row["sent"]) if row["sent"] <= now else None)
            for row in rows[:limit]
        ]
        return messages, len(rows) > limit

    def voice(self, name):
        """A kept recording as `(path, content type)`, or `None`."""
        match = VOICE_NAME.match(name or "")
        path = self.root / name if match else None
        if path is None or not path.is_file():
            return None
        return path, VOICE_TYPES[match.group(1)]

    # -- sending ---------------------------------------------------------------

    def add(self, name, text, recording=None):
        """Keep one message. `recording` is `(filename, bytes)`. Its id, or `None` if refused."""
        text = CONTROL.sub("", (text or "").replace("\r\n", "\n")).strip()
        name = " ".join(CONTROL.sub(" ", name or "").split())[:MAX_NAME]
        if len(text) > MAX_TEXT or not (text or recording):
            return None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.root).free < self.min_free_bytes:
                return None
            voice = self._keep_voice(*recording) if recording else None
            if recording and voice is None:
                return None
            size = (self.root / voice).stat().st_size if voice else 0
            with self._writing, closing(self._connect()) as connection, connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    " name TEXT NOT NULL, text TEXT NOT NULL, voice TEXT, size INTEGER NOT NULL,"
                    " sent REAL NOT NULL)"
                )
                added = connection.execute(
                    "INSERT INTO messages (name, text, voice, size, sent) VALUES (?, ?, ?, ?, ?)",
                    (name, text, voice, size, time.time()),
                ).lastrowid
                self._forget(connection, self._too_old(connection))
            return added
        except (OSError, sqlite3.Error):
            return None

    def _keep_voice(self, filename, data):
        """Write a recording into the room's folder and return its new name, or `None`."""
        if not data or len(data) > MAX_VOICE_BYTES:
            return None
        name = secrets.token_hex(16)
        if self.ffmpeg:
            kept = name + ".m4a"
            with tempfile.TemporaryDirectory(dir=str(self.root), prefix=".part-") as work:
                source, made = Path(work) / "in", Path(work) / "out.m4a"
                source.write_bytes(data)
                try:
                    with self._converting:
                        done = subprocess.run(
                            [self.ffmpeg, "-nostdin", "-loglevel", "error", "-y",
                             "-protocol_whitelist", "file", "-format_whitelist", FFMPEG_FORMATS,
                             "-i", str(source), "-map", "0:a:0", "-map_metadata", "-1",
                             "-t", str(MAX_VOICE_SECONDS), "-ac", "1", "-c:a", "aac",
                             "-b:a", "48k", "-movflags", "+faststart", str(made)],
                            capture_output=True,
                            timeout=120,
                        )
                except subprocess.SubprocessError:
                    return None
                if done.returncode != 0 or not made.is_file():
                    return None
                os.replace(made, self.root / kept)
            return kept
        extension = (filename or "").rsplit(".", 1)[-1].lower()
        extension = {"mp4": "m4a", "oga": "ogg"}.get(extension, extension)
        if extension not in VOICE_TYPES or len(data) > MAX_KEPT_BYTES:
            return None
        kept = "{0}.{1}".format(name, extension)
        (self.root / kept).write_bytes(data)
        return kept

    # -- forgetting ------------------------------------------------------------

    def _too_old(self, connection):
        held, old = 0, []
        for position, row in enumerate(
            connection.execute("SELECT id, size FROM messages ORDER BY id DESC").fetchall()
        ):
            held += row["size"]
            # The newest always stays, however large it is.
            if position and (position >= self.kept_messages or held > self.kept_voice_bytes):
                old.append(row["id"])
        return old

    def _forget(self, connection, ids):
        for each in ids:
            row = connection.execute("SELECT voice FROM messages WHERE id = ?", (each,)).fetchone()
            if row is None:
                continue
            connection.execute("DELETE FROM messages WHERE id = ?", (each,))
            if row["voice"]:
                (self.root / row["voice"]).unlink(missing_ok=True)

    def remove(self, ids):
        """Take messages out of the room, and their recordings off the disk."""
        if not self.database.is_file():
            return
        with self._writing, closing(self._connect()) as connection, connection:
            self._forget(connection, ids)

    # -- the keeper ------------------------------------------------------------

    @property
    def code_path(self):
        return self.root / "keeper-code.txt"

    def make_code(self):
        """Write the keeper's code if there is not one. The keeper may change what is in it."""
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            handle = os.open(str(self.code_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError:
            return
        with os.fdopen(handle, "w") as written:
            written.write("{0:08d}\n".format(secrets.randbelow(10 ** 8)))

    def is_keeper(self, code):
        """Whether this is the keeper's code. A few wrong ones and nobody is, for a minute."""
        try:
            right = self.code_path.read_text(encoding="utf-8").strip()
        except OSError:
            return False
        with self._checking:
            if not right or time.monotonic() < self._locked_until:
                return False
            if hmac.compare_digest(right.encode("utf-8"), (code or "").strip().encode("utf-8")):
                self._wrong = 0
                return True
            self._wrong += 1
            if self._wrong >= WRONG_CODES:
                self._wrong = 0
                self._locked_until = time.monotonic() + LOCKED_SECONDS
            return False
