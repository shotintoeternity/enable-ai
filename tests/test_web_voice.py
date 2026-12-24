"""Talking to the hub and hearing it answer, with stand-ins for whisper.cpp and Piper.

Nothing here recognises or makes speech. The stand-ins are small programs that keep the two
contracts in `villagewell_web/voice.py`, so what is tested is the hub's side of them.
"""

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_web.server import HubInterface, hub_config  # noqa: E402
from villagewell_web.voice import Voice, speakable  # noqa: E402

LIBRARY = ROOT / "examples/content-packs"
BOUNDARY = "----hubtestboundary"
TYPE = "multipart/form-data; boundary={0}".format(BOUNDARY)

LISTEN = '''import json, sys
data = open(sys.argv[1], "rb").read()
if data.startswith(b"noise"):
    sys.exit(1)
if data.startswith(b"silence"):
    print(json.dumps({"text": "  ", "language": "en"})); sys.exit(0)
language, _, text = data.decode("utf-8").partition("|")
print(json.dumps({"text": text, "language": language}))
'''
SPEAK = '''import sys
text = sys.stdin.read()
if sys.argv[1] != "en":
    sys.exit(1)
sys.stdout.buffer.write(b"RIFF" + text.encode("utf-8"))
'''


def _recording(data, name="voice.m4a"):
    edge = BOUNDARY.encode()
    return (
        b"--" + edge + b'\r\nContent-Disposition: form-data; name="audio"; filename="'
        + name.encode() + b'"\r\nContent-Type: audio/mp4\r\n\r\n' + data + b"\r\n--" + edge + b"--\r\n"
    )


@pytest.fixture
def voice(tmp_path):
    (tmp_path / "listen.py").write_text(LISTEN)
    (tmp_path / "speak.py").write_text(SPEAK)
    return Voice(
        '"{0}" "{1}"'.format(sys.executable, tmp_path / "listen.py"),
        '"{0}" "{1}"'.format(sys.executable, tmp_path / "speak.py"),
        ["en"],
        timeout=20,
    )


@pytest.fixture
def interface(voice):
    return HubInterface(hub_config(), LIBRARY, voice=voice)


def _say(interface, data, query=None, **about):
    return interface.receive(
        "/listen", query or {}, content_type=TYPE, body=_recording(data), **about
    ).headers.get("Location")


def test_a_hub_with_no_voice_shows_no_microphone_and_no_player():
    plain = HubInterface(hub_config(), LIBRARY)
    page = plain.respond("/", {}).body.decode()

    assert 'class="talk"' not in page and "/talk.js" not in page
    assert plain.receive("/listen", {}, content_type=TYPE, body=_recording(b"en|hi")).status == 404
    assert plain.respond("/speak", {"k": ["anything"]}).status == 404


def test_the_front_page_leads_with_the_microphone(interface):
    page = interface.respond("/", {}).body.decode()

    talk = page.index('<form class="talk" method="post" action="/listen"')
    assert talk < page.index('<form class="ask hero"')
    assert 'accept="audio/*" capture' in page
    assert "Tap and talk" in page
    assert '<script src="/talk.js" defer></script>' in page
    assert interface.respond("/talk.js", {}).status == 200


def test_what_was_said_becomes_an_ordinary_question(interface):
    assert _say(interface, b"en|how do I make water safe") == (
        "/ask?q=how%20do%20I%20make%20water%20safe&lang=en&spoken=en"
    )


def test_the_language_spoken_is_used_when_the_reader_has_not_picked_one(interface):
    assert _say(interface, "sw|maji salama".encode()) == "/ask?q=maji%20salama&lang=sw&spoken=sw"
    # Their own pick wins: a short clip misheard as a sister language must not flip the page.
    assert _say(interface, "sw|maji".encode(), {"lang": ["fr"]}) == "/ask?q=maji&lang=fr&spoken=sw"


def test_the_answer_page_shows_the_language_it_heard(interface):
    page = interface.respond("/ask", {"q": ["maji"], "spoken": ["sw"]}).body.decode()

    assert '<span lang="sw" dir="ltr">Kiswahili</span>' in page
    assert page.index('class="spoken"') < page.index('class="question"')
    # Nothing heard, or something that is not a language the hub knows: no line at all.
    assert 'class="spoken"' not in interface.respond("/ask", {"q": ["maji"]}).body.decode()
    assert 'class="spoken"' not in interface.respond(
        "/ask", {"q": ["maji"], "spoken": ["zz"]}
    ).body.decode()


def test_the_language_the_reader_picked_is_handed_to_whisper_and_a_guess_is_not(tmp_path):
    # Told the language, Whisper heard Vietnamese right; guessing, it heard Thai
    # (23 December 2026).
    (tmp_path / "echo.py").write_text(
        "import json, os\n"
        "print(json.dumps({'text': 'told ' + (os.environ.get('VILLAGE_WELL_LANGUAGE') or 'nothing'),"
        " 'language': ''}))\n"
    )
    hub = HubInterface(
        hub_config(), LIBRARY,
        voice=Voice('"{0}" "{1}"'.format(sys.executable, tmp_path / "echo.py"), timeout=20),
    )
    assert _say(hub, b"x", {"lang": ["vi"]}) == "/ask?q=told%20vi&lang=vi"
    assert _say(hub, b"x") == "/ask?q=told%20nothing"
    assert _say(hub, b"x", accept_language="vi").startswith("/ask?q=told%20nothing")
    assert _say(hub, b"x", {"lang": ["zz"]}).startswith("/ask?q=told%20nothing")


def test_a_language_the_hub_does_not_offer_keeps_the_one_the_reader_was_in(interface):
    assert _say(interface, b"xx|hello", {"lang": ["fr"]}) == "/ask?q=hello&lang=fr"
    assert _say(interface, b"|hello") == "/ask?q=hello"


def test_a_recording_that_cannot_be_understood_says_so_on_the_front_page(interface):
    for data in (b"noise", b"silence", b"not json at all"):
        assert _say(interface, data, {"lang": ["sw"]}) == "/?lang=sw&heard=no", data
    assert _say(interface, b"noise") == "/?heard=no"

    page = interface.respond("/", {"heard": ["no"]}).body.decode()
    assert "That could not be heard. Try again, or type your question." in page


def test_a_recording_that_is_too_long_is_not_listened_to(voice):
    voice.max_audio_bytes = 10

    assert voice.listen("a.m4a", b"en|" + b"x" * 20) is None
    assert voice.listen("a.m4a", b"en|hi") == ("hi", "en")


def test_a_listen_command_that_is_missing_or_hangs_is_a_failure_not_a_crash(tmp_path):
    assert Voice("/nonexistent/whisper").listen("a.wav", b"x") is None
    (tmp_path / "slow.py").write_text("import time; time.sleep(30)")
    slow = Voice('"{0}" "{1}"'.format(sys.executable, tmp_path / "slow.py"), timeout=0.5)

    started = time.time()
    assert slow.listen("a.wav", b"x") is None
    assert time.time() - started < 10


def _answered(interface, language="en"):
    """A finished answer on the desk, put there directly: no model runs in these tests."""
    record = interface.desk.ask("how do I make water safe", language=language)
    interface.desk._keep(
        record["key"], status="done", answer="**Boil** it for one minute [C1].", language=language
    )
    return record["key"]


def test_a_finished_answer_can_be_heard_where_there_is_a_voice(interface):
    key = _answered(interface)
    page = interface.respond("/ask", {"q": ["how do I make water safe"]}).body.decode()

    assert '<audio class="hear" controls preload="none" src="/speak?k={0}">'.format(key) in page
    spoken = interface.respond("/speak", {"k": [key]})
    assert (spoken.status, spoken.content_type) == (200, "audio/wav")
    # The marks a reader sees are not read out.
    assert spoken.body == b"RIFFBoil it for one minute ."
    # A phone asks for the first two bytes before it will play anything.
    first = interface.respond("/speak", {"k": [key]}, range_header="bytes=0-1")
    assert (first.status, first.body) == (206, b"RI")


def test_there_is_no_player_in_a_language_the_hub_has_no_voice_for(interface):
    key = _answered(interface, "sw")
    page = interface.respond("/ask", {"q": ["how do I make water safe"], "lang": ["sw"]}).body.decode()

    assert 'class="hear"' not in page
    assert interface.respond("/speak", {"k": [key]}).status == 404
    assert interface.respond("/speak", {"k": ["no-such-answer"]}).status == 404


def test_pressing_play_twice_makes_the_voice_once(voice):
    assert voice.speak("k", "hello", "en") == b"RIFFhello"
    voice.speak_command = ["/nonexistent/piper"]

    assert voice.speak("k", "hello", "en") == b"RIFFhello"
    assert voice.speak("other", "hello", "en") is None


def test_markup_is_not_read_aloud():
    assert speakable("## Steps\n* **Boil** `it` [C12]") == "Steps\n Boil it"


def test_a_hub_serving_https_tells_the_microphone_where_and_nothing_else(voice):
    """The plain page names the HTTPS page for `talk.js` to check; nothing is redirected."""
    interface = HubInterface(hub_config(secure="https://box.example.org"), LIBRARY, voice=voice)
    try:
        response = interface.respond("/", {"lang": ["fr"]})
        page = response.body.decode("utf-8")
        assert response.status == 200
        assert 'data-secure="https://box.example.org"' in page
        assert 'data-secure-page="https://box.example.org/?lang=fr"' in page
        # The check loads one picture from there, so the front page alone allows it.
        policy = response.headers["Content-Security-Policy"]
        assert "img-src 'self' data: https://box.example.org;" in policy
        assert "https://box.example.org" not in (
            interface.respond("/library", {}).headers["Content-Security-Policy"]
        )
    finally:
        interface.desk.close()


def test_a_hub_without_https_says_nothing_about_it(interface):
    try:
        response = interface.respond("/", {})
        assert "data-secure" not in response.body.decode("utf-8")
        assert "https://" not in response.headers["Content-Security-Policy"]
    finally:
        interface.desk.close()
