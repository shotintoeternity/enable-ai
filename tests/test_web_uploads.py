"""Files people add from their own phones: everyone sees them, and none of them can run."""

import http.client
import socket
import sys
import time
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_web.server import HubInterface, hub_config, serve  # noqa: E402
from villagewell_web.uploads import NAME, Uploads, parse_multipart  # noqa: E402

LIBRARY = ROOT / "examples/content-packs"
BOUNDARY = "----hubtestboundary"
TYPE = "multipart/form-data; boundary={0}".format(BOUNDARY)


def _form(filename, data, boundary=BOUNDARY):
    edge = boundary.encode()
    return (
        b"--" + edge + b'\r\nContent-Disposition: form-data; name="lang"\r\n\r\nsw\r\n'
        b"--" + edge + b'\r\nContent-Disposition: form-data; name="file"; filename="'
        + filename.encode() + b'"\r\nContent-Type: image/jpeg\r\n\r\n' + data + b"\r\n"
        b"--" + edge + b"--\r\n"
    )


@pytest.fixture
def interface(tmp_path):
    return HubInterface(hub_config(), LIBRARY, uploads=tmp_path / "uploads")


def test_the_bytes_that_come_out_are_the_bytes_that_went_in():
    # Every byte value, bare CR, bare LF, CRLF, and something that looks nearly like the edge.
    data = bytes(range(256)) * 3 + b"\r" + b"\n" + b"\r\n" + b"\r\n--" + b"----hubtestboundar" + b"\r\n\r\n"

    assert parse_multipart(TYPE, _form("photo.jpg", data)) == ("photo.jpg", data)
    assert parse_multipart('multipart/form-data; boundary="{0}"'.format(BOUNDARY), _form("a.png", b"x")) == ("a.png", b"x")


def test_a_body_that_is_not_a_form_or_has_no_file_is_nothing():
    assert parse_multipart("text/plain", b"hello") is None
    assert parse_multipart(TYPE, b"") is None
    assert parse_multipart(TYPE, _form("", b"")) is None


def test_a_hub_that_takes_no_files_offers_none():
    plain = HubInterface(hub_config(), LIBRARY)

    assert "/files" not in plain.respond("/", {}).body.decode()
    assert plain.respond("/files", {}).status == 404
    assert plain.receive("/files", {}, content_type=TYPE, body=_form("a.jpg", b"x")).status == 404


def test_nothing_is_created_by_looking(interface, tmp_path):
    page = interface.respond("/files", {}).body.decode()

    assert "Everyone who uses this hub can see the files added here." in page
    assert "No files yet." in page
    assert 'href="/files"' in interface.respond("/", {}).body.decode()
    assert not (tmp_path / "uploads").exists()


def test_an_added_photo_is_kept_under_a_name_the_hub_chose_and_shown(interface, tmp_path):
    response = interface.receive(
        "/files", {}, content_type=TYPE, body=_form("../../etc/My Photo.JPEG", b"\xff\xd8photo")
    )

    assert (response.status, response.headers["Location"]) == (303, "/files")
    (kept,) = [entry.name for entry in (tmp_path / "uploads").iterdir() if NAME.match(entry.name)]
    assert kept.endswith(".jpg")
    assert '<img src="/files/{0}" alt="My Photo"'.format(kept) in interface.respond("/files", {}).body.decode()

    served = interface.respond("/files/" + kept, {})
    assert served.body == b"\xff\xd8photo"
    assert served.content_type == "image/jpeg"
    assert served.headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in served.headers["Content-Security-Policy"]


def test_what_a_browser_would_run_is_refused(interface, tmp_path):
    for name in ("page.html", "drawing.svg", "script.js", "noextension", "photo.jpg.exe"):
        response = interface.receive(
            "/files", {}, content_type=TYPE, body=_form(name, b"<script>alert(1)</script>")
        )
        assert response.headers["Location"] == "/files?added=no", name
    assert not list((tmp_path / "uploads").glob("*")) if (tmp_path / "uploads").exists() else True
    assert "could not be added" in interface.respond("/files", {"added": ["no"]}).body.decode()


def test_only_names_the_hub_made_are_ever_served(interface, tmp_path):
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "secret.txt").write_text("not listed")
    (tmp_path / "outside.txt").write_text("outside")

    for name in ("secret.txt", "../outside.txt", "..%2Foutside.txt", ".part-abc"):
        assert interface.respond("/files/" + name, {}).status == 404, name
    assert interface.uploads.listing() == []


def test_a_document_is_a_download_and_a_recording_can_be_seeked(interface):
    interface.receive("/files", {}, content_type=TYPE, body=_form("notes.pdf", b"%PDF-1.4"))
    interface.receive("/files", {}, content_type=TYPE, body=_form("song.mp3", b"0123456789"))
    by_kind = {item["shown"]: item["name"] for item in interface.uploads.listing()}

    assert "attachment" in interface.respond("/files/" + by_kind["file"], {}).headers["Content-Disposition"]
    part = interface.respond("/files/" + by_kind["audio"], {}, range_header="bytes=2-5")
    assert (part.status, part.body) == (206, b"2345")
    assert "<audio controls" in interface.respond("/files", {}).body.decode()


def test_a_document_shows_its_type_and_the_page_sends_with_a_progress_bar(interface):
    interface.receive("/files", {}, content_type=TYPE, body=_form("notes.pdf", b"%PDF-1.4"))
    page = interface.respond("/files", {}).body.decode()

    assert '<span class="kind">PDF</span>' in page
    assert '<span class="name">notes</span>' in page
    assert '<script src="/files.js" defer></script>' in page
    assert interface.respond("/files.js", {}).status == 200


def test_a_file_too_big_or_a_folder_too_full_is_refused(tmp_path):
    uploads = Uploads(tmp_path / "u", max_file_bytes=10, max_folder_bytes=15)

    assert uploads.add("a.jpg", b"x" * 11) is None
    assert uploads.add("a.jpg", b"x" * 10)
    assert uploads.add("b.jpg", b"x" * 10) is None
    assert len(uploads.listing()) == 1


def test_a_nearly_full_disk_takes_nothing(tmp_path):
    uploads = Uploads(tmp_path / "u", min_free_bytes=10 ** 18)

    assert uploads.add("a.jpg", b"x") is None
    assert uploads.listing() == []


def test_adding_a_file_keeps_the_reader_in_their_language(interface):
    response = interface.receive(
        "/files", {"lang": ["sw"]}, content_type=TYPE, body=_form("a.png", b"x")
    )

    assert response.headers["Location"] == "/files?lang=sw"
    page = interface.respond("/files", {"lang": ["sw"]}).body.decode()
    assert 'action="/files?lang=sw"' in page
    assert "Ongeza faili" in page


def test_a_request_meant_for_another_site_adds_nothing(interface, tmp_path):
    response = interface.receive(
        "/files", {}, host="example.com", content_type=TYPE, body=_form("a.jpg", b"x")
    )

    assert response.status == 404
    assert not (tmp_path / "uploads").exists()


def test_over_a_real_socket_a_file_goes_in_and_an_oversized_one_does_not(tmp_path):
    httpd = serve(hub_config(), LIBRARY, bind="127.0.0.1", port=0, uploads=tmp_path / "u")
    httpd.RequestHandlerClass.interface.uploads.max_file_bytes = 1000
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        def post(path, body, headers):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("POST", path, body=body, headers=headers)
            response = connection.getresponse()
            response.read()
            connection.close()
            return response.status, response.getheader("Location")

        host = {"Host": "127.0.0.1:{0}".format(port), "Content-Type": TYPE}
        assert post("/files", _form("a.jpg", b"small"), host) == (303, "/files")
        assert post("/files", _form("b.jpg", b"x" * 80000), host) == (303, "/files?added=no")
        assert post("/ask", b"q=1", host)[0] == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert len([entry for entry in (tmp_path / "u").iterdir() if NAME.match(entry.name)]) == 1


def _serving(tmp_path, **handler):
    httpd = serve(hub_config(), LIBRARY, bind="127.0.0.1", port=0, uploads=tmp_path / "u")
    for name, value in handler.items():
        setattr(httpd.RequestHandlerClass, name, value)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def _post(port, body):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(
        "POST", "/files", body=body, headers={"Host": "127.0.0.1", "Content-Type": TYPE}
    )
    response = connection.getresponse()
    response.read()
    connection.close()
    return response.status, response.getheader("Location")


def test_a_video_far_over_the_limit_is_still_told_so_rather_than_cut_off(tmp_path):
    """Bigger than any socket buffer, so the hub has to take it in to be able to answer."""
    httpd, port = _serving(tmp_path)
    httpd.RequestHandlerClass.interface.uploads.max_file_bytes = 1000
    try:
        assert _post(port, _form("film.mp4", b"x" * (8 * 1024 * 1024))) == (303, "/files?added=no")
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert not (tmp_path / "u").exists()


def test_phones_that_drop_off_mid_upload_do_not_block_everyone_else(tmp_path):
    httpd, port = _serving(tmp_path, timeout=0.5)
    body = _form("a.jpg", b"x" * 5000)
    stalled = []
    try:
        for _ in range(2):  # both slots
            phone = socket.create_connection(("127.0.0.1", port))
            phone.sendall(
                "POST /files HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: {0}\r\n"
                "Content-Length: {1}\r\n\r\n".format(TYPE, len(body)).encode() + body[:100]
            )
            stalled.append(phone)
        time.sleep(0.2)
        assert _post(port, body) == (303, "/files?added=no")  # both slots are held
        time.sleep(1.0)
        assert _post(port, body) == (303, "/files")  # and are given back
    finally:
        for phone in stalled:
            phone.close()
        httpd.shutdown()
        httpd.server_close()


def test_the_phones_filename_is_shown_but_never_used_as_a_path(tmp_path):
    uploads = Uploads(tmp_path / "u")
    name = uploads.add("../../etc/Clinic\x00 hours<b>.pdf", b"%PDF-1.4")

    assert "/" not in name and "Clinic" not in name
    assert uploads.listing()[0]["label"] == "Clinic hours<b>.pdf"
    assert len(uploads.listing()) == 1  # the label file is not listed as a file
