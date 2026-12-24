"""The shared room: anyone may speak, everything said is escaped, and the keeper can remove it."""

import http.client
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_web.message_strings import KEYS, TEXT  # noqa: E402
from villagewell_web.messages import MAX_TEXT, Messages  # noqa: E402
from villagewell_web.server import HubInterface, hub_config, serve  # noqa: E402
from villagewell_web.uploads import parse_form  # noqa: E402
from villagewell_web.words import LANGUAGES, WORDS  # noqa: E402

LIBRARY = ROOT / "examples/content-packs"
TYPE = "multipart/form-data; boundary=edge"


def _form(fields, recording=None):
    body = b""
    for name, value in fields:
        body += (
            '--edge\r\nContent-Disposition: form-data; name="{0}"\r\n\r\n{1}\r\n'.format(name, value)
        ).encode("utf-8")
    if recording is not None:
        body += (
            b'--edge\r\nContent-Disposition: form-data; name="voice"; filename="'
            + recording[0].encode() + b'"\r\n\r\n' + recording[1] + b"\r\n"
        )
    return body + b"--edge--\r\n"


@pytest.fixture
def interface(tmp_path):
    hub = HubInterface(hub_config(), LIBRARY, messages=tmp_path / "messages")
    hub.messages.ffmpeg = ""
    hub.messages.min_free_bytes = 0
    return hub


def _say(interface, text="", name="", recording=None, query=None):
    return interface.receive(
        "/messages", query or {}, content_type=TYPE,
        body=_form([("name", name), ("text", text)], recording),
    ).headers["Location"]


def _page(interface, path="/messages", **query):
    return interface.respond(path, {k: [v] for k, v in query.items()}).body.decode("utf-8")


def test_a_form_gives_back_its_fields_and_its_file():
    body = _form([("name", "Amina"), ("remove", "1"), ("remove", "2")], ("a.m4a", b"\x00\r\n\x01"))

    fields, file = parse_form(TYPE, body)
    assert fields == {"name": ["Amina"], "remove": ["1", "2"]}
    assert file == ("a.m4a", b"\x00\r\n\x01")
    assert parse_form(TYPE, _form([("name", "A")], ("", b""))) == ({"name": ["A"]}, None)


def test_a_hub_without_a_room_offers_none():
    plain = HubInterface(hub_config(), LIBRARY)

    assert "/messages" not in _page(plain, "/")
    assert plain.respond("/messages", {}).status == 404
    assert plain.receive("/messages", {}, content_type=TYPE, body=_form([("text", "x")])).status == 404


def test_nothing_is_created_by_looking(interface, tmp_path):
    assert "Everyone who uses this hub can see and hear the messages here." in _page(interface)
    assert 'href="/messages"' in _page(interface, "/")
    assert json.loads(interface.respond("/messages.json", {}).body) == {"ids": [], "html": ""}
    assert not (tmp_path / "messages").exists()


def test_messages_are_shown_newest_first_and_what_people_type_is_never_markup(interface):
    assert _say(interface, "The clinic opens at 8", "Amina") == "/messages"
    assert _say(interface, "<script>alert(1)</script>", "<b>x</b>\r\ny") == "/messages"

    page = _page(interface)
    assert page.index("alert(1)") < page.index("The clinic opens at 8")
    assert "<script>alert" not in page and "<b>x</b>" not in page
    assert "<script>alert" not in json.loads(interface.respond("/messages.json", {}).body)["html"]


def test_the_script_is_told_only_what_is_new_and_everything_still_there(interface):
    for text in ("one", "two", "three"):
        _say(interface, text)

    answer = json.loads(interface.respond("/messages.json", {"after": ["2"]}).body)
    assert answer["ids"] == [3, 2, 1]
    assert "three" in answer["html"] and "two" not in answer["html"]
    assert interface.respond("/messages.json", {"after": ["x' OR 1"]}).status == 200


def test_empty_and_overlong_messages_are_refused(interface):
    assert _say(interface, " \r\n ") == "/messages?sent=no"
    assert _say(interface, "x" * (MAX_TEXT + 1)) == "/messages?sent=no"
    # A phone counts a line break as one character and sends it as two.
    assert _say(interface, "x\r\n" * (MAX_TEXT // 2)) == "/messages"
    assert '<p class="caution">' in _page(interface, sent="no")


def test_the_reader_stays_in_their_language(interface):
    assert _say(interface, "habari", query={"lang": ["sw"]}) == "/messages?lang=sw"
    assert "Andika ujumbe" in _page(interface, lang="sw")


def test_a_voice_message_can_be_played_and_seeked_and_never_run(interface):
    assert _say(interface, recording=("voice.mp4", b"0123456789")) == "/messages"
    (message,), _more = interface.messages.latest()
    path = "/messages/voice/" + message["voice"]

    assert 'src="{0}"'.format(path) in _page(interface)
    part = interface.respond(path, {}, range_header="bytes=2-5")
    assert (part.status, part.body, part.content_type) == (206, b"2345", "audio/mp4")
    assert "sandbox" in part.headers["Content-Security-Policy"]
    for name in ("messages.sqlite3", "keeper-code.txt", "../messages/keeper-code.txt", "..%2Fx"):
        assert interface.respond("/messages/voice/" + name, {}).status == 404, name


def test_a_recording_that_is_not_one_is_refused(interface):
    assert _say(interface, "hello", recording=("page.html", b"<script>")) == "/messages?sent=no"
    assert interface.messages.latest() == ([], False)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg here")
def test_with_ffmpeg_a_video_is_kept_as_sound_only(tmp_path):
    video = tmp_path / "clip.mov"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64", "-f", "lavfi",
         "-i", "sine=d=1", "-metadata", "location=+12.3+45.6/", "-c:v", "mpeg4", "-c:a", "aac",
         str(video)],
        check=True,
    )
    room = Messages(tmp_path / "room", min_free_bytes=0)
    assert room.add("", "", ("clip.mov", video.read_bytes()))
    path, content_type = room.voice(room.latest()[0][0]["voice"])
    described = subprocess.run(["ffmpeg", "-i", str(path)], capture_output=True).stderr
    assert content_type == "audio/mp4"
    assert b"Audio: aac" in described and b"Video" not in described and b"location" not in described

    # Neither noise nor a playlist naming another file on the hub is a recording.
    assert room.add("", "", ("a.m4a", b"not sound")) is None
    playlist = "#EXTM3U\n#EXTINF:1,\nfile://{0}\n#EXT-X-ENDLIST\n".format(path).encode()
    assert room.add("", "", ("a.m4a", playlist)) is None
    assert not list((tmp_path / "room").glob(".part-*"))


def test_the_keeper_removes_a_message_and_its_recording(interface, tmp_path):
    _say(interface, "keep this")
    _say(interface, "and not this", recording=("a.webm", b"sound"))
    interface.messages.make_code()
    code = (tmp_path / "messages/keeper-code.txt").read_text().strip()
    assert len(code) == 8

    def remove(code, *ids):
        return interface.receive(
            "/messages/keeper", {}, content_type=TYPE,
            body=_form([("code", code)] + [("remove", each) for each in ids]),
        ).headers["Location"]

    assert remove("nope", 2) == "/messages/keeper?code=no"
    assert "and not this" in _page(interface)
    assert remove(code, 2) == "/messages/keeper"
    assert "and not this" not in _page(interface) and "keep this" in _page(interface)
    assert not list((tmp_path / "messages").glob("*.webm"))
    assert 'name="remove" value="1"' in _page(interface, "/messages/keeper")

    interface.messages.make_code()
    assert (tmp_path / "messages/keeper-code.txt").read_text().strip() == code


def test_guessing_the_code_stops_working(interface, tmp_path):
    room = interface.messages
    assert not room.is_keeper("")  # no code yet, so nobody is the keeper
    room.make_code()
    code = room.code_path.read_text().strip()
    for _ in range(5):
        assert not room.is_keeper("wrong")
    assert not room.is_keeper(code)
    room._locked_until = 0
    assert room.is_keeper(code)


def test_the_oldest_are_forgotten_and_the_rest_are_on_older_pages(tmp_path):
    room = Messages(tmp_path / "m", ffmpeg="", kept_messages=60, kept_voice_bytes=10, min_free_bytes=0)
    room.add("", "", ("a.ogg", b"x" * 8))
    room.add("", "", ("b.ogg", b"y" * 8))
    assert [m["id"] for m in room.latest()[0]] == [2]
    assert len(list((tmp_path / "m").glob("*.ogg"))) == 1

    for number in range(70):
        room.add("", str(number))
    newest, more = room.latest()
    older, none_left = room.latest(before=newest[-1]["id"])
    assert (len(newest), more, len(older), none_left) == (50, True, 10, False)


def test_a_nearly_full_disk_takes_nothing(tmp_path):
    room = Messages(tmp_path / "m", min_free_bytes=10 ** 18)

    assert room.add("", "hello") is None
    assert room.latest() == ([], False)


def test_every_language_has_every_word():
    assert set(TEXT) == {language["code"] for language in LANGUAGES}
    for code in TEXT:
        assert all(WORDS[code][key] for key in KEYS), code


def test_people_sending_videos_do_not_stop_others_from_typing(tmp_path):
    httpd = serve(
        hub_config(), LIBRARY, bind="127.0.0.1", port=0,
        uploads=tmp_path / "u", messages=tmp_path / "m",
    )
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    stalled = []
    try:
        for _ in range(2):  # both slots
            phone = socket.create_connection(("127.0.0.1", port))
            phone.sendall(
                "POST /messages HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: {0}\r\n"
                "Content-Length: 500000\r\n\r\n".format(TYPE).encode() + b"x" * 100
            )
            stalled.append(phone)
        time.sleep(0.2)
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request(
            "POST", "/messages", body=_form([("text", "still here")]),
            headers={"Host": "127.0.0.1", "Content-Type": TYPE},
        )
        response = connection.getresponse()
        response.read()
        connection.close()
        assert (response.status, response.getheader("Location")) == (303, "/messages")
    finally:
        for phone in stalled:
            phone.close()
        httpd.shutdown()
        httpd.server_close()
