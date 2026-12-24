from __future__ import annotations

import json
from pathlib import Path

from villagewell_mesh import SYNC_BUNDLE_SCHEMA, SYNC_CATALOG_SCHEMA, SYNC_EXCHANGE_SCHEMA
from villagewell_mesh.sync import SyncError, create_bundle, pull_bundle, rebuild_catalog

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
ROADMAP = ROOT / "docs/ROADMAP.md"
TASKS = ROOT / "TASKS.md"
SYNC = ROOT / "docs/SYNC.md"


def _write_payload(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _bundle_json(spool, bundle_id):
    return json.loads((spool / "bundles" / bundle_id / "bundle.json").read_text())


def _corrupt_block(spool, bundle_id, index):
    bundle = _bundle_json(spool, bundle_id)
    block = bundle["blocks"][index]
    (spool / "bundles" / bundle_id / block["path"]).write_bytes(b"corrupt")


def test_interrupted_content_pack_resumes_by_requesting_only_missing_blocks(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "alpha beta gamma delta epsilon zeta")
    sender = tmp_path / "hub-a"
    receiver = tmp_path / "hub-b"
    create_bundle(
        sender,
        source,
        bundle_id="content-pack-demo-2026.08.09",
        kind="content-pack",
        version="2026.08.09",
        block_size=8,
        created_at="2026-08-09T00:00:00Z",
    )

    first = pull_bundle(
        receiver,
        sender,
        "content-pack-demo-2026.08.09",
        max_blocks=1,
        now="2026-08-09T00:01:00Z",
    )
    second = pull_bundle(
        receiver,
        sender,
        "content-pack-demo-2026.08.09",
        now="2026-08-09T00:02:00Z",
    )

    assert first["schema"] == SYNC_EXCHANGE_SCHEMA
    assert first["status"] == "partial"
    assert first["copied_block_indexes"] == [0]
    assert second["requested_block_indexes"] == [1, 2, 3, 4]
    assert second["status"] == "complete"
    complete = receiver / "bundles" / "content-pack-demo-2026.08.09" / "complete"
    assert complete.exists()
    assert complete.read_text(encoding="utf-8") == "2026-08-09T00:02:00Z\n"


def test_third_hub_can_carry_partial_blocks_to_a_later_peer(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "00000000111111112222222233333333")
    hub_a = tmp_path / "hub-a"
    hub_b = tmp_path / "hub-b"
    hub_c = tmp_path / "hub-c"
    create_bundle(
        hub_a,
        source,
        bundle_id="measurement-2026.08.09",
        kind="measurement",
        version="2026.08.09",
        block_size=8,
    )
    pull_bundle(hub_b, hub_a, "measurement-2026.08.09", max_blocks=2)

    from_b = pull_bundle(hub_c, hub_b, "measurement-2026.08.09")
    from_a = pull_bundle(hub_c, hub_a, "measurement-2026.08.09")

    assert from_b["copied_block_indexes"] == [0, 1]
    assert from_b["status"] == "partial"
    assert from_a["requested_block_indexes"] == [2, 3]
    assert from_a["status"] == "complete"


def test_corrupt_peer_block_is_rejected_without_discarding_other_blocks(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "abcdefghijklmno")
    good = tmp_path / "good"
    corrupt = tmp_path / "corrupt"
    receiver = tmp_path / "receiver"
    create_bundle(
        good, source, bundle_id="model-demo", kind="model", version="1", block_size=5
    )
    create_bundle(
        corrupt, source, bundle_id="model-demo", kind="model", version="1", block_size=5
    )
    _corrupt_block(corrupt, "model-demo", 1)

    bad_pull = pull_bundle(receiver, corrupt, "model-demo")
    good_pull = pull_bundle(receiver, good, "model-demo")

    assert bad_pull["rejected_block_indexes"] == [1]
    assert bad_pull["copied_block_indexes"] == [0, 2]
    assert bad_pull["status"] == "partial"
    assert good_pull["requested_block_indexes"] == [1]
    assert good_pull["status"] == "complete"


def test_policy_reject_happens_before_block_transfer(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "policy blocked content")
    sender = tmp_path / "hub-a"
    receiver = tmp_path / "hub-b"
    create_bundle(sender, source, bundle_id="content-pack-blocked", kind="content-pack")

    result = pull_bundle(
        receiver,
        sender,
        "content-pack-blocked",
        allowed_kinds={"measurement"},
    )

    assert result["status"] == "rejected"
    assert result["requested_block_indexes"] == []
    assert not (receiver / "bundles" / "content-pack-blocked").exists()


def test_bundle_ids_must_be_safe_directory_names(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "safe id check")

    try:
        create_bundle(tmp_path / "hub-a", source, bundle_id="../outside")
    except SyncError as exc:
        assert "unsafe bundle_id" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsafe bundle_id was accepted")

    assert not (tmp_path / "outside").exists()


def test_changed_manifest_restarts_the_partial_bundle_version(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "first version of the bundle")
    sender = tmp_path / "hub-a"
    receiver = tmp_path / "hub-b"
    create_bundle(sender, source, bundle_id="content-pack-changing", version="1", block_size=6)
    pull_bundle(receiver, sender, "content-pack-changing", max_blocks=1)
    old_manifest_sha = _bundle_json(receiver, "content-pack-changing")["manifest_sha256"]

    source.write_text("second version has different bytes", encoding="utf-8")
    create_bundle(sender, source, bundle_id="content-pack-changing", version="2", block_size=6)
    result = pull_bundle(receiver, sender, "content-pack-changing", max_blocks=1)
    new_manifest_sha = _bundle_json(receiver, "content-pack-changing")["manifest_sha256"]

    assert result["restarted"] is True
    assert result["requested_block_indexes"] == [0, 1, 2, 3, 4, 5]
    assert result["copied_block_indexes"] == [0]
    assert old_manifest_sha != new_manifest_sha


def test_catalog_records_complete_and_partial_forwardable_bundles(tmp_path):
    source = _write_payload(tmp_path / "source.txt", "catalog demo data")
    sender = tmp_path / "hub-a"
    receiver = tmp_path / "hub-b"
    bundle = create_bundle(sender, source, bundle_id="measurement-catalog", kind="measurement")
    pull_bundle(receiver, sender, "measurement-catalog", max_blocks=0)

    sender_catalog = rebuild_catalog(sender)
    receiver_catalog = rebuild_catalog(receiver)

    assert bundle["schema"] == SYNC_BUNDLE_SCHEMA
    assert sender_catalog["schema"] == SYNC_CATALOG_SCHEMA
    assert sender_catalog["bundles"][0]["status"] == "complete"
    assert receiver_catalog["bundles"][0]["status"] == "queued"


def test_wp4_data_sync_task_is_marked_done_with_artifacts():
    readme = README.read_text(encoding="utf-8")
    roadmap = ROADMAP.read_text(encoding="utf-8")
    tasks = TASKS.read_text(encoding="utf-8")
    sync = SYNC.read_text(encoding="utf-8")

    assert "- [x] WP4: Local data-tier store-and-forward sync proof" in tasks
    assert "villagewell-mesh data-pull" in tasks
    assert "make data-sync-demo" in readme
    assert "villagewell-mesh data-pull" in roadmap
    assert "No data-tier mesh prototype has been built yet" not in readme
    assert "No data-tier mesh prototype has been built yet" not in roadmap
    assert "Local Data-Tier Prototype" in sync
    assert "make data-sync-demo" in sync
