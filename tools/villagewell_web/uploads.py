"""Files people add to the hub from their own phones.

There are no accounts, so there is no "mine": everything added here is shown to everyone who
uses the hub, and the page says so above the button. What that means for this module is that
every file is a stranger's file served from the hub's own address, so:

- the name on disk is generated here and the phone's filename is never used as a path: it
  is kept beside the file as a label (`<name>.label`), cleaned, and only ever shown, escaped;
- only the kinds in `KINDS` are kept, and the content type comes from that table;
- nothing that a browser would run -- HTML, SVG -- is in the table.

Nothing is created on disk until somebody actually adds a file.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import time
from pathlib import Path

#: Extension -> (content type, how the page shows it). `file` is offered as a download.
KINDS = {
    "jpg": ("image/jpeg", "image"),
    "png": ("image/png", "image"),
    "gif": ("image/gif", "image"),
    "webp": ("image/webp", "image"),
    "mp3": ("audio/mpeg", "audio"),
    "m4a": ("audio/mp4", "audio"),
    "ogg": ("audio/ogg", "audio"),
    "wav": ("audio/wav", "audio"),
    "mp4": ("video/mp4", "video"),
    "webm": ("video/webm", "video"),
    "pdf": ("application/pdf", "file"),
    "txt": ("text/plain; charset=utf-8", "file"),
}
SAME_AS = {"jpeg": "jpg"}

#: What the file picker is asked to offer.
ACCEPT = ",".join(".{0}".format(extension) for extension in sorted(set(KINDS) | set(SAME_AS)))

NAME = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}\.(" + "|".join(sorted(KINDS)) + r")$")

#: The longest label kept from a phone's filename.
MAX_LABEL = 80

MIB = 1024 * 1024
#: One file. A phone photo is 3-6 MB; a minute of phone video is usually well over this.
MAX_FILE_BYTES = 25 * MIB
#: Everything added, together.
MAX_FOLDER_BYTES = 5 * 1024 * MIB
#: Never fill the disk the books and the model live on.
MIN_FREE_BYTES = 1024 * MIB


def clean_label(filename):
    """A phone's filename as something safe to show: no folders, no control characters, one
    space between words, and no longer than `MAX_LABEL`."""
    name = re.split(r"[/\\]", filename or "")[-1]
    name = " ".join("".join(c for c in name if c.isprintable()).split())
    return name[:MAX_LABEL]


def parse_form(content_type, body):
    """A `multipart/form-data` body as `({field: [values]}, (filename, bytes) or None)`.

    Written here because the hub has no runtime dependencies and the standard library's own
    parser is gone from Python 3.13. The first file's bytes come back exactly as sent. `None`
    if the body is not multipart.
    """
    match = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type or "")
    if not (content_type or "").lower().startswith("multipart/form-data") or not match:
        return None
    fields, file = {}, None
    delimiter = b"\r\n--" + (match.group(1) or match.group(2)).encode("latin-1")
    # The first delimiter has no line break in front of it unless there is a preamble.
    for part in (b"\r\n" + body).split(delimiter)[1:]:
        if part.startswith(b"--"):
            break
        head, separator, content = part.partition(b"\r\n\r\n")
        if not separator:
            continue
        disposition = ""
        for line in head.decode("utf-8", "replace").split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                disposition = line
        filename = re.search(r'filename="([^"]*)"', disposition)
        name = re.search(r'[;\s]name="([^"]*)"', disposition)
        if filename:
            if filename.group(1) and file is None:
                file = filename.group(1), content
        elif name:
            fields.setdefault(name.group(1), []).append(content.decode("utf-8", "replace"))
    return fields, file


def parse_multipart(content_type, body):
    """The first uploaded file in a form, as `(filename, bytes)`, or `None`."""
    parsed = parse_form(content_type, body)
    return parsed[1] if parsed else None


class Uploads:
    def __init__(
        self,
        root,
        max_file_bytes=MAX_FILE_BYTES,
        max_folder_bytes=MAX_FOLDER_BYTES,
        min_free_bytes=MIN_FREE_BYTES,
    ):
        self.root = Path(root)
        self.max_file_bytes = max_file_bytes
        self.max_folder_bytes = max_folder_bytes
        self.min_free_bytes = min_free_bytes

    def listing(self):
        """Every kept file, newest first. Only names this module generated are listed."""
        if not self.root.is_dir():
            return []
        files = []
        for entry in self.root.iterdir():
            match = NAME.match(entry.name)
            if not match or not entry.is_file():
                continue
            content_type, shown = KINDS[match.group(1)]
            label = entry.with_name(entry.name + ".label")
            files.append(
                {
                    "name": entry.name,
                    "label": label.read_text("utf-8", "replace") if label.is_file() else "",
                    "path": entry,
                    "size": entry.stat().st_size,
                    "content_type": content_type,
                    "shown": shown,
                }
            )
        return sorted(files, key=lambda item: item["name"], reverse=True)

    def find(self, name):
        """One kept file by name, looked up in the listing rather than built into a path."""
        for item in self.listing():
            if item["name"] == name:
                return item
        return None

    def add(self, filename, data):
        """Keep one file. Returns its new name, or `None` if it was refused."""
        extension = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
        extension = SAME_AS.get(extension, extension)
        if extension not in KINDS or not data or len(data) > self.max_file_bytes:
            return None
        held = sum(item["size"] for item in self.listing())
        if held + len(data) > self.max_folder_bytes:
            return None
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free - len(data) < self.min_free_bytes:
            return None
        name = "{0}-{1}.{2}".format(
            time.strftime("%Y%m%d-%H%M%S", time.gmtime()), secrets.token_hex(4), extension
        )
        # Written under a name the listing ignores, then moved, so half a file never shows.
        # The label goes first, so a file is never listed without the name it came with.
        partial = self.root / ".part-{0}".format(secrets.token_hex(8))
        try:
            (self.root / (name + ".label")).write_text(clean_label(filename), "utf-8")
            partial.write_bytes(data)
            os.replace(partial, self.root / name)
        except OSError:
            partial.unlink(missing_ok=True)
            return None
        return name
