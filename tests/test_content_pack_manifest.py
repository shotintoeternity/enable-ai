from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/content-pack-manifest.schema.json"
EXAMPLE = ROOT / "examples/content-packs/demo-public-domain/manifest.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_content_pack_schema_requires_upstream_licence_records():
    schema = _load(SCHEMA)
    item = schema["$defs"]["content_item"]
    licence = item["properties"]["licence"]
    upstream = item["properties"]["upstream"]
    artifact = item["properties"]["artifacts"]["items"]

    assert schema["properties"]["schema"]["const"] == "enable-ai/content-pack-manifest/1"
    assert "upstream" in item["required"]
    assert "licence" in item["required"]
    assert upstream["required"] == ["name", "source_url", "retrieved_at"]
    assert licence["required"] == [
        "expression",
        "name",
        "url",
        "checked_at",
        "redistributable",
        "field_of_use_restriction",
        "requires_account_or_clickthrough",
        "default_image_allowed",
    ]
    assert artifact["required"] == ["path", "media_type", "size_bytes", "sha256"]


def test_example_content_pack_manifest_has_required_provenance():
    manifest = _load(EXAMPLE)

    assert manifest["schema"] == "enable-ai/content-pack-manifest/1"
    assert manifest["pack"]["id"] == "demo-public-domain"
    assert manifest["pack"]["notes"].startswith("Fixture only.")
    assert [content["id"] for content in manifest["contents"]] == [
        "example-public-domain-reader",
        "community-health-notes",
    ]

    content = manifest["contents"][0]
    assert content["upstream"]["source_url"].startswith("https://")
    assert content["upstream"]["retrieved_at"] == "2026-08-07"
    assert content["licence"] == {
        "expression": "Public-Domain",
        "name": "Public domain",
        "url": "https://example.org/licence",
        "checked_at": "2026-08-07",
        "redistributable": True,
        "field_of_use_restriction": False,
        "requires_account_or_clickthrough": False,
        "default_image_allowed": True,
        "notes": "Constructed licence record used only to exercise the manifest fields.",
    }
    assert content["artifacts"] == [
        {
            "path": "content/example-public-domain-reader.md",
            "media_type": "text/markdown",
            "size_bytes": 718,
            "sha256": "ee42882d5bb6afdb3f5bbd7493a127063e938012495fb310d3f269e440dd5512",
        }
    ]

    second = manifest["contents"][1]
    assert second["upstream"]["version"] == "fixture"
    assert second["licence"]["notes"].startswith("Constructed licence record")
    assert second["artifacts"] == [
        {
            "path": "content/community-health-notes.md",
            "media_type": "text/markdown",
            "size_bytes": 1855,
            "sha256": "1dd2416aa297ddca186102f1dbf224ed2b2ec74d423e7a98c5187b6c1b56ae57",
        }
    ]
