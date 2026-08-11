"""Render the hub's pages as HTML.

These are whole documents built on the server and sent complete. There is no client-side
router, no hydration and no template engine, because `docs/WEB_INTERFACE.md` decided against
all three: a reader with JavaScript off, or on a browser too old to run ours, gets the same
page as everyone else.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from .library import language_names, readable_artifact

STYLESHEET = "/style.css"
ICON = "/icon.svg"


def _attr(value):
    return escape(str(value), quote=True)


def _text(value):
    return escape(str(value or ""))


def document(hub, title, body, description=None):
    """Wrap page content in the document every hub page shares.

    Every reference in this head points at this hub. That is the promise
    `scripts/validate_no_external_origins.py` enforces.
    """
    head_title = title if title == hub["name"] else "{0} - {1}".format(title, hub["name"])
    described = (
        '\n  <meta name="description" content="{0}">'.format(_attr(description))
        if description
        else ""
    )
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>{described}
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
        stylesheet=STYLESHEET,
        icon=ICON,
        body=body,
        name=_text(hub["name"]),
        version=_text(hub["version"]),
    )


def _sitehead(hub):
    return """  <div class="sitehead">
    <div class="wrap"><a href="/">{name}</a></div>
  </div>
""".format(
        name=_text(hub["name"])
    )


def _summary_sentence(summary):
    titles = summary["titles"]
    packs = summary["packs"]
    if not titles:
        return "Nothing has been copied onto this hub yet"
    title_part = "1 title" if titles == 1 else "{0} titles".format(titles)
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
    everywhere else in their life means something is broken. The page says otherwise before
    it says anything about itself.
    """
    network = (
        '<p class="network">Wi-Fi: {0}</p>'.format(_text(hub["network_name"]))
        if hub.get("network_name")
        else ""
    )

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

    action = """      <a class="action" href="/library">
        <span class="label">Browse the library</span>
        <span class="detail">{summary}</span>
      </a>
""".format(
        summary=_summary_sentence(summary)
    )

    body = """  <div class="state">
    <div class="wrap">
      <p><strong>No internet on this network, and none needed.</strong>
      Everything here is stored on the hub in this room. What you read never leaves it.</p>
    </div>
  </div>
  <header class="masthead">
    <div class="wrap">
      <h1>{name}</h1>
      {network}
    </div>
  </header>
  <main id="main">
    <div class="wrap">
      <p class="lede">A library that keeps working when the connection outside does not.
      Nothing to install, no account, no signal required.</p>
{portal_note}{action}
      <h2>Coming back</h2>
      <p>While you are connected to this network, type
      <span class="hostname">{hostname}</span> into any browser. If that does not work, use
      <span class="hostname">{address}</span>.</p>
    </div>
  </main>
""".format(
        name=_text(hub["name"]),
        network=network,
        portal_note=portal_note,
        action=action,
        hostname=_text(hub["hostname"]),
        address=_text(hub["address"]),
    )
    return document(
        hub,
        hub["name"],
        body,
        description="An offline library served by this hub. No internet required.",
    )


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

    body = _sitehead(hub) + """  <main id="main">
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

    body = _sitehead(hub) + """  <main id="main">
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
