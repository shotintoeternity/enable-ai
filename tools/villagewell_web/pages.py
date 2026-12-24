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

from .messages import MAX_NAME, MAX_TEXT
from .uploads import ACCEPT as UPLOAD_ACCEPT
from .words import ANSWERS_WELL, DEFAULT_LANGUAGE, LANGUAGES, WORDS, Words, language

from .ask import MAX_REMEMBERED
from .library import (
    language_names,
    playable_artifact,
    readable_artifact,
    shelf_of,
    shelf_titles,
)

STYLESHEET = "/style.css"
ICON = "/icon.svg"

#: The one script the hub serves. It replaces the answer region as the model writes, and the
#: page works without it -- see `document`'s `refresh` and docs/WEB_INTERFACE.md.
SCRIPT = "/ask.js"

#: The script that makes the language picker apply itself. Front page only, because that is
#: the only page the picker is on.
LANGUAGE_SCRIPT = "/lang.js"


def _attr(value):
    return escape(str(value), quote=True)


def _text(value):
    return escape(str(value or ""))


def _format(template, *parts):
    """A translated sentence with already-safe markup dropped into its `{0}` slots.

    The sentence is the hub's own and is escaped; the parts are markup this module built
    itself, such as the `<span class="term">` list of search terms. Escaping the whole thing
    after substitution would print the tags at the reader; escaping neither would let a
    translation with a `<` in it write markup. So: escape the template, substitute the parts.
    """
    return escape(str(template)).format(*parts)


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


def document(hub, title, body, description=None, refresh=None, words=None):
    """Wrap page content in the document every hub page shares.

    Every reference in this head points at this hub. That is the promise
    `scripts/validate_no_external_origins.py` enforces.

    `words` carries the reader's language onto the root element. `lang` is what tells a
    browser which dictionary to hyphenate with and a screen reader which voice to read in, and
    `dir` is what lays an Arabic or Urdu page out right to left. Both are attributes on
    `<html>` rather than a stylesheet, because they are facts about the document rather than
    decoration, and a page that lost its stylesheet would still need them.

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
    # **Inside `<noscript>`, and that is the whole fix.**
    #
    # A meta refresh is acted on when it is parsed. Removing the element afterwards does not
    # cancel the navigation it already scheduled -- `ask.js` had been removing it and saying in
    # a comment that this cancelled the reload, which is simply not true. The result was that
    # every answer page hard-reloaded every four seconds for as long as the grounded pass ran,
    # with or without script. Over the whole archive that pass takes minutes, so a reader got
    # dozens of reloads, each one throwing away whatever they had typed and where they had
    # scrolled. Reported on 19 August 2026, in capitals, deservedly.
    #
    # `<noscript>` is the standard way to say "only when scripting is off", and it is honoured
    # at parse time by the browser rather than undone afterwards by us. With script the tag is
    # never parsed and `ask.js` polls instead; without it the fallback is exactly what it was.
    refreshed = (
        '\n  <noscript><meta http-equiv="refresh" content="{0}"></noscript>'.format(int(refresh))
        if refresh
        else ""
    )
    words = words or Words(DEFAULT_LANGUAGE)
    return """<!DOCTYPE html>
<html lang="{language}" dir="{direction}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>{described}{refreshed}
  <link rel="stylesheet" href="{stylesheet}">
  <link rel="icon" href="{icon}" type="image/svg+xml">
</head>
<body>
  <a class="skip" href="#main">{skip}</a>
{body}  <script src="{language_script}" defer></script>
</body>
</html>
""".format(
        language=_attr(words.code),
        direction=_attr(words.dir),
        skip=_text(words["skip"]),
        title=_text(head_title),
        described=described,
        refreshed=refreshed,
        language_script=LANGUAGE_SCRIPT,
        stylesheet=STYLESHEET,
        icon=ICON,
        body=body,
    )


#: The shelves, in the order a reader meets them. `held` says whether this hub can actually
#: serve the thing: a nav that offers music the hub does not have is a nav that lies, and the
#: honest alternative to hiding the row is a page that says so plainly. See
#: docs/WEB_INTERFACE.md.
SHELVES = (
    {"path": "/", "word": "nav_ask", "kind": None},
    {"path": "/library", "word": "nav_books", "kind": "books"},
    {"path": "/music", "word": "nav_music", "kind": "music"},
    {"path": "/film", "word": "nav_film", "kind": "film"},
)

#: The two shelves that are not books, and the words each one asks for. Both used to be a
#: hard-coded English page saying the hub had none -- which was honest about the content and
#: dishonest about the interface, on a hub that had just finished counting its untranslated
#: words down to zero. The heading is the same word as the nav, so a reader who tapped `Music`
#: lands on a page headed `Music` in the language they picked.
MEDIA_SHELVES = {
    "music": {"nav": "nav_music", "none": "music_none", "element": "audio"},
    "film": {"nav": "nav_film", "none": "film_none", "element": "video"},
}

#: Kept as an alias because the server routed on it and the tests name it. A shelf is a shelf
#: whether or not anything is on it; what changed is that the page can now be either.
EMPTY_SHELVES = MEDIA_SHELVES


#: The Village Well's mark, the same one as on villagewellproject.org.
MARK = (
    '<svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="6.5" cy="6.5" r="4.5"/>'
    '<circle cx="17.5" cy="6.5" r="4.5"/><circle cx="6.5" cy="17.5" r="4.5"/>'
    '<rect x="13" y="13" width="9" height="9" rx="1.5"/></svg>'
)


def _sitehead(hub, current=None, words=None, picker=True, here=None):
    """The hub's name, its shelves and the language picker, on every page.

    **The picker used to be on the front page only.** The reason given was that a `<select>` is
    a form, and a GET form on a page whose address already carries a question would throw that
    question away when it submitted -- unless it carried a copy of every parameter the page
    arrived with. That last clause is the answer rather than the objection: the parameters are
    right there in `here`, and copying them into hidden fields is four lines.

    What it cost while nobody wrote those four lines: a reader who landed on an answer, a book
    or a search in a language they could not read had no way to change it without going back to
    the front page and starting over. With twelve languages that was a nuisance. With
    fifty-eight it is the difference between the interface being translated and the translation
    being reachable.

    `here` is `(path, query)` -- where the reader is, so the form can submit back to it.
    Without it the picker still works and submits to the front page, which is what every page
    did before this.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    # One way back -- a home button -- and the language pill. The text nav went on 7 December
    # 2026: the shelves are the picture tiles on the front page, and four small words at the
    # top of every page were four things to read before the page itself.
    return """  <div class="sitehead">
    <div class="wrap">
      <a class="site" href="{home}" aria-label="{name}">
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z"/></svg>
      </a>
{picker}    </div>
  </div>
""".format(
        home=words.link("/"),
        name=_attr(hub["name"]),
        picker=language_form(words, here) if picker else "",
    )


def language_form(words, here=None):
    """The dropdown that puts the interface into the reader's language.

    A plain GET form to the front page, with a button. No script: a `<select>` that only works
    if JavaScript submits it on change would be the one control on this hub that a reader
    without it could not use, and the rule here is that script may improve a page that already
    works and may never be what makes it work.

    Each language is named in its own script. A reader who cannot read the interface cannot
    read `Arabic` written in English either, and can read `العربية`.
    """
    options = "\n".join(
        '          <option value="{code}"{selected}>{endonym}</option>'.format(
            code=_attr(language["code"]),
            selected=" selected" if language["code"] == words.code else "",
            endonym=_text(language["endonym"]),
        )
        for language in LANGUAGES
    )
    # Everything that got the reader to this page, copied into hidden fields so that changing
    # the language keeps them on it. A GET form replaces the whole query string, so without
    # these a reader on an answer would submit their way back to an empty page and lose the
    # question. `lang` itself is excluded -- the select is the field that carries it.
    path, query = here or ("/", {})
    carried = "".join(
        '\n        <input type="hidden" name="{0}" value="{1}">'.format(_attr(key), _attr(value))
        for key, values in sorted((query or {}).items())
        if key != "lang"
        for value in values
    )
    return """      <form class="pick" method="get" action="{action}">
        <label for="lang">{label}</label>
        <select id="lang" name="lang">
{options}
        </select>{carried}
        <button type="submit">{change}</button>
      </form>
""".format(
        action=_attr(path or "/"),
        label=_text(words["language"]),
        options=options,
        carried=carried,
        change=_text(words["change"]),
    )


def _carried(words):
    """The chosen language as a hidden field, for a form that would otherwise drop it.

    A GET form replaces the whole query string with its own fields, so every form on a
    translated page needs this or the reader is back in English the moment they submit
    anything. Links carry the choice through `Words.link`; forms carry it through here.
    """
    if words is None or not words.carried:
        return ""
    return '\n        <input type="hidden" name="lang" value="{0}">'.format(_attr(words.code))


def ask_form(question="", autofocus=False, hero=False, label=None, words=None):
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
    words = words or Words(DEFAULT_LANGUAGE)
    carried = _carried(words)
    if hero:
        # The label is the page's <h1> as well as the field's label. It is a question rather
        # than a slogan, and it is set in the reading face: on this interface sans is the hub
        # talking and serif is what people and books say, so a question in serif reads as
        # somebody asking the reader something instead of a product naming a feature.
        return """      <form class="ask hero" method="get" action="/ask">
        <h1><label for="q">{heading}</label></h1>
        <p class="askhint" id="askhint">{hint}</p>
        <input id="q" type="search" name="q" value="{question}" autocomplete="off"
               aria-describedby="askhint"
               placeholder="{placeholder}"{autofocus}>{carried}
        <button type="submit">{ask}</button>
      </form>
""".format(
            heading=_text(words["heading"]),
            hint=_text(words["hint"]),
            placeholder=_attr(words["placeholder"]),
            ask=_text(words["ask"]),
            question=_attr(question or ""),
            autofocus=" autofocus" if autofocus else "",
            carried=carried,
        )

    return """      <form class="ask" method="get" action="/ask">
        <label for="q">{label}</label>
        <input id="q" type="search" name="q" value="{question}" autocomplete="off"
               placeholder="{placeholder}"{autofocus}>{carried}
        <button type="submit">{ask}</button>
      </form>
""".format(
        label=_text(label or words["ask_label"]),
        placeholder=_attr(words["placeholder"]),
        ask=_text(words["ask"]),
        question=_attr(question or ""),
        autofocus=" autofocus" if autofocus else "",
        carried=carried,
    )


#: Which of the two answers a thread turn followed.
#:
#: There were two boxes here until 19 August 2026, one under each answer, and the argument for
#: two was that a single box would be ambiguous about which answer it continued. The argument
#: was answered by removing the fork rather than by labelling it: there is one box and one
#: conversation now, and `follow_answer` is the only label a page renders.
#:
#: This survives because a turn may still *have* followed either -- an address bookmarked
#: before the change carries `on=books` -- and the `<summary>` over that turn has to say which.
FOLLOWED_KEYS = {"model": "followed_answer", "books": "followed_books"}


def followup_form(record, on, words=None):
    """The box under a finished answer, for the next question in the same conversation.

    A plain GET form with the turn it follows in two hidden fields, so a thread is an address
    and nothing else -- no session, no cookie, nothing kept on the reader's side. That is what
    makes it survive the reload path: with no JavaScript the answer page reloads itself while
    it waits, and a thread that lived anywhere but the URL would not come back.

    This is rendered only under a **finished** answer, and that is a rule about typing rather
    than about taste. While anything is still being written, `ask.js` replaces this whole region
    once a second and the scriptless page reloads over it; a box a reader had started typing
    into would be wiped mid-word.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    return """      <form class="ask followup" method="get" action="/ask">
        <label for="fq-{on}">{what}</label>
        <input type="hidden" name="after" value="{key}">
        <input type="hidden" name="on" value="{on}">{carried}
        <input id="fq-{on}" type="search" name="q" autocomplete="off"
               placeholder="{placeholder}">
        <button type="submit">{ask}</button>
      </form>
""".format(
        on=_attr(on),
        what=_text(words["follow_up"]),
        placeholder=_attr(words["follow_placeholder"]),
        ask=_text(words["ask"]),
        key=_attr(record["key"]),
        carried=_carried(words),
    )


def _keeping_note(words):
    """What the hub promises about a conversation, said where a reader is about to start one.

    **Both halves stay.** A conversation is held in the hub's memory and written to no disk, so
    it does not survive a restart -- and the desk keeps only the last `MAX_REMEMBERED`
    questions asked by *anyone*, so a busy hub forgets a reader's thread while it is still
    switched on. That second half is why `forgotten_note` exists at all, and a shorter sentence
    saying only *gone when the hub is switched off* would be a comfort that is not true.

    What changed on 19 August 2026 is the register, not the content: *kept in memory only* is a
    sentence about where bytes live, written for somebody who knows a hub has memory.

    Not escaped, and it is the hub's own sentence with an integer in it rather than anything a
    reader or a model wrote. Escaping it would print `hub&#x27;s` into the markup for no
    reader's benefit.
    """
    return '      <p class="keepnote">{0}</p>\n'.format(
        words["keeping"].format(MAX_REMEMBERED)
    )


def thread_block(record, words=None):
    """The conversation this question is part of, above the question itself.

    This shows exactly the turns the model was given -- the same trimmed list, not a fuller one
    kept for display -- because a reader who cannot see what the hub is working from cannot
    tell a follow-up that was understood from one that was not.

    The answer being continued is behind a `<details>`, which needs no script: the reader
    already read it on the page they came from, and on a phone re-printing it whole would push
    the new answer off the screen.
    """
    words = words or Words(DEFAULT_LANGUAGE)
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
            <summary>{what}</summary>
{paragraphs}
          </details>
        </li>""".format(
                asked=asked,
                what=_text(words[FOLLOWED_KEYS.get(turn.get("on"), "followed_answer")]),
                paragraphs=_paragraphs(turn["answer"]),
            )
        )

    return """      <div class="thread">
        <h2>{heading}</h2>
        <ol class="turns">
{items}
        </ol>
      </div>
""".format(
        heading=_text(words["earlier"]), items="\n".join(items)
    )


def forgotten_note(record, words=None):
    """What a reader is told when the turn they were following is no longer here.

    A hub keeps a conversation for as long as it keeps the questions in it, which is not
    forever. Answering the follow-up as though nothing were missing would produce a reply to
    "what about for a child?" with no idea what the child is for; saying so costs a sentence.
    """
    if not record.get("forgotten"):
        return ""
    words = words or Words(DEFAULT_LANGUAGE)
    return """      <div class="note forgotten">
        <p>{0}</p>
      </div>
""".format(_text(words["forgotten"]))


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
#: They are translated with the rest of the page, in `words.py`. Four English sentences under
#: a heading in another language is a page that looks half-broken, and these are the one place
#: a reader finds out what the box is for -- so they are the last thing that should still be in
#: a language the reader did not choose.
EXAMPLE_QUESTIONS = WORDS[DEFAULT_LANGUAGE]["questions"]


def _example_questions(words=None):
    words = words or Words(DEFAULT_LANGUAGE)
    items = "\n".join(
        '        <li><a href="{0}">{1}</a></li>'.format(
            words.link("/ask?q={0}".format(quote(question, safe=""))), _text(question)
        )
        for question in words["questions"]
    )
    return """      <h2 class="asknudge">{heading}</h2>
      <ul class="examples">
{items}
      </ul>
""".format(
        heading=_text(words["examples"]), items=items
    )


#: The shelves as pictures. Stroke icons drawn here so the hub serves every byte of them.
TILES = (
    ("/library", "nav_books", '<path d="M12 6c-2-1.5-5-2-8-1.5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5v-13'
     'c-3-.5-6 0-8 1.5zM12 6v13"/>'),
    ("/film", "nav_film", '<rect x="3" y="5" width="18" height="14" rx="3"/>'
     '<path d="M10 9.5v5l4.5-2.5z"/>'),
    ("/music", "nav_music", '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/>'
     '<circle cx="16.5" cy="16" r="2.5"/>'),
)

FILES_TILE = ("/files", "files", '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5'
              'a2 2 0 0 1-2-2z"/><path d="M12 11v5M9.5 13.5h5"/>')

MESSAGES_TILE = ("/messages", "messages", '<path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-5 4v-4H5'
                 'a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/><path d="M8 9.5h8M8 13h5"/>')

MICROPHONE = (
    '<svg aria-hidden="true" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/>'
    '<path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>'
)


def _talk_form(words, unheard=False, secure=None):
    """The microphone. It opens the phone's own recorder and sends what comes back.

    A file field rather than a live microphone, because a browser only allows a live one on
    an HTTPS page and a hub on its own Wi-Fi is not one. The whole round button is the field's
    label; `talk.js` sends the recording the moment there is one, and without script the
    button underneath does.

    `secure` is the hub's own HTTPS address, when it is serving a certificate. It rides on
    the form as `data-secure`, and `talk.js` uses it to offer the live microphone from the
    plain page: it checks the HTTPS page answers, and only then sends the tap there.
    """
    return """      <form class="talk" method="post" action="{action}"{secure} enctype="multipart/form-data">
        <label>
          {microphone}
          <span>{talk}</span>
          <input type="file" name="audio" accept="audio/*" capture required>
        </label>
{unheard}        <button type="submit">{ask}</button>
      </form>
""".format(
        action=words.link("/listen"),
        microphone=MICROPHONE,
        secure=_secure_attributes(words, secure, "/"),
        talk=_text(words["talk"]),
        ask=_text(words["ask"]),
        unheard=(
            '        <p class="caution">{0}</p>\n'.format(_text(words["unheard"]))
            if unheard
            else ""
        ),
    )


def _secure_attributes(words, secure, page):
    """Where a microphone on the plain page should go: the same page on the HTTPS address."""
    if not secure:
        return ""
    return ' data-secure="{0}" data-secure-page="{1}"'.format(
        _attr(secure), _attr(secure) + words.link(page)
    )


def _tiles(words, files=False, messages=False):
    tiles = TILES + ((FILES_TILE,) if files else ()) + ((MESSAGES_TILE,) if messages else ())
    links = "\n".join(
        """        <a href="{href}">
          <svg aria-hidden="true" viewBox="0 0 24 24">{icon}</svg>
          {label}
        </a>""".format(href=words.link(path), icon=icon, label=_text(words[word]))
        for path, word, icon in tiles
    )
    return """      <nav class="tiles{many}" aria-label="Sections">
{links}
      </nav>
""".format(
        links=links, many={4: " four", 5: " five"}.get(len(tiles), "")
    )


#: A note, for a recording on the Files page.
NOTE = (
    '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M9 18V6l10-2v12"/>'
    '<circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/></svg>'
)

#: A page with a folded corner, for a file the browser cannot show.
DOCUMENT = (
    '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M6 2.75h8.25L19 7.5V21.25H6z"/>'
    '<path d="M14 2.75V7.5h5"/></svg>'
)


def files_page(hub, files, words=None, here=None, refused=False):
    """What people have added from their own phones, and the button to add more.

    Everyone sees everything here -- the hub has no accounts -- and the page says so before
    the button rather than after it.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    items = []
    for item in files:
        src = "/files/{0}".format(quote(item["name"], safe=""))
        kind = item["name"].rsplit(".", 1)[-1].upper()[:4] if "." in item["name"] else ""
        # The name the file had on the phone, without its type, which the card shows anyway.
        label = item.get("label") or ""
        label = label.rsplit(".", 1)[0] if "." in label else label
        named = '<span class="name">{0}</span>'.format(_text(label)) if label else ""
        if item["shown"] == "image":
            shown = '<a href="{0}"><img src="{0}" alt="{1}" loading="lazy"></a>'.format(
                src, _attr(label)
            )
        elif item["shown"] == "video":
            shown = '<video controls preload="none" src="{0}"></video>'.format(src)
        elif item["shown"] == "audio":
            # A recording gets a note and its type over the player, so its card is not a
            # player floating at the top of an empty square.
            shown = (
                '<div class="sound">{0}<span class="kind">{1}</span>{2}'
                '<audio controls preload="none" src="{3}"></audio></div>'
            ).format(NOTE, _text(kind), named, src)
        else:
            # A document shows a page with its type on it, `PDF` or `TXT`, which reads the
            # same in every language, and its name under that.
            shown = (
                '<a class="download" href="{0}" download>{1}'
                '<span class="kind">{2}</span>{3}</a>'
            ).format(src, DOCUMENT, _text(kind), named)
        items.append("        <li>{0}</li>".format(shown))
    listing = (
        '      <ul class="files">\n{0}\n      </ul>\n'.format("\n".join(items))
        if items
        else '      <p class="lede">{0}</p>\n'.format(_text(words["files_none"]))
    )
    body = _sitehead(hub, "/files", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <form class="addfile" method="post" action="{action}" enctype="multipart/form-data">
        <p id="filesnotice">{notice}</p>
{refused}        <input type="file" name="file" accept="{accept}" required
               aria-label="{add}" aria-describedby="filesnotice">
        <button type="submit">{add}</button>
      </form>
{listing}    </div>
  </main>
  <script src="/files.js" defer></script>
""".format(
        title=_text(words["files"]),
        action=words.link("/files"),
        notice=_text(words["files_notice"]),
        refused=(
            '        <p class="caution">{0}</p>\n'.format(_text(words["files_refused"]))
            if refused
            else ""
        ),
        accept=_attr(UPLOAD_ACCEPT),
        add=_text(words["files_add"]),
        listing=listing,
    )
    return document(hub, words["files"], body, words=words)


def _message_body(message):
    """One message's insides. Everything in it is a stranger's, so all of it is escaped, and
    `dir="auto"` lets each be in its own direction whatever language the page is in."""
    age = message.get("age")
    return "{name}{when}{text}{voice}".format(
        name='<p class="who">{0}'.format(
            '<b dir="auto">{0}</b> '.format(_text(message["name"])) if message["name"] else ""
        ),
        # Filled in by the script, which can say "2 minutes ago" in the reader's language.
        when='<span class="when"{0}></span></p>'.format(
            "" if age is None else ' data-age="{0}"'.format(int(age))
        ),
        text=(
            '<p class="words" dir="auto">{0}</p>'.format(_text(message["text"]))
            if message["text"]
            else ""
        ),
        voice=(
            '<audio controls preload="none" src="/messages/voice/{0}"></audio>'.format(
                _attr(message["voice"])
            )
            if message["voice"]
            else ""
        ),
    )


def message_items(messages):
    """The list's rows, for the page and for the script that adds new ones to it."""
    return "\n".join(
        '        <li id="m{0}">{1}</li>'.format(message["id"], _message_body(message))
        for message in messages
    )


def _older_link(path, older, words):
    if older is None:
        return ""
    return '      <p class="pager"><a href="{0}">{1}</a></p>\n'.format(
        words.link("{0}?before={1}".format(path, older)), _text(words["earlier"])
    )


def messages_page(
    hub, messages, older=None, newest=True, refused=False, words=None, here=None
):
    """The shared room: say something, then what people have said, newest first."""
    words = words or Words(DEFAULT_LANGUAGE)
    body = _sitehead(hub, "/messages", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <form class="say" method="post" action="{action}"{secure} enctype="multipart/form-data">
        <p id="saynotice">{notice}</p>
        <p class="caution"{unrefused}>{refused}</p>
        <input type="text" name="name" maxlength="{max_name}" autocomplete="nickname"
               aria-label="{name}" placeholder="{name}">
        <textarea name="text" rows="3" maxlength="{max_text}" aria-label="{write}"
                  aria-describedby="saynotice" placeholder="{write}"></textarea>
        <label class="mic">
          {microphone}
          <span>{talk}</span>
          <input type="file" name="voice" accept="audio/*" capture>
        </label>
        <button class="send" type="submit">{send}</button>
      </form>
      <p class="lede none"{some}>{none}</p>
      <ul class="said"{newest}>
{items}
      </ul>
{older}    </div>
  </main>
  <script src="/messages.js" defer></script>
""".format(
        title=_text(words["messages"]),
        action=words.link("/messages"),
        secure=_secure_attributes(words, hub.get("secure"), "/messages"),
        notice=_text(words["messages_notice"]),
        unrefused="" if refused else " hidden",
        refused=_text(words["messages_refused"]),
        max_name=MAX_NAME,
        max_text=MAX_TEXT,
        name=_attr(words["messages_name"]),
        write=_attr(words["messages_write"]),
        microphone=MICROPHONE,
        talk=_text(words["talk"]),
        send=_text(words["messages_send"]),
        some=" hidden" if messages else "",
        none=_text(words["messages_none"]),
        newest=" data-newest" if newest else "",
        items=message_items(messages),
        older=_older_link("/messages", older, words),
    )
    return document(hub, words["messages"], body, words=words)


def keeper_page(hub, messages, older=None, wrong=False, words=None, here=None):
    """Where the person looking after the box takes messages out: tick them, type the code."""
    words = words or Words(DEFAULT_LANGUAGE)
    items = "\n".join(
        '        <li><label><input type="checkbox" name="remove" value="{0}">'
        "<div>{1}</div></label></li>".format(message["id"], _message_body(message))
        for message in messages
    )
    body = _sitehead(hub, "/messages/keeper", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <form class="keep" method="post" action="{action}" enctype="multipart/form-data">
{wrong}        <input type="text" name="code" inputmode="numeric" autocomplete="off" required
               aria-label="{code}" placeholder="{code}">
        <button type="submit">{remove}</button>
{none}        <ul class="said">
{items}
        </ul>
      </form>
{older}    </div>
  </main>
""".format(
        title=_text(words["messages"]),
        action=words.link("/messages/keeper"),
        wrong=(
            '        <p class="caution">{0}</p>\n'.format(_text(words["messages_wrong"]))
            if wrong
            else ""
        ),
        code=_attr(words["messages_code"]),
        remove=_text(words["messages_remove"]),
        none=(
            ""
            if messages
            else '        <p class="lede">{0}</p>\n'.format(_text(words["messages_none"]))
        ),
        items=items,
        older=_older_link("/messages/keeper", older, words),
    )
    return document(hub, words["messages"], body, words=words)


def welcome_page(
    hub,
    from_portal=False,
    words=None,
    here=None,
    files=False,
    unheard=False,
    messages=False,
):
    """The first page a reader sees, and for most of them the only one they arrive at.

    Rebuilt on 7 December 2026 from the owner's prototype: a language pill, the question box,
    the shelves as three picture tiles, and four questions to tap. No name bar, no text nav,
    and nothing about the hub itself. A microphone and a My files tile join it when the hub
    can listen and take uploads; until then it offers only what works.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    portal_note = ""
    if from_portal:
        # Android and iOS both open captive portals in a cut-down sign-in window that
        # disappears when it is dismissed. A reader who starts reading in it loses the page.
        # This is the first sentence a reader ever sees on a hub -- it arrives in the sign-in
        # window their phone opens the moment they join the network, before the front page
        # itself. It was English in every language until 19 August 2026, and the reader-path
        # budget did not catch it because nothing measured the page in this state. The
        # measurement now renders it; this is why it does.
        portal_note = """      <div class="note">
        <p>{note} <span class="hostname">{hostname}</span></p>
      </div>
""".format(
            note=_text(words["portal_note"]), hostname=_text(hub["hostname"])
        )

    # The front page has no name bar and no text nav: the language pill, the question box,
    # then the shelves as picture tiles. Only things that work are offered -- talking and
    # uploading get their buttons when the hub can do them.
    body = """  <div class="sitehead homehead">
    <div class="wrap">
      <span class="brand">{mark}<span>{name}</span></span>
{picker}    </div>
  </div>
  <main id="main" class="home">
    <div class="wrap">
{talk}{ask}{tiles}{examples}{portal_note}    </div>
  </main>
{talk_script}""".format(
        talk=_talk_form(words, unheard, hub.get("secure")) if hub.get("talks") else "",
        talk_script='  <script src="/talk.js" defer></script>\n' if hub.get("talks") else "",
        mark=MARK,
        name=_text(hub["name"]),
        picker=language_form(words, here),
        # No autofocus, deliberately. Focusing the box opens the phone's keyboard over the
        # bottom two-thirds of the screen, which is exactly where the tiles and the tappable
        # questions are.
        ask=ask_form(hero=True, words=words),
        tiles=_tiles(words, files, messages),
        examples=_example_questions(words),
        portal_note=portal_note,
    )
    return document(
        hub,
        hub["name"],
        body,
        description=(
            "Ask a question and get an answer from the books stored on this hub. "
            "No internet required."
        ),
        words=words,
    )


#: A Markdown heading at the start of a line, as it sits in a normalised pack file.
PASSAGE_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)


#: A Markdown heading on the first line of a passage, with the text it carries.
LEADING_HEADING = re.compile(r"^\s*#{1,6}\s+(.*?)\s*$")


def passage_text(text, section=None):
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

    `section` is the one exception, and it is a deduplication rather than an edit. A citation
    prints the section it came from in the line above the quote, and a passage that begins at
    the top of that section begins with its heading -- so the reader was being shown
    *Clean Water* and then *Clean Water* again, on every citation on every answer page. The
    same argument `title_page` already makes about a book whose first line repeats its own
    title, which on a phone costs most of the first screen.

    Only a **heading** on the **first line** matching the **same words** is dropped. A
    paragraph that happens to read like the section name stays, a heading further down stays,
    and a heading that says something the label does not stays -- because at that point it is
    telling the reader something.
    """
    text = text or ""
    if section:
        lines = text.split("\n")
        for index, line in enumerate(lines):
            if not line.strip():
                continue
            heading = LEADING_HEADING.match(line)
            if heading and heading.group(1).casefold() == str(section).strip().casefold():
                rest = "\n".join(lines[index + 1:])
                # Unless the heading was the whole passage. A citation with an empty quote
                # under it reads as a hub that has broken, and saying the section name twice
                # is better than saying nothing at all.
                if rest.strip():
                    text = rest
            break

    without_syntax = PASSAGE_HEADING.sub("", text)
    # Blank lines separate paragraphs; single newlines are the source file's wrapping and are
    # not the author's. Collapsing them is what lets the quote wrap to the reader's screen.
    paragraphs = re.split(r"\n\s*\n", without_syntax)
    return "\n\n".join(" ".join(part.split()) for part in paragraphs if part.strip())


def _citation_list(hits, marks=True, words=None):
    """The retrieved passages, each a link into the book at the lines it came from.

    `marks` is what tells the two readers of this list apart. On an answer page a passage is
    labelled `C1` because the paragraph above it says `[C1]`, and the label is the join between
    the two. On the search page there is no paragraph and nothing refers to them, so the label
    is the position in the results, which is what it actually means there.
    """
    entries = []
    for hit in hits:
        citation = hit["citation"]
        # The line span is the whole point: a citation opens the book at the passage it was
        # taken from, not at the front cover. `?lines=` is what the reading view already reads.
        href = "/library/{pack}/{title}?lines=L{start}-L{end}".format(
            pack=quote(str(hit["pack"]["id"]), safe=""),
            title=quote(str(citation["content_id"]), safe=""),
            start=citation["line_start"],
            end=citation["line_end"],
        )
        # The fragment goes on last: a language parameter appended after `#L9` would be part
        # of the fragment rather than of the query, and the reading view would never see it.
        if words is not None:
            href = words.link(href)
        href = "{0}#L{1}".format(href, citation["line_start"])
        author = (
            '<span class="by">{0}</span>'.format(_text(citation["author"]))
            if citation.get("author")
            else ""
        )
        entries.append(
            """        <li id="{anchor}">
          <a class="source" href="{href}">
            <span class="mark">{mark}</span>
            <span class="title">{title}</span>
            {author}
            <span class="where">{section}</span>
          </a>
          <blockquote>{text}</blockquote>
        </li>""".format(
                href=href,
                anchor=_text(citation["id"]),
                mark=_text(citation["id"] if marks else str(hit["rank"])),
                title=_text(citation["title"]),
                author=author,
                # The section is the book's own name for where this sits, and it stays. What
                # went with it until 19 August 2026 was `lines 3-7`, and the reader-path
                # budget is what made that a decision instead of furniture: it is a coordinate
                # into a normalised file, it means nothing in any other copy of the book, and
                # the link beside it already opens at exactly those lines and highlights them.
                # Six English words on every answer page, saying to a reader who has never used
                # an interface something only a maintainer could act on.
                #
                # The section is handed to `passage_text` as well as printed here, and that is
                # its second job: a passage starting at the top of a section starts with this
                # same heading, so the quote below would otherwise repeat the line above it.
                section=_text(citation["section"]),
                text=_text(passage_text(hit["text"], citation["section"])),
            )
        )
    return """      <ol class="sources">
{entries}
      </ol>
""".format(
        entries="\n".join(entries)
    )


def ask_page(hub, record, question="", searchable=True, words=None, here=None, spoken=""):
    """A question, its sources, and the answer if it has arrived.

    The order on the page is the order the hub can actually produce them, and it is also the
    order of trust: the passages are what the library holds, and the paragraph is written from
    them. A reader who reads only the top of this page has read the sourced part.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    if not searchable:
        body = _sitehead(hub, "/", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <p class="lede">{lede}</p>
      <a class="action" href="{library}">
        <span class="label">{browse}</span>
      </a>
    </div>
  </main>
""".format(
            title=_text(words["nav_ask"]),
            lede=_text(words["not_searchable"]),
            browse=_text(words["read_books"]),
            library=words.link("/library"),
        )
        return document(hub, words["nav_ask"], body, words=words)

    if record is None:
        # No lede. This is the page a reader reaches by asking nothing, and a paragraph
        # explaining what the box is for is the kind of sentence the front page had seven of
        # until 17 August. The box is above it and says what it is.
        body = _sitehead(hub, "/", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
{form}    </div>
  </main>
""".format(
            title=_text(words["nav_ask"]),
            form=ask_form(question, autofocus=True, words=words),
        )
        return document(hub, words["nav_ask"], body, words=words)

    body = _sitehead(hub, "/", words, here=here) + """  <main id="main">
    <div class="wrap">
{thread}{spoken}      <h1 class="question">{question}</h1>
{forgotten}      <div id="answer">
{region}      </div>
{search}    </div>
  </main>
  <script src="{script}" defer></script>
""".format(
        # Above the question, not below it: a reader arriving on this page -- from a bookmark,
        # from the back button, from a reload -- has to be able to see what "what about for a
        # child?" is a follow-up to before they read the answer to it.
        thread=thread_block(record, words),
        spoken=_spoken_note(spoken),
        question=_text(record["question"]),
        forgotten=forgotten_note(record, words),
        region=answer_region(record, words, speaks=hub.get("speaks", ())),
        # The way out of the answer and into the library's own index. It is below the answer
        # rather than beside the box, because the reader it is for is the one who has read what
        # came back and wants the passages without the paragraph -- and because searching
        # costs 20-odd milliseconds against the model's half-minute, it is worth offering
        # while they are still waiting.
        search=search_link(record["question"], words),
        script=SCRIPT,
    )

    # Without JavaScript the page asks for itself again; with it, the tag is inside
    # `<noscript>` and is never parsed, and `ask.js` replaces the region above instead. Both
    # paths end at the same page.
    #
    # How long a scriptless reader waits between reloads, and it is not one number.
    #
    # Four seconds while the answer itself is still being written: there is nothing to read
    # yet, so a reload costs nothing and brings the next few words. Once the answer is there
    # and only the books' pass is outstanding, the reader has something in front of them and a
    # reload is an interruption -- over the whole archive that pass runs for minutes, which at
    # four seconds is dozens of them. So it backs off to twenty.
    if not unfinished(record):
        refresh = None
    elif record["status"] in ("working", None) and not record.get("answer"):
        refresh = 4
    else:
        refresh = 20
    return document(hub, record["question"][:60] or "Ask", body, refresh=refresh, words=words)


def _spoken_note(code):
    """The language a spoken question was heard in, by its own name, over the question.

    No sentence around it, so it needs no translating: a microphone and `Français`. A reader
    whose Vietnamese was taken for Thai sees `ไทย` there and knows why the answer is wrong.
    """
    heard = language(code)
    if not code or heard["code"] != code.strip().lower():
        return ""
    return '      <p class="spoken">{0}<span lang="{1}" dir="{2}">{3}</span></p>\n'.format(
        MICROPHONE, _attr(heard["code"]), _attr(heard["dir"]), _text(heard["endonym"])
    )


def search_link(question, words=None):
    """A link to the same words, searched in the books with no model involved.

    It used to carry a second clause after the link -- *the passages, with no answer written
    over them* -- explaining what the first clause already said. Cut on 19 August 2026: the
    link is one line and it is the whole offer.
    """
    if not (question or "").strip():
        return ""
    words = words or Words(DEFAULT_LANGUAGE)
    href = words.link("/search?q={0}".format(quote(question, safe="")))
    return """      <p class="searchout"><a href="{href}">{label}</a></p>
""".format(href=href, label=_text(words["look_in_books"]))


def unfinished(record):
    """Whether anything on this page is still being written."""
    return record["status"] == "working" or record.get("library_status") == "working"


def answer_region(record, words=None, speaks=()):
    """Everything below the question box: the answer, the library's answer, the passages.

    Rendered as one fragment because it is also what `/ask.json` hands to `ask.js`. Two ways of
    building the same block is how they end up disagreeing.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    status = record["status"]
    # The interface is offered in far more languages than this hub's model writes well in, and
    # those are different promises. Where the smaller one is all the hub can keep, it says so
    # over the answer rather than letting a reader assume the prose is as trustworthy as the
    # page around it. `measurements/wp5-answer-language/` is where the judgement comes from.
    caution = (
        '      <p class="caution">{0}</p>\n'.format(_text(words["cannot_write"]))
        if words.answers != ANSWERS_WELL and status not in ("no_model", "no_source")
        else ""
    )
    sources = _citation_list(record["hits"], words=words) if record["hits"] else ""
    # The ids this page can actually take a reader to. Anything else the model writes in
    # square brackets stays plain text.
    cited = {hit["citation"]["id"] for hit in record["hits"]}

    if status == "no_source":
        # **The refusal is written here and never read out of the record.** `ask.py` files
        # `NO_SOURCE_FOUND_MESSAGE` into `record["answer"]` when nothing was found, and a
        # record is cached per question and handed to every reader who asks it -- in whatever
        # language each of them picked. Any sentence of the hub's stored in a record is
        # therefore a sentence that can never be translated at render time, which is what this
        # one was until 19 August 2026. The constant stays in `villagewell_content.answer` for
        # the API path, which has no reader and no language.
        answer = """      <div class="answer refusal">
        <p class="refused">{message}</p>
        <p class="why">{why}</p>
      </div>
""".format(message=_text(words["no_source"]), why=_text(words["refusal_why"]))
    elif status == "no_model":
        answer = """      <div class="answer nomodel">
        <p><strong>{lead}</strong> {rest}</p>
      </div>
""".format(lead=_text(words["no_model"]), rest=_text(words["no_model_rest"]))
    elif status == "failed":
        answer = """      <div class="answer failed">
        <p><strong>{lead}</strong> {rest}</p>
      </div>
""".format(lead=_text(words["failed"]), rest=_text(words["failed_rest"]))
    elif status == "working" and not record.get("partial"):
        # About a second, now that the passages are not read in first. The page still says
        # something rather than nothing, because a blank panel is indistinguishable from a
        # hub that has broken.
        answer = """      <div class="answer working">
        <p>{0}</p>
      </div>
""".format(_text(words["writing"]))
    else:
        text = record["partial"] if status == "working" else record["answer"]
        if status == "working":
            tail = '<p class="took">{0}</p>'.format(_text(words["still_writing"]))
        elif status == "interrupted":
            # Half an answer beside the note that it is half an answer is something a reader
            # can judge. Silently keeping it as if whole is not.
            tail = '<p class="took">{0}</p>'.format(_text(words["interrupted"]))
        elif record.get("wall_seconds"):
            tail = '<p class="took">{0}</p>'.format(
                _text(words["took"].format(round(record["wall_seconds"])))
            )
        else:
            tail = ""
        answer = """      <div class="answer {kind}">
        <p class="from">{notice}</p>
{paragraphs}
        {tail}{hear}
      </div>
""".format(
            # A player for the finished answer, where this hub has a voice for the language.
            # No label: the play triangle is the same in every language. `ask.js` turns it into
            # one round button; without scripting it stays the browser's own player.
            hear=(
                '\n        <audio class="hear" controls preload="none" '
                'src="/speak?k={0}"></audio>'.format(_attr(record["key"]))
                if status != "working" and record.get("answer") and words.code in speaks
                else ""
            ),
            notice=_text(words["from_model"]),
            kind=("working" if status == "working" else
                  "interrupted" if status == "interrupted" else "direct"),
            # **No citation links in this answer, ever**, and that is what makes the label
            # above it true rather than hopeful. This is the direct pass: it is asked with no
            # passages in front of it, so there is nothing here it could legitimately be
            # citing. `direct_request_body` tells the model not to invent citations, which is
            # an instruction and not a guarantee -- and a model that wrote `[C1]` anyway would
            # get a working link to a passage, directly underneath a label saying no book here
            # says this. Passing no ids leaves `[C1]` as plain text, which reads as the model's
            # mistake instead of as the hub's claim. The grounded answer in `_library_block`
            # still links, because there the passages are real and were in the prompt.
            paragraphs=_paragraphs(text, ()),
            tail=tail,
        )

    # **One box, at the end, continuing one conversation.**
    #
    # There were two: one under the hub's answer and one under the books' answer, each
    # continuing "that" answer. It made a fork out of every reply, and it offered something
    # this hub does not do -- `ask.py` decided on 17 August that a follow-up never searches
    # the books, so the box labelled *ask more about what the books say* could not have done
    # that even in principle. A conversation has one thread and now one place to continue it.
    #
    # It appears as soon as the model's answer is written, even while the books are still
    # being searched (asked for on 23 December 2026: that search runs for minutes). `ask.js`
    # keeps the box a reader is typing in when it brings in the rest of the page.
    conversation = ""
    if status in ("ready", "interrupted"):
        conversation = followup_form(record, "model", words) + _keeping_note(words)

    return (
        caution
        + answer
        + _library_block(record, cited, sources, "", words)
        + conversation
    )


def _library_block(record, cited, sources, followup="", words=None):
    """The second answer: the one written from books, when there is one.

    This is appended under the model's answer rather than replacing it. A reader part-way
    through reading a paragraph should not have it swapped out from under them, and the two
    answers are different kinds of thing -- one is what the model knows, one is what this hub
    can show you in a book.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    state = record.get("library_status")

    if state == "working":
        return """      <div class="library waiting">
        <p>{0}</p>
      </div>
""".format(_text(words["checking_books"]))

    if state == "uncovered":
        return """      <div class="library uncovered">
        <p><strong>{lead}</strong> {rest}</p>
      </div>
{closest_heading}{sources}""".format(
            lead=_text(words["uncovered"]),
            rest=_text(words["uncovered_rest"]),
            closest_heading=(
                '      <h2>{0}</h2>\n'.format(_text(words["closest"])) if sources else ""
            ),
            sources=sources,
        )

    if state == "ready":
        # The follow-up box goes between the answer and its citations rather than after them:
        # a reader who wants to narrow this answer should not have to scroll past three books
        # to find where to say so.
        return """      <div class="library">
        <p class="from">{from_books}</p>
{paragraphs}
      </div>
{followup}      <details class="where">
        <summary>{where}</summary>
{sources}      </details>
""".format(
            from_books=_text(words["from_books"]),
            paragraphs=_paragraphs(record.get("library_answer"), cited),
            followup=followup,
            where=_text(words["where_from"]),
            sources=sources,
        )

    # "failed" or "skipped": say nothing about a second answer, but never hide the passages.
    if sources:
        return '      <h2>{0}</h2>\n{1}'.format(_text(words["found_passages"]), sources)
    return ""


def _terms(words):
    return ", ".join('<span class="term">{0}</span>'.format(_text(word)) for word in words)


def _plan_notes(plan, everyday=(), words=None):
    """What one index did with the words, as sentences a reader can act on.

    Three things can happen to a word between the box and the index, and only the first is
    obvious from the results: it is searched for, it is dropped as an ordinary English word
    before the planner ever sees it, or it is set aside by the planner because it appears in
    too much of this library to narrow anything down. A reader who is shown only the passages
    cannot tell a bad match from a word that was never used, which is the whole reason this
    block is on the page.

    **The count and what follows it are two sentences, and they used to be one.** The page
    assembled *Only 3 passages has all of* and *the words, so this also shows...* into a single
    line built out of two fragments in English word order, which no other language survives.
    Each half is a whole sentence now, so each can be written the way its own language writes
    it -- and the count sentence is simply left out when the hub does not have the number,
    rather than turning into a fourth English fragment.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    answered = plan.get("answered_by")
    notes = []
    if not answered or not answered.get("terms"):
        return notes

    notes.append(
        "<p>{0}</p>".format(_format(words["searched_for"], _terms(answered["terms"])))
    )
    # Second, because it is the other half of the same sentence: these are the words the
    # reader typed that the first line does not account for.
    notes.extend(_everyday_note(everyday, words))

    dropped = list(plan.get("dropped") or [])
    if dropped:
        notes.append(
            '<p class="aside">{0}</p>'.format(_format(words["set_aside"], _terms(dropped)))
        )

    # How hard the search had to be to fill the page. The planner requires every word first
    # and gives them up one at a time, rarest kept longest, so which rung answered is the
    # difference between "these passages are all about your words" and "these are the closest
    # thing there was". A reader shown the second as though it were the first will conclude
    # the library is worse than it is.
    kept = list(plan.get("kept") or [])
    rungs = plan.get("rungs") or []
    strictest = rungs[0].get("hits") if rungs and "hits" in rungs[0] else None
    given_up = [term for term in kept if term not in answered["terms"]]

    if answered.get("operator") == "OR":
        notes.append(
            '<p class="aside">{0}{1}</p>'.format(
                _how_many_had_all(strictest, words), _text(words["widened_any"])
            )
        )
    elif given_up:
        notes.append(
            '<p class="aside">{0}{1}</p>'.format(
                _how_many_had_all(strictest, words),
                _format(words["widened_drop"], _terms(given_up)),
            )
        )
    elif len(answered["terms"]) > 1:
        notes.append('<p class="aside">{0}</p>'.format(_text(words["all_have"])))
    return notes


def _how_many_had_all(hits, words):
    """The count sentence, or nothing at all when the hub does not have the count.

    No plural forms and no agreement: *Passages with all of these words: 3.* takes a bare
    integer, so one row per language covers zero, one and many, in languages whose plurals do
    not work like English's.
    """
    if hits is None:
        return ""
    return _format(words["with_all"], str(hits)) + " "


def _everyday_note(everyday, words=None):
    words = words or Words(DEFAULT_LANGUAGE)
    if not everyday:
        return []
    return [
        '<p class="aside">{0}</p>'.format(
            _format(words["not_searched_for"], _terms(everyday))
        )
    ]


def _searched_block(account, words=None):
    """The words the hub searched for, above the passages they found.

    A plan belongs to an index, and a hub can carry several packs whose term statistics differ,
    so in principle two packs can search for different words. In practice a hub carries one
    archive index and they do not, so identical plans are said once; the pack is named only
    when they actually diverge, because a reader should not be made to read the same sentence
    twice to find out they are the same.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    packs = account.get("packs") or []
    everyday = account.get("everyday") or []

    grouped = []
    for entry in packs:
        plan = entry["plan"]
        answered = plan.get("answered_by") or {}
        signature = (
            tuple(answered.get("terms") or ()),
            answered.get("operator"),
            tuple(plan.get("dropped") or ()),
        )
        for group in grouped:
            if group["signature"] == signature:
                group["packs"].append(entry["pack"])
                break
        else:
            grouped.append({"signature": signature, "plan": plan, "packs": [entry["pack"]]})

    blocks = []
    for group in grouped:
        # The everyday words are a property of the question, not of an index, so they are said
        # once under the first plan rather than repeated under every pack.
        notes = _plan_notes(group["plan"], everyday if not blocks else (), words)
        if not notes:
            continue
        if len(grouped) > 1:
            notes.insert(
                0,
                '<p class="aside">{0}</p>'.format(
                    _format(
                        words["in_pack"],
                        ", ".join(_text(str(pack.get("id"))) for pack in group["packs"]),
                    )
                ),
            )
        blocks.extend(notes)

    if not blocks:
        # Every word was an everyday one, or there were no words at all: there is no plan to
        # show because nothing was searched for. Saying so is the only useful thing this page
        # can do, and it is more useful than an empty result list.
        if not everyday:
            return ""
        blocks = [
            "<p>{0}</p>".format(_text(words["nothing_to_search"]))
        ] + _everyday_note(everyday, words)
    return """      <div class="searched">
        {notes}
      </div>
""".format(notes="\n        ".join(blocks))


def search_page(hub, terms, hits, account, searchable=True, words=None, here=None):
    """The library's own index, with the reader holding the search terms.

    This is the same retrieval `/ask` runs and nothing else: the same index, the same planner,
    the same passages, the same citation links into the books. What it removes is the model.
    On the ask page the hub chooses the words, never shows them, and makes the reader wait tens
    of seconds on a paragraph before they can see what the library matched -- so a reader who
    wants to correct a search has to ask a whole question again to try. Here the words are the
    reader's, they are printed back, and correcting them costs one edit and 20-odd
    milliseconds.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    form = """      <form class="find" method="get" action="/search">
        <label for="q">{label}</label>
        <input id="q" type="search" name="q" value="{terms}" autocomplete="off"
               placeholder="{placeholder}"{autofocus}>{carried}
        <button type="submit">{find}</button>
      </form>
""".format(
        label=_text(words["find_label"]),
        placeholder=_attr(words["find_placeholder"]),
        find=_text(words["find"]),
        terms=_attr(terms or ""),
        autofocus=" autofocus" if not (terms or "").strip() else "",
        carried=_carried(words),
    )

    if not searchable:
        body = _sitehead(hub, "/library", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <p class="lede">{lede}</p>
      <a class="action" href="{library}">
        <span class="label">{back}</span>
      </a>
    </div>
  </main>
""".format(
            title=_text(words["search_title"]),
            lede=_text(words["not_searchable"]),
            back=_text(words["back_to_library"]),
            library=words.link("/library"),
        )
        return document(hub, words["search_title"], body, words=words)

    if not (terms or "").strip():
        results = """      <p class="lede">{lede}</p>
      <p class="lede">{by_name} <a href="{catalogue}">{catalogue_label}</a>.</p>""".format(
            lede=_text(words["search_lede"]),
            by_name=_text(words["search_by_name"]),
            catalogue_label=_text(words["search_catalogue"]),
            catalogue=words.link("/catalogue"),
        )
        searched = ""
    elif hits:
        results = """      <h2 class="foundhead">{count}</h2>
{sources}""".format(
            count=_format(words["search_found"], str(len(hits))),
            sources=_citation_list(hits, marks=False, words=words),
        )
        searched = _searched_block(account, words)
    else:
        # The advice used to end *so `lockjaw` finds what `tetanus prophylaxis` may not*,
        # which is a good sentence and two English medical words. Picking the equivalent pair
        # in Bengali is authorship rather than translation, and getting it wrong teaches a
        # reader the wrong word for a disease. The advice stands without the example.
        results = """      <p class="lede">{none} {rest}</p>""".format(
            none=_text(words["search_none"]), rest=_text(words["search_none_rest"])
        )
        searched = _searched_block(account, words)

    body = _sitehead(hub, "/library", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
{form}{searched}
{results}
    </div>
  </main>
""".format(title=_text(words["search_title"]), form=form, searched=searched, results=results)
    return document(
        hub,
        words["search_title"],
        body,
        description=(
            "Search the words inside every book on this hub, and read the passages that "
            "match. No internet required."
        ),
        words=words,
    )


def _clock(seconds):
    """A duration as `M:SS`, or `H:MM:SS` past an hour.

    Deliberately not words. `3 minutes` is one string times fifty-eight languages plus a plural
    rule in each; `3:04` is what every media player a reader has ever seen already shows, and it
    needs no translation and no plural.
    """
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "{0}:{1:02d}:{2:02d}".format(hours, minutes, secs)
    return "{0}:{1:02d}".format(minutes, secs)


def media_href(pack, title):
    return "/library/{0}/{1}".format(
        quote(str(pack.get("id") or ""), safe=""),
        quote(str(title.get("id") or ""), safe=""),
    )


def media_src(pack, title, artifact):
    """Where the bytes are. A separate address from the page, because a player asks for ranges
    of it and a page is not a thing you ask for the middle of."""
    return "/media/{0}/{1}".format(
        quote(str(pack.get("id") or ""), safe=""),
        quote(str(title.get("id") or ""), safe=""),
    )


def player(kind, src, media_type, words):
    """The audio or video element, with the fallback a browser that cannot play it will show.

    `preload="none"` is the whole reason this is a function rather than a line. A shelf of
    films on a hub served over one Wi-Fi radio must not start moving bytes for anything the
    reader has not asked to watch, and the browser default is to start fetching metadata for
    every element on the page. Nothing is read off the disk until somebody presses play.
    """
    element = "video" if kind == "film" else "audio"
    return """      <{element} class="player" controls preload="none"{extra}>
        <source src="{src}" type="{media_type}">
        <p class="note">{unsupported}</p>
      </{element}>""".format(
        element=element,
        extra=' playsinline width="640" height="480"' if element == "video" else "",
        src=_attr(src),
        media_type=_attr(media_type),
        unsupported=_text(words["player_unsupported"]),
    )


#: The shelves inside the film page, in the order they are shown. A title is on the first one
#: its topics name; a title naming none goes after them, under no heading.
SHELF_ORDER = ("feature", "short", "cartoon")


def shelf_page(hub, kind, packs, words=None, here=None):
    """One shelf: what this hub holds of it, or a sentence saying it holds none.

    The shelves are in the navigation whether or not anything is on them, which was argued for
    when they were both always empty: a reader looking for music should find out in one tap
    that this hub has none, rather than concluding the hub is broken or that they looked in the
    wrong place. That argument still holds. What has changed is that the page can now be the
    other thing.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    shelf = MEDIA_SHELVES[kind]
    heading = words[shelf["nav"]]

    rows = []
    grouped = {}
    for pack, title in shelf_titles(packs, kind):
        artifact = playable_artifact(title)
        if artifact is None:
            # A title filed as music with nothing playable in it is a broken pack, not a row
            # for a reader to tap and find nothing behind.
            continue
        meta = " &middot; ".join(
            part
            for part in (
                # "Unknown" is what the builder writes when nobody is credited. Saying nothing
                # says the same thing in every language.
                _text(title.get("author")) if title.get("author") != "Unknown" else "",
                _clock(artifact.get("duration_seconds")),
            )
            if part
        )
        row = """        <li><a href="{href}">
          <span class="title">{label}</span>
          <span class="meta">{meta}</span>
        </a></li>""".format(
            href=words.link(media_href(pack, title)),
            label=_text(title.get("title") or title.get("id")),
            meta=meta,
        )
        rows.append(row)
        topics = title.get("topics") or []
        shelf_name = next((name for name in SHELF_ORDER if name in topics), None)
        grouped.setdefault(shelf_name, []).append(row)

    if rows and set(grouped) != {None}:
        # Films are on shelves (asked for on 23 December 2026): full-length films, short films,
        # cartoons, each in the order the pack lists them, best-known first.
        listing = "\n".join(
            '      <h2>{0}</h2>\n      <ul class="packs">\n{1}\n      </ul>'.format(
                _text(words["shelf_" + name]) if name else "", "\n".join(grouped[name])
            ).replace("      <h2></h2>\n", "")
            for name in list(SHELF_ORDER) + [None]
            if grouped.get(name)
        )
    elif rows:
        listing = '      <ul class="packs">\n{0}\n      </ul>'.format("\n".join(rows))
    else:
        listing = '      <p class="lede">{0}</p>'.format(_text(words[shelf["none"]]))

    body = _sitehead(hub, "/{0}".format(kind), words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{heading}</h1>
{listing}
    </div>
  </main>
""".format(heading=_text(heading), listing=listing)
    return document(hub, heading, body, words=words)


def catalogue_page(hub, catalogue, query, page, page_size, total, rows, held, words=None, here=None):
    """Every work Gutenberg has, searchable, with the ones this hub holds marked.

    The hub carries the directory in full and the texts in part, and the page says which is
    which. A reader who cannot find a book here still leaves knowing its title and its author,
    which is what somebody needs in order to bring it on the next stick.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    form = """      <form class="find" method="get" action="/catalogue">
        <label for="q">Search by title, author or subject</label>
        <input id="q" type="search" name="q" value="{query}" autocomplete="off">{carried}
        <button type="submit">Search</button>
      </form>
""".format(query=_attr(query or ""), carried=_carried(words))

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
                mark = '<a class="held" href="{0}">On this hub &mdash; read it</a>'.format(
                    words.link(
                        "/library/{0}/{1}".format(
                            quote(str(location[0]), safe=""), quote(str(location[1]), safe="")
                        )
                    )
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
                '<a href="{0}">Previous</a>'.format(
                    words.link(
                        "/catalogue?q={0}&amp;page={1}".format(
                            quote(query or "", safe=""), page - 1
                        )
                    )
                )
            )
        if last < total:
            pager.append(
                '<a href="{0}">Next</a>'.format(
                    words.link(
                        "/catalogue?q={0}&amp;page={1}".format(
                            quote(query or "", safe=""), page + 1
                        )
                    )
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

    body = _sitehead(hub, "/catalogue", words, here=here) + """  <main id="main">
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
    return document(hub, "Every book Gutenberg has", body, words=words)


def library_page(hub, packs, searchable=True, words=None, here=None):
    """Every pack and title on the hub, and the box that searches inside them.

    The search form is here rather than on the front page. The front page was reduced to the
    question and nothing else at the owner's direction, and a second box beside the first one
    -- one that answers, one that finds -- is exactly the choice a reader who has never used an
    interface like this should not have to make in their first three seconds. A reader who
    wants the books themselves comes to the books, and the box is the first thing on the page
    when they arrive.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    sections = []
    for pack in packs:
        titles = []
        for title in pack.get("titles") or []:
            # Books only. A pack may carry a recording and a book together -- a language
            # course is the obvious one -- and a song listed here would send a reader to a
            # page with a player on it from a shelf whose whole promise is things to read.
            # It is on `/music`, which is one tap away and says so.
            if shelf_of(title) != "books":
                continue
            # The author and nothing else. What kind of file it is and its licence are on
            # the book's own page; on every row of a long list they are the same two phrases
            # over and over, between a reader and the names of the books.
            meta = _text(title.get("author")) if title.get("author") else ""
            titles.append(
                """        <li><a href="{href}">
          <span class="title">{label}</span>
          <span class="meta">{meta}</span>
        </a></li>""".format(
                    href=words.link(
                        "/library/{0}/{1}".format(
                            quote(str(pack.get("id") or ""), safe=""),
                            quote(str(title.get("id") or ""), safe=""),
                        )
                    ),
                    label=_text(title.get("title") or title.get("id")),
                    meta=meta,
                )
            )

        # A pack with nothing to read is not a heading on the books page. A media-only pack
        # would otherwise put its name, its description and `Nothing in this collection` in
        # front of every reader who came for a book -- three lines about a shelf they are not
        # on. It is on `/music` and `/film`, which is where its titles are.
        if not titles:
            continue

        # A pack's notes are for whoever built it (how it was fetched, what was left out).
        # They are in the manifest, and no longer between a reader and the list.
        notes = ""
        sections.append(
            # `packname` and `packmeta` say, to anything reading this page, that these words
            # came off a pack manifest rather than out of this interface. That is what the
            # reader-path count uses to tell what a reader must get through from what they
            # came to read.
            """      <h2 class="packname">{name}</h2>
      <p class="packmeta">{description}</p>
      {notes}
      <ul class="packs">
{titles}
      </ul>""".format(
                name=_text(pack.get("name") or pack.get("id")),
                description=_text(pack.get("description")),
                notes=notes,
                titles="\n".join(titles)
                or "        <li><a>{0}</a></li>".format(_text(words["empty_collection"])),
            )
        )

    if not sections:
        sections = [
            '      <p class="lede">{0}</p>'.format(_text(words["empty_hub"]))
        ]

    find = (
        """      <form class="find" method="get" action="/search">
        <label for="q">{label}</label>
        <input id="q" type="search" name="q" value="" autocomplete="off"
               placeholder="{placeholder}">{carried}
        <button type="submit">{find}</button>
      </form>
""".format(
            label=_text(words["find_label"]),
            placeholder=_attr(words["find_placeholder"]),
            find=_text(words["find"]),
            carried=_carried(words),
        )
        if searchable
        else ""
    )

    body = _sitehead(hub, "/library", words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
{find}
{sections}
    </div>
  </main>
""".format(
        title=_text(words["nav_books"]), find=find, sections="\n".join(sections)
    )
    return document(hub, words["nav_books"], body, words=words)


def _record(heading, rows):
    """Where a title came from, or what may be done with it, as a `<dl>` behind a fold.

    **The records stay and the obligation is unchanged**: `docs/CONTENT_PACKS.md` requires
    per-title provenance and licence to be visible for the thing being read, and they are, on
    this page, one tap away.

    What changed on 19 August 2026 is that they are closed when the page arrives. Seventeen
    field labels -- *Recorded as*, *Terms in short*, *Last checked* -- were the last thing
    under every book on the hub, in front of a reader who followed a citation to read one
    paragraph. A `<details>` needs no script, prints its summary in one line, and is open to
    anyone who came for exactly this. Whoever inherits a hub and has to check a licence is not
    the same reader as the one who tapped a citation, and only one of them was being served.
    """
    fields = []
    for label, value in rows:
        if not value:
            continue
        fields.append("        <dt>{0}</dt>".format(_text(label)))
        fields.append("        <dd>{0}</dd>".format(value))
    if not fields:
        return ""
    return """      <details class="record">
        <summary>{heading}</summary>
        <dl>
{fields}
        </dl>
      </details>""".format(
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


def title_page(hub, pack, title, blocks, cited=None, words=None, here=None, media=None):
    """One title, with its provenance and licence, whether it is read or played.

    A recording and a book get the same page on purpose. The licence and the upstream record
    are an obligation that does not care what the artifact is, `docs/CONTENT_PACKS.md` requires
    them per title, and a reader owed "where did this come from" for a book is owed it for a
    song. Only the middle of the page differs: prose, or a player.
    """
    words = words or Words(DEFAULT_LANGUAGE)
    licence = title.get("licence") or {}
    upstream = title.get("upstream") or {}

    label = title.get("title") or title.get("id")
    licence_label = (
        licence.get("name") or licence.get("expression") or words["licence_unrecorded"]
    )
    origin = " &middot; ".join(
        _text(part)
        for part in (
            # "mul", "und" and "zxx" are catalogue codes for many, unknown and no language.
            # They are not names, and a reader should not be shown them.
            ", ".join(
                language_names(
                    [c for c in (title.get("languages") or []) if c not in ("mul", "und", "zxx")]
                )
            ),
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

    if media is not None:
        document_html = player(media["kind"], media["src"], media["media_type"], words)
    elif blocks:
        document_html = '    <div class="doc">\n{0}\n    </div>'.format(
            _blocks_html(blocks, cited)
        )
    else:
        artifact = readable_artifact(title)
        reason = words["title_missing"] if artifact is None else words["title_unreadable"]
        document_html = '      <div class="note"><p>{0}</p></div>'.format(_text(reason))

    restrictions = []
    if licence.get("field_of_use_restriction"):
        restrictions.append(words["licence_field_of_use"])
    if licence.get("requires_account_or_clickthrough"):
        restrictions.append(words["licence_account"])
    if licence.get("redistributable"):
        restrictions.append(words["licence_copyable"])

    provenance = _record(
        words["where_from"],
        [
            (words["src_source"], _text(upstream.get("name"))),
            (
                words["src_address"],
                _url_text(upstream.get("source_url")) if upstream.get("source_url") else "",
            ),
            (words["src_edition"], _text(upstream.get("version"))),
            (words["src_copied"], _text(upstream.get("retrieved_at"))),
            (words["src_collection"], _text(pack.get("name") or pack.get("id"))),
        ],
    )
    licence_record = _record(
        words["licence"],
        [
            (words["licence_terms"], _text(licence_label)),
            (words["licence_expression"], _text(licence.get("expression"))),
            (
                words["licence_text"],
                _url_text(licence.get("url")) if licence.get("url") else "",
            ),
            (words["licence_checked"], _text(licence.get("checked_at"))),
            (
                words["licence_short"],
                _text("; ".join(restrictions)) if restrictions else "",
            ),
            (words["licence_notes"], _text(licence.get("notes"))),
        ],
    )

    byline = (
        '<p class="byline">{0}</p>'.format(_text(title.get("author")))
        if title.get("author")
        else ""
    )

    shelf = "/{0}".format(media["kind"]) if media is not None else "/library"
    body = _sitehead(hub, shelf, words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1 class="booktitle">{label}</h1>
      {byline}
      <p class="packmeta">{origin}</p>
    </div>
    <div class="wrap">
{document_html}
    </div>
    <div class="wrap">
{provenance}
{licence_record}
      {backout}
    </div>
  </main>
""".format(
        backout=(
            ""
            if media is not None
            # A media title has no back link. The shelf it came from is one tap away in the
            # navigation on every page, and a second way to the same place is a choice the
            # reader-path budget charges for and the reader gains nothing from. A book keeps
            # its link, because a reader who has scrolled through `War and Peace` is a long
            # way from the navigation at the top.
            else '<p class="backout"><a href="{0}">{1}</a></p>'.format(
                words.link("/library"), _text(words["back_to_library"])
            )
        ),
        label=_text(label),
        byline=byline,
        origin=origin,
        document_html=document_html,
        provenance=provenance,
        licence_record=licence_record,
    )
    return document(hub, label or "Title", body, words=words)


def not_found_page(hub, words=None, here=None):
    words = words or Words(DEFAULT_LANGUAGE)
    body = _sitehead(hub, None, words, here=here) + """  <main id="main">
    <div class="wrap">
      <h1>{title}</h1>
      <p class="lede">{lede}</p>
      <a class="action" href="{home}">
        <span class="label">{go}</span>
      </a>
    </div>
  </main>
""".format(
        title=_text(words["not_found"]),
        lede=_text(words["not_found_lede"]),
        # The name of the hub, not a description of what is on it. The second line under this
        # link used to read "The library and how to reach it", which is a sentence about a
        # page a reader has not seen yet, on the one page that exists to get them off it.
        go=_text(words["go_home"].format(hub["name"])),
        home=words.link("/"),
    )
    return document(hub, words["not_found"], body, words=words)
