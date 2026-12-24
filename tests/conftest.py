"""Make the example packs searchable before anything asks them a question.

`index.sqlite3` is not in the repository and should not be: `.gitignore` calls it derived from
the pack beside it, which is right -- an index is a build product, and on a real pack it is
gigabytes of one.

The cost of that is a trap, and it caught this project. A developer's working copy has an index
because they built one at some point, so the whole suite passes locally. **A clean checkout has
none**, so every page that needs a searchable library quietly renders its *nothing here can be
searched yet* branch instead, and the tests that assert on real answers fail on a machine that
has never done anything wrong. That is what CI is, every time.

So the index is built here, once per session, if it is missing. Building it is cheap -- the
example pack is nine chunks -- and it makes `pytest` mean the same thing on a laptop that has
been used for months and on a runner that was created ninety seconds ago.

`built_at` is fixed rather than now, matching `make content-demo`, so two builds of the same
pack are the same file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PACKS = ROOT / "examples/content-packs"

#: The same timestamp `make content-demo` stamps, so an index built by the tests and one built
#: by hand are not gratuitously different files.
BUILT_AT = "2026-08-07T00:00:00+00:00"


def build_missing_indexes(root=EXAMPLE_PACKS):
    """Build an index for every pack under `root` that has a manifest and no index.

    Returns the paths it built, which is what lets a test assert this happened rather than
    trust that it did.
    """
    from villagewell_content.index import build_index

    built = []
    if not root.is_dir():
        return built
    for manifest in sorted(root.glob("*/manifest.json")):
        pack = manifest.parent
        index = pack / "index.sqlite3"
        if index.exists():
            continue
        build_index(pack, index, built_at=BUILT_AT)
        built.append(index)
    return built


@pytest.fixture(scope="session", autouse=True)
def example_packs_are_searchable():
    """Autouse and session-scoped: nothing has to remember to ask for this.

    A fixture that a test must opt into is a fixture the next index-dependent test will forget,
    and forgetting it does not fail loudly -- it renders a different page and fails somewhere
    else entirely, which is exactly how this was found.

    The index is left where it is afterwards rather than torn down. It is gitignored, it is
    what a developer's tree has anyway, and rebuilding it for every run would be paying the
    cost of a build product on every invocation to hide the fact that it is one.
    """
    build_missing_indexes()
