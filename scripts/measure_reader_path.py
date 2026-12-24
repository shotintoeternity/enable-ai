"""What a reader has to get through, on the path from the front page to a book.

Every page in this interface was argued for on its own. Nothing has ever counted what a reader
meets across all of them at once, and the reader this is for may never have used an interface
before, may be reading their second or third language, and is holding a phone in a room with
one bulb. This counts it.

Two numbers per page, and the difference between them is the whole point:

- **Interface words** are the hub's own text: headings, labels, buttons, notices, the sentence
  under the answer saying where it came from. This is what a reader has to get through *before*
  they reach what they came for, and it is the number that should be small.
- **Content words** are what they came for: what the model wrote, what a book says, the
  passages, a title and its author, and the reader's own question echoed back. Cutting these
  would not be simplification -- it would be removing the answer.

A third number, **choices**, counts the things a reader has to decide between: links, buttons,
boxes to type in, options in a dropdown. Two pages with the same word count are not equally
easy if one of them asks a reader to pick from fourteen things and the other from two.

Every page is counted **in every language the hub offers**, and the worst one is what a page
costs. A
translation is not the same size as its original: `Preguntar` is longer than `Ask`, and a page
that fits on a phone in English may not in Portuguese.

**`--library-root` decides what is being measured, and the two answers are not the same.**
Over `examples/content-packs` -- nine chunks, two titles -- this counts the interface's own
furniture, which is identical at any scale, and it runs on a development machine because
counting words in markup is not heavy. Over the real archive on the build machine it also
counts what the library *does with* 59,585 titles, and that is where `/library` was found
putting 59,593 links on one page. Run it both ways; the output names which one it was.

The answer states are built from real passages out of whichever library is given, with the
model's half filled in by hand, because neither machine is asked to run a model here.

The machine is named in the output. Nothing here contacts a network.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_web.library import load_packs, shelf_titles  # noqa: E402
from villagewell_web.server import HubInterface, hub_config  # noqa: E402
from villagewell_web.words import LANGUAGES  # noqa: E402

#: The question the path is walked with. It is the front page's own placeholder, and it is one
#: the fixture pack actually answers -- three passages rather than a refusal, so the answer
#: states below are built over real retrieval instead of over an empty list.
QUESTION = "how do I make drinking water safe"

#: A question no library has anything for, so the refusal page is measured on a real refusal.
#: Every state a reader can reach has to be rendered by something here, or it is a page whose
#: words nobody counts and nobody checks for still being English.
#:
#: **It is nonsense rather than a word, and that is the point.** This started as `soap`, which
#: the nine-chunk fixture genuinely had nothing for -- and which 59,585 books obviously do, so
#: the first run against the real archive stopped rather than quietly measuring the answered
#: page under the refusal's name. A refusal has to be provoked by something no book can match,
#: at any scale.
REFUSED_QUESTION = "qzzwxjv nrrkplth"

#: Tags whose text is never on the page.
INVISIBLE_TAGS = {"script", "style", "head", "title", "meta", "link"}

#: Tags whose text is the content a reader came for.
#:
#: `blockquote` is a retrieved passage: a book's own words, quoted. Counting it as interface
#: furniture would say the interface got heavier every time it showed a longer quotation, which
#: is backwards -- the quotation is the evidence.
#:
#: `dd` is the other half of a provenance or licence record. The `dt` beside it -- *Source*,
#: *Last checked* -- is the hub's word for a field and is counted; what the manifest recorded
#: under it is the pack's, and is not.
CONTENT_TAGS = {"blockquote", "dd"}

#: Classes whose text is the content a reader came for, and which are therefore not counted as
#: interface words. Each is here for a stated reason:
#:
#: - `question`, `asked`, `term`: the reader's own words, printed back at them. A reader does
#:   not have to read what they just typed.
#: - `title`, `by`, `packmeta`, `packname`, `meta`: a book's name, its author, what kind of
#:   thing it is, its licence, and what a collection says about itself. These come from a pack
#:   manifest, not from this interface.
#: - `where`: which section of a book a passage came from. The book's own name for that place.
#:   The line span that used to sit beside it was the hub's words, and that is exactly why it
#:   is gone: it could not be translated where it was, and did not deserve translating.
#: - `hostname`: the hub's address. A proper noun, and untranslatable.
#: - `doc`, `booktitle`, `byline`: the book itself, its name and its author. A reading view is
#:   almost entirely this, and it should be.
CONTENT_CLASSES = {
    "question", "asked", "term", "title", "by", "packmeta", "packname", "meta", "where",
    "hostname", "doc", "booktitle", "byline",
}

#: Containers holding what a model or a book wrote. Inside one of these, an element with no
#: class of its own is content -- `pages._paragraphs` renders the answer as unclassed `p`, `h3`,
#: `ol` and `li` -- while an element that *has* a class is the hub's own furniture around it:
#: `p.from` says where the answer came from, `p.took` says how long it took, `p.why` explains a
#: refusal. That is the seam, and it holds because the hub classes everything it says itself.
CONTENT_CONTAINERS = {"answer", "library", "followed"}

#: What counts as a choice. `summary` is the toggle on a `<details>`, which is a thing a reader
#: has to decide whether to open.
#:
#: **A `<select>` counts once, and its `<option>`s count for nothing.** They used to count one
#: each, which was wrong in a way that mattered: a collapsed select shows a single value until
#: a reader opens it, so its options are not words on the page and not decisions in front of
#: anybody. Counting them made the language picker look like the most expensive thing on the
#: hub and put pressure on exactly the wrong lever -- fewer languages -- to satisfy a budget
#: meant to protect readers. Offering a language costs a row in a list nobody has to read.
CHOICE_TAGS = {"a", "button", "summary", "select"}

#: Tags whose text is inside a control rather than on the page.
COLLAPSED_TAGS = {"select"}

#: Runs of text that are the same in every language because they are supposed to be, and which
#: therefore do not mean a string was forgotten.
#:
#: The hub's own name is a proper noun. So is every language's name in the dropdown: they are
#: written in their own script precisely so that they do *not* change with the interface, which
#: is what lets a reader who cannot read the page find the one they can. And a citation marker
#: has to match the `[C1]` the model wrote in the paragraph above it, in any language.
SAME_IN_EVERY_LANGUAGE = {"The Village Well", "Enable AI Hub", "Enable AI"} | {
    language["endonym"] for language in LANGUAGES
}


def _is_citation_marker(run):
    return run.strip("[]").lstrip("C").isdigit() and run.strip("[]").startswith("C")


def _units(text):
    """How many things a reader has to read in a run of text.

    Whitespace-separated words, except that **CJK is counted by character**. Chinese is written
    without spaces, so splitting on whitespace counts a whole sentence as one word and would
    report the Chinese front page as a third the size of the English one -- which would make
    the language with the least room on a small screen look like the cheapest. One Han
    character is not one word, but it is far closer than one sentence is.
    """
    cjk = sum(
        1
        for ch in text
        if "぀" <= ch <= "ヿ"  # kana
        or "㐀" <= ch <= "䶿"  # CJK extension A
        or "一" <= ch <= "鿿"  # CJK unified ideographs
    )
    rest = "".join(
        " " if ("぀" <= ch <= "ヿ" or "㐀" <= ch <= "䶿"
                or "一" <= ch <= "鿿") else ch
        for ch in text
    )
    return cjk + sum(1 for word in rest.split() if any(ch.isalnum() for ch in word))


class PageCount(HTMLParser):
    """Reads one rendered page and separates the hub's own words from the reader's and the
    books'.

    A parser rather than a regular expression, because the thing being counted is *visible*
    text and visibility is a property of where a tag sits, not of what it looks like.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.interface_words = 0
        self.content_words = 0
        self.choices = 0
        #: Every run of the hub's own text, as it appears. Two renders of the same page in two
        #: languages can be compared run by run, and a run that is identical in both is a
        #: string nobody translated.
        self.interface_runs = []
        self._stack = []

    # -- what is open right now -------------------------------------------------------------

    def _in(self, predicate):
        return any(predicate(frame) for frame in self._stack)

    @property
    def _invisible(self):
        if self._in(lambda frame: frame["tag"] in INVISIBLE_TAGS):
            return True
        # Inside a collapsed control. One of its values is on the page; the rest are behind a
        # tap, and the one showing is the reader's own previous choice rather than the hub's
        # words. Neither is something a reader must get through to reach what they came for.
        return self._in(lambda frame: frame["tag"] in COLLAPSED_TAGS)

    @property
    def _content(self):
        if self._in(lambda frame: frame["tag"] in CONTENT_TAGS):
            return True
        if self._in(lambda frame: frame["classes"] & CONTENT_CLASSES):
            return True
        # Inside a container of written prose, an unclassed element is the prose and a classed
        # one is the hub talking about it. The innermost frame is what decides.
        for frame in reversed(self._stack):
            if frame["classes"] & CONTENT_CONTAINERS:
                return True
            if frame["classes"]:
                return False
        return False

    # -- the parser -------------------------------------------------------------------------

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        self._stack.append({"tag": tag, "classes": classes})

        if tag == "a" and "href" not in attributes:
            # `library_page` renders an empty collection as an `<a>` with nowhere to go. It is
            # not a choice, because there is nothing to choose.
            return
        if tag == "input":
            if attributes.get("type") == "hidden":
                # The language carried through a form. A reader never sees it.
                return
            self.choices += 1
            return
        if tag in CHOICE_TAGS:
            self.choices += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self._stack.pop()

    def handle_endtag(self, tag):
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index]["tag"] == tag:
                del self._stack[index:]
                return

    def handle_data(self, data):
        if self._invisible:
            return
        words = _units(data)
        if not words:
            return
        if self._content:
            self.content_words += words
        else:
            self.interface_words += words
            self.interface_runs.append(" ".join(data.split()))


def read(html):
    counter = PageCount()
    counter.feed(html)
    counter.close()
    return counter


def count(counter):
    return {
        "interface_words": counter.interface_words,
        "content_words": counter.content_words,
        "choices": counter.choices,
    }


def untranslated(english, other):
    """The hub's own sentences that came out the same in two different languages.

    This is how the interface says what it has not translated, rather than a person keeping a
    list. Two renders of one page, one in English and one in a language that shares no words
    with English, compared run by run: anything identical in both is a string still sitting in
    the markup instead of in `words.py`.

    Kiswahili is the comparison used, because it is written in the Latin alphabet -- so a run
    that failed to translate looks identical rather than merely different-looking -- and shares
    no vocabulary with English that would produce a false match.
    """
    shared = set(english.interface_runs) & set(other.interface_runs)
    return sorted(
        run
        for run in shared
        if run not in SAME_IN_EVERY_LANGUAGE
        and any(ch.isalpha() for ch in run)
        and not _is_citation_marker(run)
    )


#: A model's paragraph and a grounded one, written here rather than by a model.
#:
#: There is no model on a development machine and this measurement does not want one: what is
#: being counted is the furniture around an answer, not the answer. These stand in for it at a
#: plausible length so the page has something to lay out. They are **not** model output and
#: nothing here should be read as one.
FIXTURE_ANSWER = (
    "Boiling is the surest way. Bring the water to a rolling boil for one minute, then let it "
    "cool covered. If you cannot boil it, let the sediment settle and pour the clear water "
    "off, then filter it through clean cloth. If anyone is already ill from the water, find "
    "medical help."
)
FIXTURE_LIBRARY_ANSWER = (
    "The books on this hub describe straining water through cloth and letting it stand so the "
    "sediment falls before it is drunk [C1]."
)


def states(desk, question):
    """The answer page in every state a reader can actually arrive at.

    Each is a real record from the desk -- real retrieval, real passages from the fixture index
    -- with the halves a model would have filled in filled in by hand. They are counted
    separately because they are different pages to read: the one a reader waits on is not the
    one they end up with, and a hub with no model attached is what a hub looks like before
    anybody has copied one onto it.
    """
    base = desk.ask(question)
    if base is None:
        raise SystemExit("the desk had nothing to say about {0!r}".format(question))

    #: A question this library genuinely has nothing for. Asked rather than constructed, so
    #: the refusal state is the one a reader would actually meet.
    refused = desk.ask(REFUSED_QUESTION)
    if refused is None or refused["status"] != "no_source":
        raise SystemExit(
            "{0!r} was expected to find nothing and did not; the refusal state is "
            "unmeasured.".format(REFUSED_QUESTION)
        )

    waiting = dict(base, status="working", partial="", library_status="working")
    part_written = dict(
        base,
        status="working",
        partial=FIXTURE_ANSWER[:120],
        library_status="working",
    )
    answered = dict(
        base,
        status="ready",
        answer=FIXTURE_ANSWER,
        wall_seconds=62.6,
        library_status="ready",
        library_answer=FIXTURE_LIBRARY_ANSWER,
    )
    uncovered = dict(
        base,
        status="ready",
        answer=FIXTURE_ANSWER,
        wall_seconds=62.6,
        library_status="uncovered",
    )
    # A page carrying a conversation, and the two ways answering can go wrong. These are here
    # because a string only gets counted -- and only gets checked for being English -- on a
    # page some state actually renders. `thread_block`, `forgotten_note` and the two failure
    # notices were translated on 19 August and were guarded by nothing until this list grew.
    threaded = dict(
        answered,
        forgotten=True,
        following="model",
        thread=[
            {
                "question": "how do I make drinking water safe",
                "answer": FIXTURE_ANSWER,
                "on": "model",
                "url": "/ask?q=how+do+I+make+drinking+water+safe",
            }
        ],
    )
    failed = dict(base, status="failed", answer=None, library_status="failed")
    interrupted = dict(
        base, status="interrupted", answer=FIXTURE_ANSWER[:160], library_status="skipped"
    )
    return [
        ("ask-waiting", "The page a reader lands on, before any word is written", waiting),
        ("ask-part-written", "Half an answer, while the model is still typing", part_written),
        ("ask-answered", "Both answers, the passages, and both follow-up boxes", answered),
        ("ask-uncovered", "The model answered and no book on this hub backs it up", uncovered),
        ("ask-no-model", "A hub with no model copied onto it yet", dict(base)),
        ("ask-threaded", "A follow-up, with the turn it follows and a forgotten parent",
         threaded),
        ("ask-failed", "The answer could not be written at all", failed),
        ("ask-interrupted", "The answer stopped part-way and was kept anyway", interrupted),
        # The ninth state, and the one that was measured by nothing until 19 August: the hub
        # has neither a passage nor a model, and has to say so. Built from a real refusal
        # rather than from an override, because that is the only state here the fixture
        # produces on its own.
        ("ask-refused", "Nothing found and nothing to write with", refused),
    ]


def pages(interface, question):
    """Every page on the reader's path, as `(name, note, render)`.

    `render` takes a language code and returns the page as the hub would send it.

    The path is the one a reader walks: they join, the front page opens, they ask, they read
    the answer, they look at where it came from, and some of them go on into the books. The two
    pages at the end -- `/search` and `/catalogue` -- are not on that path. They are where a
    reader goes who wants to hold the words themselves, and they are counted anyway, because a
    page nobody counted is how the interface grows.
    """
    from villagewell_web.pages import ask_page  # noqa: PLC0415

    # A library with no index is not a small version of a library with one -- every page that
    # would answer a question renders its "nothing here can be searched yet" branch instead.
    # Counted, that comes back as pages mysteriously over budget, which is a true statement
    # about the wrong thing. Say what is actually wrong.
    if not interface.desk.searchable:
        raise SystemExit(
            "nothing under {0} carries an index, so none of the answering pages exist to be "
            "counted. `index.sqlite3` is a build product and is not in the repository; "
            "`make content-demo` builds one for the example pack.".format(
                interface.library_root
            )
        )

    hub = interface.hub
    packs = interface.packs()

    # **The first pack is not necessarily a pack of books.** It was until 24 August 2026, when
    # a media fixture sorted ahead of it alphabetically and this quietly stopped measuring the
    # reading view at all -- it measured a page with a player on it and called it `reading`,
    # and the only sign was a ceiling moving. Each page below now asks for the kind of title it
    # is a page for.
    def first_title(kind):
        for pack, title in shelf_titles(packs, kind):
            return pack, title
        return None, None

    first, title = first_title("books")
    music_pack, music_title = first_title("music")
    film_pack, film_title = first_title("film")

    def served(path, **query):
        def render(code):
            request = {key: [value] for key, value in query.items()}
            if code != "en":
                request["lang"] = [code]
            return interface.respond(path, request).body.decode("utf-8")

        return render

    def answer_state(record):
        def render(code):
            from villagewell_web.words import Words  # noqa: PLC0415

            return ask_page(hub, record, searchable=True, words=Words(code))

        return render

    entries = [
        ("front", "The first page a reader sees, and for most of them the only one", served("/")),
        # The same page as it arrives in a phone's sign-in window, which is where a reader
        # actually meets this hub for the first time. It carries one sentence the plain front
        # page does not, and that sentence was English in every language until something
        # rendered this state and counted it.
        ("front-portal", "The front page inside the phone's sign-in window",
         served("/", **{"from": "portal"})),
    ]
    for name, note, record in states(interface.desk, question):
        entries.append((name, note, answer_state(record)))
    entries.append(("library", "Every collection and title on the hub", served("/library")))
    # Both shelves in both states. A shelf with something on it and a shelf with nothing on it
    # are different pages carrying different sentences, and the empty one is the state a hub
    # actually ships in -- which is exactly the kind of state this count exists to stop being
    # English in every language. `shelf_page` is called directly for the empty half because
    # the fixture library has both shelves filled and no request reaches that branch.
    def empty_shelf(kind):
        def render(code):
            from villagewell_web.pages import shelf_page  # noqa: PLC0415
            from villagewell_web.words import Words  # noqa: PLC0415

            return shelf_page(hub, kind, [], words=Words(code))

        return render

    entries.extend(
        [
            ("music", "The music shelf, with recordings on it", served("/music")),
            ("music-empty", "The music shelf on a hub that has none", empty_shelf("music")),
            ("film", "The film shelf, with films on it", served("/film")),
            ("film-empty", "The film shelf on a hub that has none", empty_shelf("film")),
        ]
    )
    if music_pack and music_title:
        entries.append(
            (
                "listening",
                "One recording, with where it came from and what it is licensed under",
                served("/library/{0}/{1}".format(music_pack.get("id"), music_title.get("id"))),
            )
        )
    if film_pack and film_title:
        entries.append(
            (
                "watching",
                "One film, with where it came from and what it is licensed under",
                served("/library/{0}/{1}".format(film_pack.get("id"), film_title.get("id"))),
            )
        )
    if first and title:
        entries.append(
            (
                "reading",
                "One book, opened at the passage an answer cited",
                served("/library/{0}/{1}".format(first.get("id"), title.get("id"))),
            )
        )
    def unsearchable_search():
        """`/search` on a hub whose packs are copied but not indexed.

        There is no request that reaches this branch here -- the fixture library carries an
        index, and `pages()` refuses to run against one that does not -- so it is rendered
        directly. It is the same reason the answer states above are built by hand: a state
        nobody renders is a state whose words nobody counts and nobody checks for still being
        English, which is exactly how the sentence in the phone's sign-in window stayed English
        in every language for as long as it did.
        """
        from villagewell_web.pages import search_page  # noqa: PLC0415
        from villagewell_web.words import Words  # noqa: PLC0415

        def render(code):
            return search_page(hub, "", [], {}, searchable=False, words=Words(code))

        return render

    entries.extend(
        [
            ("not-found", "An address the hub does not serve", served("/nowhere")),
            ("search", "The books' own index, with the reader holding the words",
             served("/search", q=question)),
            # The three states `/search` has besides a page of hits. Each carries sentences
            # the answered page does not, and until 23 August 2026 none of them was rendered
            # by anything -- so all three were English in every language and the check that
            # exists to catch exactly that was walking past them.
            ("search-empty", "The search box before anything has been typed into it",
             served("/search")),
            ("search-nothing", "A search the books have nothing for",
             served("/search", q=REFUSED_QUESTION)),
            ("search-unindexed", "A hub whose books are copied but not yet indexed",
             unsearchable_search()),
        ]
    )
    # `/catalogue` is only a page on a hub that carries a catalogue, and the fixture does not.
    # Asking for it here answers 404, so counting it would have reported the not-found page
    # twice under two names -- a page that looks measured and is not.
    if interface.catalogue() is not None:
        entries.append(("catalogue", "Every work the catalogue knows of", served("/catalogue")))
    else:
        print(
            "skipped: /catalogue -- this library carries no catalogue, so the hub answers 404 "
            "there and there is no page to count.",
            file=sys.stderr,
        )
    return entries


def machine_facts():
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }


def measure(interface, question):
    results = []
    for name, note, render in pages(interface, question):
        counters = {
            language["code"]: read(render(language["code"])) for language in LANGUAGES
        }
        per_language = {code: count(counter) for code, counter in counters.items()}

        worst_words = max(per_language, key=lambda code: per_language[code]["interface_words"])
        worst_choices = max(per_language, key=lambda code: per_language[code]["choices"])
        still_english = untranslated(counters["en"], counters["sw"])
        results.append(
            {
                "page": name,
                "note": note,
                "english": per_language["en"],
                # What the page costs is what its most expensive language costs. A budget set
                # on the English page is a budget every other language quietly exceeds.
                "worst": {
                    "interface_words": {
                        "language": worst_words,
                        "count": per_language[worst_words]["interface_words"],
                    },
                    "choices": {
                        "language": worst_choices,
                        "count": per_language[worst_choices]["choices"],
                    },
                },
                # What a reader who picked a language still gets in English.
                "untranslated": still_english,
                "untranslated_words": sum(_units(run) for run in still_english),
                "languages": per_language,
            }
        )
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--library-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "examples/content-packs",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--question", default=QUESTION)
    args = parser.parse_args(argv)

    packs = load_packs(args.library_root)
    interface = HubInterface(hub_config(), args.library_root, endpoint=None)
    results = measure(interface, args.question)

    record = {
        "measurement": "wp5-reader-path",
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": machine_facts(),
        "library": {
            "root": str(args.library_root),
            "fixture": True,
            "packs": [pack.get("id") for pack in packs],
            "titles": sum(len(pack.get("titles") or []) for pack in packs),
        },
        "question": args.question,
        "languages": [language["code"] for language in LANGUAGES],
        "pages": results,
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    width = max(len(result["page"]) for result in results)
    header = "{0}  {1:>11}  {2:>9}  {3:>8}  {4:>13}".format(
        "page".ljust(width), "interface", "choices", "content", "still English"
    )
    print(header)
    print("-" * len(header))
    for result in results:
        worst = result["worst"]
        print("{0}  {1:>11}  {2:>9}  {3:>8}  {4:>13}".format(
            result["page"].ljust(width),
            "{0} ({1} {2})".format(
                result["english"]["interface_words"],
                worst["interface_words"]["count"],
                worst["interface_words"]["language"],
            ),
            "{0} ({1})".format(result["english"]["choices"], worst["choices"]["count"]),
            result["english"]["content_words"],
            "{0} of {1}".format(
                result["untranslated_words"], result["english"]["interface_words"]
            ),
        ))
    total = sum(result["english"]["interface_words"] for result in results)
    left = sum(result["untranslated_words"] for result in results)
    print("\nInterface words in English, with the worst of the {0} languages in brackets."
          .format(len(LANGUAGES)))
    print(
        "{0} of {1} interface words on the path are still English after a reader picks "
        "another language.".format(left, total)
    )
    # Which library this was, said in the output rather than assumed by whoever reads it. The
    # line used to read "fixture packs, not the archive" unconditionally, which stopped being
    # true the first time this was pointed at 59,585 books.
    print(
        "Measured over {0}: {1} pack(s), {2} title(s). No model was asked anything.".format(
            args.library_root,
            len(packs),
            sum(len(pack.get("titles") or []) for pack in packs),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
