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


@pytest.fixture(autouse=True)
def _no_cached_metadata():
    """One fetch per item is right on a 565-track collection and wrong between tests, where
    every case reuses the same identifier and would otherwise answer with the last one's."""
    media._METADATA_CACHE.clear()
    yield
    media._METADATA_CACHE.clear()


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
    assert "is worse than one that failed to fetch" in str(raised.value)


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
    cutoff = definition["pack"].get("public_domain_year")
    for entry in definition["titles"]:
        # A pre-1931 film carries no licence field and does not need one; its date is the
        # evidence. Anything newer has to say what licence it is under.
        year = int(str(entry.get("topics", [""])[-1])) if str(entry.get("topics", [""])[-1]).isdigit() else None
        ok, why = media.licence_is_free(entry["expect_licenseurl"], year=year, public_domain_year=cutoff)
        assert ok, "{0}: {1}".format(entry["id"], why)
        assert entry["why"].strip(), "{0} has no reason recorded".format(entry["id"])
        assert entry["media_type"].split("/")[0] in ("audio", "video")


# -- the owner's override ----------------------------------------------------------------


def test_the_owner_can_accept_a_title_whose_provenance_does_not_check_out():
    """`InternationalFolkDances` is 555 tracks from seventy countries and by a distance the best
    world music on the Archive. It is marked public domain and dated by its 2009 upload, so no
    per-track recording date is checkable, and the date guard refused all of it.

    Whether to carry it anyway is the project owner's call and not this script's: they own the
    hub and they carry the risk. A builder that overrules them decides what a library may hold."""
    caveat = media.check_public_domain_year(
        {"date": "2009"}, PD, owner_accepted="the owner wants the folk dances"
    )

    assert caveat
    assert "2009" in caveat
    assert "the owner wants the folk dances" in caveat


def test_an_accepted_title_says_so_in_the_manifest_rather_than_passing_quietly(tmp_path):
    """The override is not a way to make the check silent. A partner reading the pack has to be
    able to see which records rest on somebody's judgement and drop exactly those."""
    opener = Opener(item(date="2009"))

    entry = media.build_title(
        title(owner_accepted="the owner wants the folk dances"), tmp_path, opener=opener, fetch=False
    )

    assert entry["owner_accepted"] is True
    assert "PROVENANCE:" in entry["licence"]["notes"]
    # And it does not reach a default image on its own say-so.
    assert entry["licence"]["default_image_allowed"] is False


def test_a_title_that_checks_out_is_not_marked_accepted_and_may_ship(tmp_path):
    entry = media.build_title(title(), tmp_path, opener=Opener(item()), fetch=False)

    assert "owner_accepted" not in entry
    assert entry["licence"]["default_image_allowed"] is True
    assert "PROVENANCE:" not in entry["licence"]["notes"]


def test_the_override_does_not_reach_a_licence_that_forbids_the_use(tmp_path):
    """Accepting an unverifiable date is a judgement about evidence. An NC licence is not
    missing evidence -- it is a restriction somebody wrote down on purpose, and no flag here
    turns it off."""
    opener = Opener(item(licence="https://creativecommons.org/licenses/by-nc/4.0/"))

    with pytest.raises(media.BuildError) as raised:
        media.build_title(title(owner_accepted="wanted anyway"), tmp_path, opener=opener, fetch=False)

    assert "condition 3" in str(raised.value)


def test_one_collection_is_fetched_once_however_many_tracks_come_off_it(tmp_path):
    """565 titles from two items should ask the Internet Archive twice, not 565 times."""
    calls = []

    class Counting(Opener):
        def __call__(self, request, timeout=None):
            calls.append(request.full_url)
            return super().__call__(request, timeout)

    opener = Counting(item())
    for index in range(5):
        media.build_title(title(id="t%d" % index), tmp_path, opener=opener, fetch=False)

    assert sum(1 for url in calls if "/metadata/" in url) == 1


# -- surviving a long fetch ---------------------------------------------------------------


def test_a_file_already_on_disk_at_the_right_size_is_not_fetched_again(tmp_path):
    """This is what makes a 565-track build resumable. It is here because a real run died at
    track 83 on one `HTTP 500` and threw away 183 MB that were already down."""
    target = tmp_path / "content/a-recording.mp3"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x" * 1000)

    calls = []

    class Counting(Opener):
        def __call__(self, request, timeout=None):
            calls.append(request.full_url)
            return super().__call__(request, timeout)

    entry = media.build_title(title(), tmp_path, opener=Counting(item()), fetch=True)

    assert not [url for url in calls if "/download/" in url]
    assert entry["artifacts"][0]["sha256"] != "0" * 64


def test_a_transient_server_error_is_retried_rather_than_ending_the_build(tmp_path):
    """The metadata path had retries and the download path did not, so one 500 from the
    Internet Archive ended a twenty-minute run."""
    import urllib.error

    state = {"failures": 2}

    class Flaky(Opener):
        def __call__(self, request, timeout=None):
            if "/download/" in request.full_url and state["failures"]:
                state["failures"] -= 1
                raise urllib.error.HTTPError(request.full_url, 500, "boom", {}, None)
            return super().__call__(request, timeout)

    entry = media.build_title(title(), tmp_path, opener=Flaky(item()), fetch=True)

    assert state["failures"] == 0
    assert (tmp_path / "content/a-recording.mp3").read_bytes() == b"x" * 1000
    assert entry["artifacts"][0]["size_bytes"] == 1000


def test_a_download_that_keeps_failing_is_given_up_on_and_leaves_nothing(tmp_path):
    opener = Opener(item(), payload=b"x" * 400)

    with pytest.raises(media.BuildError) as raised:
        media.build_title(title(), tmp_path, opener=opener, fetch=True)

    assert "after 3 attempts" in str(raised.value)
    assert not (tmp_path / "content/a-recording.mp3").exists()


# -- public domain by expiry, which has no licence field to read --------------------------


def test_an_old_film_with_no_licence_field_is_public_domain_on_its_date():
    """**This is the check that cost this project its film catalogue for two days.** A Creative
    Commons URL is something an uploader types; a film whose copyright expired has nobody to
    type one. Requiring the field excluded 5,093 pre-1931 features -- Caligari, Potemkin,
    Keaton, the Chaplin shorts -- and left a shelf of five."""
    ok, why = media.licence_is_free(None, year=1924, public_domain_year=1930)

    assert ok is True, why


def test_a_film_with_no_licence_field_and_a_date_inside_copyright_is_still_refused():
    ok, why = media.licence_is_free(None, year=1955, public_domain_year=1930)

    assert ok is False
    assert "1955" in why and "1930" in why


def test_no_licence_and_no_date_is_refused():
    ok, why = media.licence_is_free(None, year=None, public_domain_year=1930)

    assert ok is False


def test_a_pack_that_sets_no_public_domain_year_still_needs_a_licence():
    """The music packs set 1925 and the film pack sets 1930. A pack that sets neither has not
    said what it thinks it is carrying, and is not given the benefit of the doubt."""
    ok, why = media.licence_is_free(None, year=1800, public_domain_year=None)

    assert ok is False
    assert "no public-domain year" in why


def test_the_two_cutoffs_are_different_and_the_pack_says_which_it_uses():
    """Sound recordings were carved out of ordinary copyright until the Music Modernization Act
    and run on their own schedule; films never were. Confusing the two costs a catalogue in one
    direction and ships something still in copyright in the other."""
    assert media.PUBLIC_DOMAIN_RECORDING_YEAR == 1925
    assert media.PUBLIC_DOMAIN_WORK_YEAR == 1930

    # A 1928 film is free; a 1928 recording is not.
    media.check_public_domain_year({"date": "1928"}, PD, cutoff=1930)
    with pytest.raises(media.BuildError):
        media.check_public_domain_year({"date": "1928"}, PD, cutoff=1925)


def test_the_film_pack_declares_its_cutoff():
    root = Path(__file__).resolve().parents[1]
    definition = media.load_definition(root / "content-packs/film-starter.json")

    assert definition["pack"]["public_domain_year"] == 1930
    assert len(definition["titles"]) > 30
