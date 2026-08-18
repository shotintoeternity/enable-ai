"""Render the hub's pages as HTML.

These are whole documents built on the server and sent complete. There is no client-side
router, no hydration and no template engine, because `docs/WEB_INTERFACE.md` decided against
all three on where a page is built rather than on what a reader may depend on -- a request
here travels a few metres to a machine in the same room.

Script and images are allowed on these pages, and both are served out of `assets/` like
everything else the hub sends. What has not changed is that no page has yet been given a
path a reader can only take with script.
"""

from __future__ import annotations

import re
from html import escape
from urllib.parse import quote

from enable_ai_content.answer import UNSOURCED_NOTICE

from .ask import MAX_REMEMBERED
from .library import language_names, readable_artifact

STYLESHEET = "/style.css"
ICON = "/icon.svg"

#: The one script the hub serves. It replaces the answer region as the model writes, and the
#: page works without it -- see `document`'s `refresh` and docs/WEB_INTERFACE.md.
SCRIPT = "/ask.js"


def _attr(value):
    return escape(str(value), quote=True)


def _text(value):
    return escape(str(value or ""))


#: A citation marker as the model is asked to write them: `[C1]`.
CITATION_MARKER = re.compile(r"\[(C\d+)\]")


def _cite_links(escaped, cited):
    """Turn `[C1]` in an answer into a link to the passage it claims to come from.

    The page already lists the passages underneath. Until now a reader had to find C2 in
    that list by eye, which on a phone means scrolling past two other books. The marker is
    the one place a reader doubts an answer, so it is the one place that should take them
    to the source.

    Only ids the hub actually retrieved are linked. A model that invents `[C9]` gets plain
    text and no anchor, because a citation that goes nowhere is worse than one that is
    obviously not a link.

    This runs on already-escaped text and inserts markup after the fact, so `cited` is
    checked against a known list rather than trusted from the model's output.
    """

    def link(match):
        if match.group(1) not in cited:
            return match.group(0)
        return '<a class="cite" href="#{0}">[{0}]</a>'.format(match.group(1))

    return CITATION_MARKER.sub(link, escaped)


#: The Markdown a model actually writes. This is a reader's renderer, not a spec
#: implementation: models emit headings, bold runs, numbered steps and bullets, and a reader
#: who is shown `1. **Stay calm**:` instead of a numbered list is being shown the model's
#: transport rather than its answer.
HEADING_LINE = re.compile(r"^\s*(#{1,6})\s+(.*)$")
BULLET_LINE = re.compile(r"^\s*[-*+]\s+(.*)$")
NUMBERED_LINE = re.compile(r"^\s*\d+[.)]\s+(.*)$")
BOLD_RUN = re.compile(r"\*\*(\S(?:[^*]*\S)?)\*\*")
ITALIC_RUN = re.compile(r"(?<![*\w])\*(\S(?:[^*]*\S)?)\*(?!\*)")
CODE_RUN = re.compile(r"`([^`]+)`")


def _inline(escaped, cited):
    """Bold, italic, code and citation links, over text that is already escaped.

    Every one of these requires its closing marker, which is what makes it safe on a half-
    written answer: the page renders four times a second while the model types, and an
    unclosed `**` stays two asterisks until the model finishes the pair rather than turning
    the rest of the answer bold.
    """
    out = CODE_RUN.sub(r"<code>\1</code>", escaped)
    out = BOLD_RUN.sub(r"<strong>\1</strong>", out)
    out = ITALIC_RUN.sub(r"<em>\1</em>", out)
    return _cite_links(out, cited)


def _paragraphs(text, cited=()):
    """Model output as HTML: paragraphs, headings and lists, escaped before anything else.

    The escaping happens line by line on the way in, so nothing a model writes can reach the
    page as markup and there is exactly one path that renders model output. What comes out is
    a small, closed set of tags -- p, h3, ul, ol, li, strong, em, code and the citation link.

    Lines inside a paragraph are joined rather than kept: a model's own wrapping is not the
    author's, and a phone re-wraps to its own width.
    """
    cited = set(cited)
    blocks = []
    paragraph = []
    items = []
    kind = None
    blank = False

    def flush_paragraph():
        if paragraph:
            blocks.append("        <p>{0}</p>".format(_inline(" ".join(paragraph), cited)))
            del paragraph[:]

    def flush_list():
        nonlocal kind
        if items:
            blocks.append(
                "        <{tag}>\n{items}\n        </{tag}>".format(
                    tag=kind,
                    items="\n".join(
                        "          <li>{0}</li>".format(_inline(item, cited))
                        for item in items
                    ),
                )
            )
            del items[:]
        kind = None

    for raw in (text or "").split("\n"):
        line = _text(raw).strip()
        if not line:
            flush_paragraph()
            # A blank line does not close a list. Models put one between numbered steps as
            # often as not, and closing here would turn six steps into six lists of one.
            blank = True
            continue

        heading = HEADING_LINE.match(line)
        if heading:
            flush_paragraph()
            flush_list()
            # h3, because an answer sits under the page's h1 and above its "where this came
            # from" h2. A model's own heading level means nothing about this page.
            blocks.append("        <h3>{0}</h3>".format(_inline(heading.group(2), cited)))
            blank = False
            continue

        numbered = NUMBERED_LINE.match(line)
        bullet = None if numbered else BULLET_LINE.match(line)
        if numbered or bullet:
            flush_paragraph()
            wanted = "ol" if numbered else "ul"
            if kind != wanted:
                flush_list()
                kind = wanted
            items.append((numbered or bullet).group(1))
            blank = False
            continue

        if items and not blank:
            # A wrapped continuation of the item above it.
            items[-1] += " " + line
        else:
            flush_list()
            paragraph.append(line)
        blank = False

    flush_paragraph()
    flush_list()
    return "\n".join(blocks)


def document(hub, title, body, description=None, refresh=None):
    """Wrap page content in the document every hub page shares.

    Every reference in this head points at this hub. That is the promise
    `scripts/validate_no_external_origins.py` enforces.

    `refresh` is how a page waits without JavaScript. It is only ever set on a page that is
    genuinely waiting for something the hub is doing -- an answer being written -- and the
    page it reloads is itself, on this hub, so it costs the reader nothing and reaches nowhere.
    """
    head_title = title if title == hub["name"] else "{0} - {1}".format(title, hub["name"])
    described = (
        '\n  <meta name="description" content="{0}">'.format(_attr(description))
        if description
        else ""
    )
    refreshed = (
        '\n  <meta http-equiv="refresh" content="{0}">'.format(int(refresh)) if refresh else ""
    )
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>{described}{refreshed}
  <link rel="stylesheet" href="{stylesheet}">
  <link rel="icon" href="{icon}" type="image/svg+xml">
</head>
<body>
  <a class="skip" href="#main">Skip to the page</a>
{body}
  <footer>
    <div class="wrap">
      <p>{name} &middot; interface {version}</p>
      <p>Served entirely by this hub. No part of this page is fetched from the internet.</p>
    </div>
  </footer>
</body>
</html>
""".format(
        title=_text(head_title),
        described=described,
        refreshed=refreshed,
        stylesheet=STYLESHEET,
        icon=ICON,
        body=body,
        name=_text(hub["name"]),
        version=_text(hub["version"]),
    )


#: The shelves, in the order a reader meets them. `held` says whether this hub can actually
#: serve the thing: a nav that offers music the hub does not have is a nav that lies, and the
#: honest alternative to hiding the row is a page that says so plainly. See
#: docs/WEB_INTERFACE.md.
SHELVES = (
    {"path": "/", "label": "Ask", "kind": None},
    {"path": "/library", "label": "Books", "kind": "books"},
    {"path": "/catalogue", "label": "Catalogue", "kind": "catalogue"},
    {"path": "/music", "label": "Music", "kind": "music"},
    {"path": "/film", "label": "Film", "kind": "film"},
)

EMPTY_SHELVES = {
    "music": {
        "title": "Music",
        "what": "recordings",
        "note": (
            "Nothing on this hub is music yet. The library is text: books from Project "
            "Gutenberg, and the catalogue of everything Gutenberg has."
        ),
    },
    "film": {
        "title": "Film",
        "what": "films",
        "note": (
            "Nothing on this hub is film yet. The library is text: books from Project "
            "Gutenberg, and the catalogue of everything Gutenberg has."
        ),
    },
}


def _nav(hub, current):
    links = []
    for shelf in SHELVES:
        here = ' aria-current="page"' if shelf["path"] == current else ""
        links.append(
            '<a href="{path}"{here}>{label}</a>'.format(
                path=shelf["path"], here=here, label=_text(shelf["label"])
            )
        )
    return """    <nav class="shelves" aria-label="Sections">
      {links}
    </nav>
""".format(
        links="\n      ".join(links)
    )


def _sitehead(hub, current=None):
    return """  <div class="sitehead">
    <div class="wrap">
      <a class="site" href="/">{name}</a>
{nav}    </div>
  </div>
""".format(
        name=_text(hub["name"]), nav=_nav(hub, current)
    )


def ask_form(question="", autofocus=False, hero=False, label=None):
    """The box the whole interface is built around.

    A plain GET form. A question in the query string is one a reader can bookmark, re-send by
    reloading, and read back off the address bar to somebody else, and the page it lands on
    arrives complete rather than after something has run.

    `hero` is the front page's version. The label carries the page's call to action instead of
    naming the field, because a reader who has not used an interface like this before needs
    telling what to do more than they need telling what the box is called -- and making the
    instruction the label is what keeps the sentence read aloud to a screen reader the same as
    the one on the screen. The caption version stays on `/ask`, where the reader has already
    asked once and knows what the box is for.
    """
    if hero:
        # The label is the page's <h1> as well as the field's label. It is a question rather
        # than a slogan, and it is set in the reading face: on this interface sans is the hub
        # talking and serif is what people and books say, so a question in serif reads as
        # somebody asking the reader something instead of a product naming a feature.
        return """      <form class="ask hero" method="get" action="/ask">
        <h1><label for="q">What do you want to know?</label></h1>
        <p class="askhint" id="askhint">Type it the way you would say it out loud. The answer
        is written here, on the hub in this room, and nothing you type leaves it.</p>
        <input id="q" type="search" name="q" value="{question}" autocomplete="off"
               aria-describedby="askhint"
               placeholder="how do I make drinking water safe"{autofocus}>
        <button type="submit">Ask</button>
      </form>
""".format(
            question=_attr(question or ""),
            autofocus=" autofocus" if autofocus else "",
        )

    return """      <form class="ask" method="get" action="/ask">
        <label for="q">{label}</label>
        <input id="q" type="search" name="q" value="{question}" autocomplete="off"
               placeholder="how is soap made from ash and fat"{autofocus}>
        <button type="submit">Ask</button>
      </form>
""".format(
        label=_text(label or "Ask the library a question"),
        question=_attr(question or ""),
        autofocus=" autofocus" if autofocus else "",
    )


#: What each of the two answers is called where a reader has to choose between them. The page
#: never says "model" and "library" to a reader as bare words: one is a paragraph nothing on
#: this hub backs up, the other is one a book does, and that difference is the whole reason a
#: follow-up has to name which it continues.
FOLLOWING_LABELS = {
    "model": "the model's answer",
    "books": "the books' answer",
}


def followup_form(record, on):
    """The box under a finished answer, for the next question in the same conversation.

    A plain GET form with the turn it follows in two hidden fields, so a thread is an address
    and nothing else -- no session, no cookie, nothing kept on the reader's side. That is what
    makes it survive the reload path: with no JavaScript the answer page reloads itself every
    four seconds, and a thread that lived anywhere but the URL would not come back.

    These are rendered only under a **finished** answer, and that is a rule about typing rather
    than about taste. While anything is still being written, `ask.js` replaces this whole region
    once a second and the page's own `meta refresh` replaces it every four; a box a reader had
    started typing into would be wiped mid-word.
    """
    return """      <form class="ask followup" method="get" action="/ask">
        <label for="fq-{on}">Ask a follow-up about {what}</label>
        <input type="hidden" name="after" value="{key}">
        <input type="hidden" name="on" value="{on}">
        <input id="fq-{on}" type="search" name="q" autocomplete="off"
               placeholder="what about for a child?">
        <button type="submit">Ask</button>
      </form>
""".format(on=_attr(on), what=_text(FOLLOWING_LABELS[on]), key=_attr(record["key"]))


#: What the hub promises about a conversation, said where a reader is about to start one.
#:
#: The honest statement is a count and a power cycle rather than a duration. A conversation is
#: held in the hub's memory and written to no disk, so it does not survive a restart, and the
#: desk keeps the last `MAX_REMEMBERED` questions asked by anyone.
KEEPING_NOTE = "Kept in memory only: gone when the hub restarts, or after {0} more questions."


def _keeping_note():
    # Not escaped, and it is the hub's own sentence with an integer in it rather than anything
    # a reader or a model wrote. Escaping it would print `hub&#x27;s` into the markup for no
    # reader's benefit.
    return '      <p class="keepnote">{0}</p>\n'.format(KEEPING_NOTE.format(MAX_REMEMBERED))


def thread_block(record):
    """The conversation this question is part of, above the question itself.

    This shows exactly the turns the model was given -- the same trimmed list, not a fuller one
    kept for display -- because a reader who cannot see what the hub is working from cannot
    tell a follow-up that was understood from one that was not.

    The answer being continued is behind a `<details>`, which needs no script: the reader
    already read it on the page they came from, and on a phone re-printing it whole would push
    the new answer off the screen.
    """
    turns = record.get("thread") or []
    if not turns:
        return ""

    items = []
    for turn in turns:
        question = _text(turn["question"])
        asked = (
            '<a href="{0}">{1}</a>'.format(_attr(turn["url"]), question)
            if turn.get("url")
            else question
        )
        items.append(
            """        <li>
          <p class="asked">{asked}</p>
          <details class="followed">
            <summary>Following {what}</summary>
{paragraphs}
          </details>
        </li>""".format(
                asked=asked,
                what=_text(FOLLOWING_LABELS.get(turn.get("on"), "the answer")),
                paragraphs=_paragraphs(turn["answer"]),
            )
        )

    return """      <div class="thread">
        <h2>Earlier in this conversation</h2>
        <ol class="turns">
{items}
        </ol>
      </div>
""".format(
        items="\n".join(items)
    )


def forgotten_note(record):
    """What a reader is told when the turn they were following is no longer here.

    A hub keeps a conversation for as long as it keeps the questions in it, which is not
    forever. Answering the follow-up as though nothing were missing would produce a reply to
    "what about for a child?" with no idea what the child is for; saying so costs a sentence.
    """
    if not record.get("forgotten"):
        return ""
    return """      <div class="note forgotten">
        <p>This hub no longer has the answer you were following, so this was answered as a new
        question. Asking it again with the earlier question in it will work.</p>
      </div>
"""


#: Four questions offered on the front page, each prefilled into the box by a link.
#:
#: A blank box with a placeholder tells somebody who has used a search engine what to do, and
#: tells somebody who has not nothing at all. These are the answer to "what am I allowed to
#: ask": a reader taps one and sees the whole loop -- the question, an answer, and the passages
#: underneath it -- without opening a keyboard or spelling anything.
#:
#: They are questions a hub full of Project Gutenberg can be expected to have something to say
#: about, and they are deliberately practical rather than literary, because the first thing a
#: reader learns about this box should be that it is worth asking a real question.
EXAMPLE_QUESTIONS = (
    "How do I stop a deep cut from bleeding?",
    "How is soap made from ash and fat?",
    "What should be done for a snake bite?",
    "Why does bread rise?",
)


def _example_questions():
    items = "\n".join(
        '        <li><a href="/ask?q={0}">{1}</a></li>'.format(
            quote(question, safe=""), _text(question)
        )
        for question in EXAMPLE_QUESTIONS
    )
    return """      <h2 class="asknudge">Or tap one of these</h2>
      <ul class="examples">
{items}
      </ul>
""".format(
        items=items
    )


def _summary_sentence(summary):
    titles = summary["titles"]
    packs = summary["packs"]
    if not titles:
        return "Nothing has been copied onto this hub yet"
    # Grouped, because a real hub says 59,585 here and an ungrouped 59585 is a number a reader
    # has to count the digits of, next to a catalogue line that groups its own.
    title_part = "1 title" if titles == 1 else "{0:,} titles".format(titles)
    pack_part = "1 collection" if packs == 1 else "{0} collections".format(packs)
    languages = summary["languages"]
    if languages:
        return "{0} in {1} &middot; {2}".format(
            title_part, pack_part, _text(", ".join(languages))
        )
    return "{0} in {1}".format(title_part, pack_part)


def welcome_page(hub, summary, from_portal=False):
    """The first page a reader sees, and for most of them the only one they arrive at.

    They get here from a phone that has just told them this network has no internet, which
    everywhere else in their life means something is broken. The page says otherwise before it
    says anything about itself.

    Then it asks them something rather than describing itself. The page used to open with a
    sentence about what the hub is, with the box below it and the library offered as the one
    large action -- which reads as a website to be understood before it can be used. The
    audience this is for includes people who have never had one to understand. So the first
    screen is now the question box, the words telling them what to put in it, and four
    questions they can tap instead of typing; the library and the catalogue are still here,
    below, for the reader who would rather look than ask.
    """
    portal_note = ""
    if from_portal:
        # Android and iOS both open captive portals in a cut-down sign-in window that
        # disappears when it is dismissed. A reader who starts reading in it loses the page.
        portal_note = """      <div class="note">
        <p>This page opened in your phone's sign-in window, which closes as soon as you
        leave it. To keep the library open, type <span class="hostname">{hostname}</span>
        into your usual browser.</p>
      </div>
""".format(
            hostname=_text(hub["hostname"])
        )

    # The two other things this hub can do, in the same shape as the four questions above
    # them: a rule, a line, an arrow. One repeated gesture on the page instead of three
    # different ones, and the reader who has learnt to tap a question has learnt these.
    doors = """        <li><a href="/library"><span class="what">Read the books</span>
        <span class="count">{summary}</span></a></li>
""".format(
        summary=_summary_sentence(summary)
    )
    if summary.get("catalogue_works"):
        doors += """        <li><a href="/catalogue"><span class="what">Search the catalogue</span>
        <span class="count">{works:,} works listed &middot; {held:,} here to read</span></a></li>
""".format(works=summary["catalogue_works"], held=summary["titles"])

    body = """  <div class="sitehead">
    <div class="wrap">
      <a class="site" href="/">{name}</a>
{nav}    </div>
  </div>
  <main id="main">
    <div class="wrap">
{ask}{examples}{portal_note}
      <h2 class="asknudge">The rest of the hub</h2>
      <ul class="doors">
{doors}      </ul>
      <p class="comeback">While you are on this network, type
      <span class="hostname">{hostname}</span> into any browser to come back, or
      <span class="hostname">{address}</span> if that does not work. Nothing to install, no
      account to make.</p>
    </div>
  </main>
""".format(
        name=_text(hub["name"]),
        nav=_nav(hub, "/"),
        # No autofocus, deliberately. Focusing the box opens the phone's keyboard over the
        # bottom two-thirds of the screen, which is exactly where the tappable questions are.
        # A reader who already knows what to type loses one tap; a reader who does not would
        # lose the thing that tells them.
        ask=ask_form(hero=True),
        examples=_example_questions(),
        portal_note=portal_note,
        doors=doors,
        hostname=_text(hub["hostname"]),
        address=_text(hub["address"]),
    )
    return document(
        hub,
        hub["name"],
        body,
        description=(
            "Ask a question and get an answer from the books stored on this hub. "
            "No internet required."
        ),
    )


#: A Markdown heading at the start of a line, as it sits in a normalised pack file.
PASSAGE_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)


def passage_text(text):
    """A retrieved passage as a reader should see it.

    A passage is read back from the line span its citation names, which is what makes the
    citation and the text one fact rather than two that can disagree. The cost is that it
    arrives exactly as the file holds it: hard-wrapped at the source's own column width, and
    with the Markdown heading syntax still on the front of a section title. Quoted verbatim
    into a page, that reads as broken text -- `## 8. (a) CHOKING` above a paragraph whose every
    line ends early.

    So the syntax comes off and the lines are rejoined. The words, and the span they came from,
    are untouched: nothing here removes or reorders text, and a reader who follows the citation
    lands on the same lines.
    """
    without_syntax = PASSAGE_HEADING.sub("", text or "")
    # Blank lines separate paragraphs; single newlines are the source file's wrapping and are
    # not the author's. Collapsing them is what lets the quote wrap to the reader's screen.
    paragraphs = re.split(r"\n\s*\n", without_syntax)
    return "\n\n".join(" ".join(part.split()) for part in paragraphs if part.strip())


def _citation_list(hits):
    entries = []
    for hit in hits:
        citation = hit["citation"]
        # The line span is the whole point: a citation opens the book at the passage it was
        # taken from, not at the front cover. `?lines=` is what the reading view already reads.
        href = "/library/{pack}/{title}?lines=L{start}-L{end}#L{start}".format(
            pack=quote(str(hit["pack"]["id"]), safe=""),
            title=quote(str(citation["content_id"]), safe=""),
            start=citation["line_start"],
            end=citation["line_end"],
        )
        author = (
            '<span class="by">{0}</span>'.format(_text(citation["author"]))
            if citation.get("author")
            else ""
        )
        entries.append(
            """        <li id="{anchor}">
          <a class="source" href="{href}">
            <span class="mark">{id}</span>
            <span class="title">{title}</span>
            {author}
            <span class="where">{section} &middot; lines {start}&ndash;{end}</span>
          </a>
          <blockquote>{text}</blockquote>
        </li>""".format(
                href=href,
                anchor=_text(citation["id"]),
                id=_text(citation["id"]),
                title=_text(citation["title"]),
                author=author,
                section=_text(citation["section"]),
                start=citation["line_start"],
                end=citation["line_end"],
                text=_text(passage_text(hit["text"])),
            )
        )
    return """      <ol class="sources">
{entries}
      </ol>
""".format(
        entries="\n".join(entries)
    )


def ask_page(hub, record, question="", searchable=True):
    """A question, its sources, and the answer if it has arrived.

    The order on the page is the order the hub can actually produce them, and it is also the
    order of trust: the passages are what the library holds, and the paragraph is written from
    them. A reader who reads only the top of this page has read the sourced part.
    """
    if not searchable:
        body = _sitehead(hub, "/") + """  <main id="main">
    <div class="wrap">
      <h1>Ask</h1>
      <p class="lede">Nothing on this hub is searchable yet. A collection has to be indexed
      before it can be asked about; the library itself is still readable.</p>
      <a class="action" href="/library">
        <span class="label">Browse the library</span>
      </a>
    </div>
  </main>
"""
        return document(hub, "Ask", body)

    if record is None:
        body = _sitehead(hub, "/") + """  <main id="main">
    <div class="wrap">
      <h1>Ask</h1>
{form}      <p class="lede">Questions are answered from the books on this hub, and every
      answer shows the passages it came from so you can read them yourself.</p>
    </div>
  </main>
""".format(form=ask_form(question, autofocus=True))
        return document(hub, "Ask", body)

    body = _sitehead(hub, "/") + """  <main id="main">
    <div class="wrap">
{thread}      <h1 class="question">{question}</h1>
{forgotten}{form}      <div id="answer">
{region}      </div>
    </div>
  </main>
  <script src="{script}" defer></script>
""".format(
        # Above the question, not below it: a reader arriving on this page -- from a bookmark,
        # from the back button, from a reload -- has to be able to see what "what about for a
        # child?" is a follow-up to before they read the answer to it.
        thread=thread_block(record),
        question=_text(record["question"]),
        forgotten=forgotten_note(record),
        # On a page that is already in a conversation this box starts a new one, so it is empty
        # and says so. Two boxes holding the same words, one continuing a thread and one not,
        # is the ambiguity a reader would resolve by picking either.
        form=(
            ask_form("", label="Start a new question")
            if record.get("thread")
            else ask_form(record["question"])
        ),
        region=answer_region(record),
        script=SCRIPT,
    )

    # Without JavaScript the page asks for itself again; with it, `ask.js` replaces the region
    # above and removes this tag before it ever fires. Both paths end at the same page.
    refresh = 4 if unfinished(record) else None
    return document(hub, record["question"][:60] or "Ask", body, refresh=refresh)


def unfinished(record):
    """Whether anything on this page is still being written."""
    return record["status"] == "working" or record.get("library_status") == "working"


def answer_region(record):
    """Everything below the question box: the answer, the library's answer, the passages.

    Rendered as one fragment because it is also what `/ask.json` hands to `ask.js`. Two ways of
    building the same block is how they end up disagreeing.
    """
    status = record["status"]
    sources = _citation_list(record["hits"]) if record["hits"] else ""
    # The ids this page can actually take a reader to. Anything else the model writes in
    # square brackets stays plain text.
    cited = {hit["citation"]["id"] for hit in record["hits"]}

    if status == "no_source":
        answer = """      <div class="answer refusal">
        <p>{message}</p>
        <p class="why">No model is attached to this hub, and nothing in the books it holds
        covers that closely enough to quote.</p>
      </div>
""".format(message=_text(record["answer"]))
    elif status == "no_model":
        answer = """      <div class="answer nomodel">
        <p><strong>No model is attached to this hub, so there is no written answer.</strong>
        These are the passages your question found, which is the part the library is
        certain of.</p>
      </div>
"""
    elif status == "failed":
        answer = """      <div class="answer failed">
        <p><strong>The answer could not be written.</strong> Anything the library found is
        below and is unaffected. Asking again will try the model again.</p>
      </div>
"""
    elif status == "working" and not record.get("partial"):
        # About a second, now that the passages are not read in first. The page still says
        # something rather than nothing, because a blank panel is indistinguishable from a
        # hub that has broken.
        answer = """      <div class="answer working">
        <p>Writing&hellip;</p>
      </div>
"""
    else:
        text = record["partial"] if status == "working" else record["answer"]
        if status == "working":
            tail = '<p class="took">Still writing&hellip;</p>'
        elif status == "interrupted":
            # Half an answer beside the note that it is half an answer is something a reader
            # can judge. Silently keeping it as if whole is not.
            tail = (
                '<p class="took">The model stopped before finishing this. Asking again will'
                " try once more.</p>"
            )
        elif record.get("wall_seconds"):
            tail = '<p class="took">Written on this hub in {0:.0f} seconds.</p>'.format(
                record["wall_seconds"]
            )
        else:
            tail = ""
        answer = """      <div class="answer {kind}">
        <p class="from">{notice}</p>
{paragraphs}
        {tail}
      </div>
""".format(
            notice=_text(UNSOURCED_NOTICE),
            kind=("working" if status == "working" else
                  "interrupted" if status == "interrupted" else "direct"),
            paragraphs=_paragraphs(text, cited),
            tail=tail,
        )

    # Nothing on this page is still moving, so a box is safe to type into. Both boxes appear
    # together or not at all: they are governed by the same `done` the poller stops on, and a
    # form that appeared while the second answer was still landing would be wiped by the swap.
    settled = not unfinished(record)
    follow_model = (
        followup_form(record, "model") if settled and status == "ready" else ""
    )
    follow_books = (
        followup_form(record, "books")
        if settled and record.get("library_status") == "ready"
        else ""
    )
    # What the hub keeps is said once, under the last box before the citations. Under the
    # first box it split the two answers apart; under the citations nobody would reach it.
    if follow_books:
        follow_books += _keeping_note()
    elif follow_model:
        follow_model += _keeping_note()
    return answer + follow_model + _library_block(record, cited, sources, follow_books)


def _library_block(record, cited, sources, followup=""):
    """The second answer: the one written from books, when there is one.

    This is appended under the model's answer rather than replacing it. A reader part-way
    through reading a paragraph should not have it swapped out from under them, and the two
    answers are different kinds of thing -- one is what the model knows, one is what this hub
    can show you in a book.
    """
    state = record.get("library_status")

    if state == "working":
        return """      <div class="library waiting">
        <p>Checking this against the books on this hub&hellip;</p>
      </div>
"""

    if state == "uncovered":
        return """      <div class="library uncovered">
        <p><strong>Nothing on this hub covers this closely enough to quote.</strong> The
        answer above is the model's own, and no book here backs it up.</p>
      </div>
{closest_heading}{sources}""".format(
            closest_heading=(
                '      <h2>Closest passages in the library</h2>\n' if sources else ""
            ),
            sources=sources,
        )

    if state == "ready":
        # The follow-up box goes between the answer and its citations rather than after them:
        # a reader who wants to narrow this answer should not have to scroll past three books
        # to find where to say so.
        return """      <div class="library">
        <p class="from">From the books on this hub</p>
{paragraphs}
      </div>
{followup}      <h2>Where this came from</h2>
{sources}""".format(
            paragraphs=_paragraphs(record.get("library_answer"), cited),
            followup=followup,
            sources=sources,
        )

    # "failed" or "skipped": say nothing about a second answer, but never hide the passages.
    if sources:
        return '      <h2>Passages your question found</h2>\n{0}'.format(sources)
    return ""


def empty_shelf_page(hub, kind):
    """A section the hub has nothing for, saying so.

    The alternative was to leave these out of the navigation until something fills them. They
    are in it because a reader looking for music should find out in one tap that this hub has
    none, rather than concluding the hub is broken or that they looked in the wrong place.
    """
    shelf = EMPTY_SHELVES[kind]
    body = _sitehead(hub, "/{0}".format(kind)) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <p class="lede">{note}</p>
      <a class="action" href="/library">
        <span class="label">Browse what is here</span>
        <span class="detail">Books, and the passages an answer can cite</span>
      </a>
    </div>
  </main>
""".format(title=_text(shelf["title"]), note=_text(shelf["note"]))
    return document(
        hub,
        shelf["title"],
        body,
        description="This hub holds no {0}.".format(shelf["what"]),
    )


def catalogue_page(hub, catalogue, query, page, page_size, total, rows, held):
    """Every work Gutenberg has, searchable, with the ones this hub holds marked.

    The hub carries the directory in full and the texts in part, and the page says which is
    which. A reader who cannot find a book here still leaves knowing its title and its author,
    which is what somebody needs in order to bring it on the next stick.
    """
    form = """      <form class="find" method="get" action="/catalogue">
        <label for="q">Search by title, author or subject</label>
        <input id="q" type="search" name="q" value="{query}" autocomplete="off">
        <button type="submit">Search</button>
      </form>
""".format(query=_attr(query or ""))

    if not (query or "").strip():
        results = """      <p class="lede">{works} works are listed here. The hub holds the full text of
      {held}; for the rest it knows the title, the author and where to find them.</p>""".format(
            works="{0:,}".format(catalogue.works), held="{0:,}".format(len(held))
        )
    elif not total:
        results = """      <p class="lede">Nothing in the catalogue matches that. Try an author's
      surname, or a single distinctive word from the title.</p>"""
    else:
        entries = []
        for row in rows:
            location = held.get(row["id"])
            if location:
                mark = '<a class="held" href="/library/{0}/{1}">On this hub &mdash; read it</a>'.format(
                    quote(str(location[0]), safe=""), quote(str(location[1]), safe="")
                )
            else:
                mark = '<span class="absent">Not on this hub</span>'
            meta = " &middot; ".join(
                _text(part) for part in (row["author"], row["language"], row["issued"][:4]) if part
            )
            entries.append(
                """        <li>
          <span class="title">{title}</span>
          <span class="meta">{meta}</span>
          {mark}
        </li>""".format(title=_text(row["title"]), meta=meta, mark=mark)
            )

        first = (page - 1) * page_size + 1
        last = min(page * page_size, total)
        pager = []
        if page > 1:
            pager.append(
                '<a href="/catalogue?q={0}&amp;page={1}">Previous</a>'.format(
                    quote(query or "", safe=""), page - 1
                )
            )
        if last < total:
            pager.append(
                '<a href="/catalogue?q={0}&amp;page={1}">Next</a>'.format(
                    quote(query or "", safe=""), page + 1
                )
            )

        results = """      <p class="packmeta">{first}&ndash;{last} of {total:,}</p>
      <ul class="packs catalogue">
{entries}
      </ul>
      <p class="pager">{pager}</p>""".format(
            first=first,
            last=last,
            total=total,
            entries="\n".join(entries),
            pager=" &middot; ".join(pager),
        )

    body = _sitehead(hub, "/catalogue") + """  <main id="main">
    <div class="wrap">
      <h1>Every book Gutenberg has</h1>
{form}
{results}
    </div>
    <div class="wrap">
      <div class="note">
        <p>This is a directory, not the books. It was copied from Project Gutenberg's
        published catalogue on {retrieved}, and lists {works:,} works in {languages} languages.
        A hub holds the full text of whichever ones its deployment chose.</p>
      </div>
    </div>
  </main>
""".format(
        form=form,
        results=results,
        retrieved=_text(catalogue.retrieved_at),
        works=catalogue.works,
        languages=len(catalogue.languages(minimum=1)),
    )
    return document(hub, "Every book Gutenberg has", body)


def library_page(hub, packs):
    sections = []
    for pack in packs:
        titles = []
        for title in pack.get("titles") or []:
            licence = title.get("licence") or {}
            meta = " &middot; ".join(
                _text(part)
                for part in (
                    title.get("author"),
                    title.get("kind"),
                    licence.get("name") or licence.get("expression"),
                )
                if part
            )
            titles.append(
                """        <li><a href="/library/{pack}/{title}">
          <span class="title">{label}</span>
          <span class="meta">{meta}</span>
        </a></li>""".format(
                    pack=quote(str(pack.get("id") or ""), safe=""),
                    title=quote(str(title.get("id") or ""), safe=""),
                    label=_text(title.get("title") or title.get("id")),
                    meta=meta,
                )
            )

        notes = (
            "<p class=\"packmeta\">{0}</p>".format(_text(pack.get("notes")))
            if pack.get("notes")
            else ""
        )
        sections.append(
            """      <h2>{name}</h2>
      <p class="packmeta">{description}</p>
      {notes}
      <ul class="packs">
{titles}
      </ul>""".format(
                name=_text(pack.get("name") or pack.get("id")),
                description=_text(pack.get("description")),
                notes=notes,
                titles="\n".join(titles) or "        <li><a>Nothing in this collection</a></li>",
            )
        )

    if not sections:
        sections = [
            """      <p class="lede">No content has been copied onto this hub yet. A hub is
      shipped empty and filled from removable media, so this is what a new one looks like
      rather than a fault.</p>"""
        ]

    body = _sitehead(hub, "/library") + """  <main id="main">
    <div class="wrap">
      <h1>Library</h1>
{sections}
    </div>
  </main>
""".format(
        sections="\n".join(sections)
    )
    return document(hub, "Library", body)


def _record(heading, rows):
    fields = []
    for label, value in rows:
        if not value:
            continue
        fields.append("        <dt>{0}</dt>".format(_text(label)))
        fields.append("        <dd>{0}</dd>".format(value))
    if not fields:
        return ""
    return """      <section class="record">
        <h2>{heading}</h2>
        <dl>
{fields}
        </dl>
      </section>""".format(
        heading=_text(heading), fields="\n".join(fields)
    )


def _url_text(value):
    # An address is shown as text and never as a link. On a hub with no internet a link to
    # the web is a dead end dressed up as a way out; the address is still worth recording,
    # so a reader can check the source later from somewhere that does have a connection.
    return '<span class="url">{0}</span>'.format(_text(value))


def _blocks_html(blocks, cited):
    rendered = []
    anchored = False
    for block in blocks:
        is_cited = bool(
            cited and block["line_start"] <= cited[1] and block["line_end"] >= cited[0]
        )
        classes = "block cited" if is_cited else "block"
        anchor = ""
        if is_cited and not anchored:
            anchor = ' id="cited"'
            anchored = True

        span = (
            "L{0}".format(block["line_start"])
            if block["line_start"] == block["line_end"]
            else "L{0}-L{1}".format(block["line_start"], block["line_end"])
        )
        lines = '<span class="lines">{0}</span>'.format(span)

        if block["kind"] == "heading":
            level = block["level"] + 1
            rendered.append(
                '      <h{level} class="{classes}" id="L{line}"{anchor}>{lines}{text}</h{level}>'.format(
                    level=level,
                    classes=classes,
                    line=block["line_start"],
                    anchor=anchor,
                    lines=lines,
                    text=_text(block["text"]),
                )
            )
        elif block["kind"] == "list":
            items = "\n".join(
                "        <li>{0}</li>".format(_text(item)) for item in block["items"]
            )
            rendered.append(
                '      <ul class="{classes}" id="L{line}"{anchor}>{lines}\n{items}\n      </ul>'.format(
                    classes=classes,
                    line=block["line_start"],
                    anchor=anchor,
                    lines=lines,
                    items=items,
                )
            )
        else:
            rendered.append(
                '      <p class="{classes}" id="L{line}"{anchor}>{lines}{text}</p>'.format(
                    classes=classes,
                    line=block["line_start"],
                    anchor=anchor,
                    lines=lines,
                    text=_text(block["text"]),
                )
            )
    return "\n".join(rendered)


def title_page(hub, pack, title, blocks, cited=None):
    licence = title.get("licence") or {}
    upstream = title.get("upstream") or {}

    label = title.get("title") or title.get("id")
    licence_label = licence.get("name") or licence.get("expression") or "Licence not recorded"
    origin = " &middot; ".join(
        _text(part)
        for part in (
            ", ".join(language_names(title.get("languages"))),
            licence_label,
            upstream.get("name"),
        )
        if part
    )

    # The page already carries the title as its heading. A document whose own first line
    # repeats it would say it twice, which on a phone costs most of the first screen.
    if blocks and blocks[0]["kind"] == "heading":
        if blocks[0]["text"].strip().lower() == str(label).strip().lower():
            blocks = blocks[1:]

    if blocks:
        document_html = '    <div class="doc">\n{0}\n    </div>'.format(
            _blocks_html(blocks, cited)
        )
    else:
        artifact = readable_artifact(title)
        reason = (
            "This title is in the manifest, but its file is not on the hub."
            if artifact is None
            else "This title is stored in a format this interface cannot open yet."
        )
        document_html = '      <div class="note"><p>{0}</p></div>'.format(_text(reason))

    restrictions = []
    if licence.get("field_of_use_restriction"):
        restrictions.append("Restricted by field of use")
    if licence.get("requires_account_or_clickthrough"):
        restrictions.append("Required an account or agreement to obtain")
    if licence.get("redistributable"):
        restrictions.append("May be copied to another hub")

    provenance = _record(
        "Where this came from",
        [
            ("Source", _text(upstream.get("name"))),
            ("Address", _url_text(upstream.get("source_url")) if upstream.get("source_url") else ""),
            ("Edition", _text(upstream.get("version"))),
            ("Copied onto a hub", _text(upstream.get("retrieved_at"))),
            ("Collection", _text(pack.get("name") or pack.get("id"))),
        ],
    )
    licence_record = _record(
        "Licence",
        [
            ("Terms", _text(licence_label)),
            ("Recorded as", _text(licence.get("expression"))),
            ("Licence text", _url_text(licence.get("url")) if licence.get("url") else ""),
            ("Last checked", _text(licence.get("checked_at"))),
            ("Terms in short", _text("; ".join(restrictions)) if restrictions else ""),
            ("Notes", _text(licence.get("notes"))),
        ],
    )

    byline = (
        '<p class="byline">{0}</p>'.format(_text(title.get("author")))
        if title.get("author")
        else ""
    )

    body = _sitehead(hub, "/library") + """  <main id="main">
    <div class="wrap">
      <h1>{label}</h1>
      {byline}
      <p class="packmeta">{origin}</p>
    </div>
    <div class="wrap">
{document_html}
    </div>
    <div class="wrap">
{provenance}
{licence_record}
      <p class="packmeta"><a href="/library">Back to the library</a></p>
    </div>
  </main>
""".format(
        label=_text(label),
        byline=byline,
        origin=origin,
        document_html=document_html,
        provenance=provenance,
        licence_record=licence_record,
    )
    return document(hub, label or "Title", body)


def not_found_page(hub):
    body = _sitehead(hub) + """  <main id="main">
    <div class="wrap">
      <h1>Nothing at that address</h1>
      <p class="lede">This hub does not have a page there. Everything it does have starts
      from the front page.</p>
      <a class="action" href="/">
        <span class="label">Go to {name}</span>
        <span class="detail">The library and how to reach it</span>
      </a>
    </div>
  </main>
""".format(
        name=_text(hub["name"])
    )
    return document(hub, "Nothing at that address", body)
