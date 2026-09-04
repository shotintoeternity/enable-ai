"""What the media pack builder refuses, and why each refusal exists.

Every one of these came from a real item on the Internet Archive that this builder was pointed
at while the music and film shelves were being filled. None of them is hypothetical.

The licence work here is not the same job as for Project Gutenberg. Gutenberg publishes one
licence for everything it holds; the Internet Archive is a host, and the licence on an item is
whatever the uploader typed. So the upstream field is necessary and never sufficient.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_media_content_pack as media  # noqa: E402

BY = "https://creativecommons.org/licenses/by/4.0/"
PD = "http://creativecommons.org/licenses/publicdomain/"


def item(licence=PD, date="1912", files=None, title="A Recording"):
    return {
        "metadata": {"title": title, "licenseurl": licence, "date": date, "creator": "Someone"},
        "files": files
        or [{"name": "track.mp3", "format": "VBR MP3", "size": "1000", "length": "02:30"}],
    }


class Opener:
    """Answers metadata requests with canned documents and downloads with canned bytes."""

    def __init__(self, document, payload=b"x" * 1000):
        self.document = document
        self.payload = payload

    def __call__(self, request, timeout=None):
        url = request.full_url if hasattr(request, "full_url") else request
        body = json.dumps(self.document).encode() if "/metadata/" in url else self.payload
        stream = io.BytesIO(body)
        stream.__enter__ = lambda: stream
        stream.__exit__ = lambda *a: False
        return stream


def title(**over):
    base = {
        "id": "a-recording",
        "archive_id": "arch1",
        "expect_title": "A Recording",
        "expect_creator": "Someone",
        "expect_file": "track.mp3",
        "expect_size_bytes": 1000,
        "media_type": "audio/mpeg",
        "topics": [],
    }
    base.update(over)
    return base


# -- the licence itself -----------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "http://creativecommons.org/licenses/by-nc-nd/3.0/",
        "https://creativecommons.org/licenses/by-nd/4.0/",
    ],
)
def test_a_non_commercial_or_no_derivatives_licence_is_refused(url):
    """`docs/LICENSING.md` condition 3 forbids a field-of-use restriction a deploying partner
    would have to police. This matters more than it sounds: **nearly all of the genuinely
    useful instructional film on the Internet Archive is NC or ND**, so this is the check
    standing between a good idea and an unshippable pack."""
    ok, why = media.licence_is_free(url)

    assert ok is False
    assert "condition 3" in why


@pytest.mark.parametrize("url", [PD, BY, "https://creativecommons.org/publicdomain/zero/1.0/",
                                 "http://creativecommons.org/licenses/by-sa/3.0/us/",
                                 "https://creativecommons.org/publicdomain/mark/1.0/"])
def test_the_free_licences_are_accepted(url):
    assert media.licence_is_free(url)[0] is True


def test_an_item_with_no_licence_at_all_is_refused():
    """Most of the Prelinger collection is like this. An unstated licence is not a free one,
    and a host that lets an uploader leave the field blank is not making a claim."""
    ok, why = media.licence_is_free(None)

    assert ok is False
    assert "unstated" in why or "no licence" in why


# -- the date, which is the trap ---------------------------------------------------------


def test_a_public_domain_claim_on_a_recording_too_new_to_have_one_is_refused():
    """**The Internet Archive carries 1927 recordings marked public domain.** Two were in an
    earlier draft of the music pack: a Blind Lemon Jefferson and a Carter Family side, both
    marked `creativecommons.org/licenses/publicdomain/`, both in copyright in the United States
    until 1 January 2028. The upstream mark was wrong and only the date caught it."""
    with pytest.raises(media.BuildError) as raised:
        media.check_public_domain_year({"date": "1927"}, PD)

    assert "1927" in str(raised.value)
    assert "2028" in str(raised.value)


def test_a_public_domain_claim_with_no_date_is_refused():
    """Nothing can tell whether the claim is true, and a pack is not the place to find out."""
    with pytest.raises(media.BuildError):
        media.check_public_domain_year({"title": "no date here"}, PD)


def test_a_recording_from_1925_or_earlier_passes():
    media.check_public_domain_year({"date": "1925"}, PD)
    media.check_public_domain_year({"date": "1901-01-01"}, PD)


def test_the_date_is_not_checked_for_an_attribution_licence():
    """A CC BY item is licensed by whoever holds the copyright, so its date says nothing about
    whether they were entitled to. Applying the public-domain arithmetic to it would refuse
    every living musician who has ever given work away -- which is where the good modern music
    on this host actually is."""
    media.check_public_domain_year({"date": "2020"}, BY)


# -- what came back when the builder met real compilations --------------------------------


def test_a_compilation_whose_date_is_its_upload_date_is_refused():
    """`InternationalFolkDances` is 555 tracks from forty countries, marked public domain, and
    dated 2009 -- which is when somebody uploaded it, not when anything on it was recorded. The
    description says the tracks are 78rpm transcriptions; the filenames name Columbia, Decca,
    Jugoton and Kismet, which are mid-century labels. Some of it is certainly still in
    copyright and nothing in the item says which.

    Refusing it cost this pack its best world music, and shipping it would have made every
    licence record in the manifest a guess."""
    with pytest.raises(media.BuildError) as raised:
        media.check_public_domain_year({"date": "2009-11-02"}, PD)

    assert "2009" in str(raised.value)


# -- the file ----------------------------------------------------------------------------


def test_a_file_that_is_a_different_size_upstream_is_refused(tmp_path):
    """Same name, different bytes, means the item was re-uploaded and the pack was chosen
    against something that is no longer there."""
    opener = Opener(item(files=[{"name": "track.mp3", "format": "VBR MP3", "size": "999"}]))

    with pytest.raises(media.BuildError) as raised:
        media.build_title(title(), tmp_path, opener=opener, fetch=False)

    assert "different file under the same name" in str(raised.value)


def test_a_download_that_stops_early_is_refused_and_leaves_nothing_behind(tmp_path):
    opener = Opener(item(), payload=b"x" * 400)

    with pytest.raises(media.BuildError) as raised:
        media.build_title(title(), tmp_path, opener=opener, fetch=True)

    assert "stopped at 400 of 1000" in str(raised.value)
    assert not (tmp_path / "content/a-recording.mp3").exists()


def test_a_licence_that_changed_since_the_pack_was_chosen_is_refused(tmp_path):
    opener = Opener(item(licence=BY, date="2020"))

    with pytest.raises(media.BuildError) as raised:
        media.build_title(title(expect_licenseurl=PD), tmp_path, opener=opener, fetch=False)

    assert "licence changed upstream" in str(raised.value)


# -- what a good title produces -----------------------------------------------------------


def test_a_verified_title_becomes_a_manifest_entry_with_its_licence_and_length(tmp_path):
    opener = Opener(item())

    entry = media.build_title(title(), tmp_path, opener=opener, fetch=True)

    assert entry["kind"] == "audio"
    assert entry["artifacts"][0]["path"] == "content/a-recording.mp3"
    assert entry["artifacts"][0]["duration_seconds"] == 150
    assert entry["artifacts"][0]["sha256"] != "0" * 64
    assert entry["licence"]["expression"] == "Public-Domain"
    assert entry["upstream"]["source_url"] == "https://archive.org/details/arch1"
    assert (tmp_path / "content/a-recording.mp3").read_bytes() == b"x" * 1000


def test_an_attribution_licence_records_who_has_to_be_credited(tmp_path):
    """CC BY is an obligation rather than a formality, and the place it gets discharged is the
    page a reader opens -- which prints this field."""
    opener = Opener(item(licence=BY, date="2020"))

    entry = media.build_title(title(), tmp_path, opener=opener, fetch=False)

    assert entry["licence"]["expression"] == "CC-BY-4.0"
    assert "Attribution required" in entry["licence"]["notes"]
    assert entry["licence"]["field_of_use_restriction"] is False


def test_a_refused_title_does_not_stop_the_pack_but_is_reported(tmp_path):
    """One bad item should not cost the other seventeen, and a silent skip is how a pack ends
    up smaller than its definition with nobody noticing."""
    definition = {
        "schema": media.DEFINITION_SCHEMA,
        "pack": {"id": "p", "name": "P", "version": "1.0.0", "description": "d",
                 "languages": ["en"], "jurisdictions": ["US"]},
        "titles": [title(), title(id="bad", expect_size_bytes=5)],
    }
    manifest, refused = media.build(definition, tmp_path, opener=Opener(item()), fetch=False)

    assert [c["id"] for c in manifest["contents"]] == ["a-recording"]
    assert len(refused) == 1
    assert refused[0]["id"] == "bad"


# -- and the definitions this repository ships --------------------------------------------


@pytest.mark.parametrize("name", ["music-starter", "film-starter"])
def test_the_shipped_definitions_are_readable_and_name_a_free_licence_per_title(name):
    """A definition is checked in; the pack it builds is not. This is what stands between the
    two, and it runs without a network."""
    root = Path(__file__).resolve().parents[1]
    definition = media.load_definition(root / "content-packs" / (name + ".json"))

    assert definition["pack"]["id"] == name
    assert definition["titles"]
    for entry in definition["titles"]:
        ok, why = media.licence_is_free(entry["expect_licenseurl"])
        assert ok, "{0}: {1}".format(entry["id"], why)
        assert entry["why"].strip(), "{0} has no reason recorded".format(entry["id"])
        assert entry["media_type"].split("/")[0] in ("audio", "video")
