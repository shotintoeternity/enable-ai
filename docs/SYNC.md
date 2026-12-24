# Store-and-Forward Sync

Status as of 9 August 2026: sync design for WP4 plus local filesystem proofs for the LoRa
text tier in [`LORA_TEXT.md`](LORA_TEXT.md) and the data-tier bundle exchange in
`villagewell-mesh data-pull`. No sync has crossed real mesh hardware yet.

WP4 has two network tiers with very different jobs. The data tier moves content packs, OS
update bundles, model files, indexes, and measurements when two hubs can see each other over
802.11s/batman-adv or another local IP link. The LoRa tier moves short text messages and small
control hints only. A library sync must never depend on LoRa bandwidth.

## Goals

- Resume a large content or update transfer after a link drops.
- Let any hub carry useful chunks onward when it later meets a different hub.
- Keep every received byte tied to a manifest hash before it becomes installable content.
- Prefer boring local files over a database that is hard to repair in the field.
- Keep message routing and content sync behind one operator-facing status model: queued,
  exchanging, complete, expired, rejected.

## Non-goals

- Global consensus between hubs.
- Real-time chat delivery guarantees.
- Bulk data over LoRa.
- Trusting arbitrary nearby hubs. All installable artifacts still need the same signatures and
  hashes required when they arrive by USB.

## Transport Tiers

| Tier | Link | Sync role |
|---|---|---|
| Text | Meshtastic over LoRa, attached by USB, serial, Bluetooth, or TCP | Short user messages, delivery receipts, hub beacons, and "I have bundle X" hints |
| Data | 802.11s/batman-adv exposing local IP over `bat0` | Catalog exchange, block transfer, content-pack sync, model sync, update-bundle sync |
| Sneakernet | USB update/content media | Same bundle format and verification path as network sync |

The data tier treats batman-adv as a local Ethernet-like link. Store-and-forward lives above
that link because batman-adv can route frames while the mesh exists, but it does not by itself
make a file transfer survive a week of disconnected peers.

## Object Model

Every transferable item is a bundle with a stable id, signed or hashed metadata, and a list of
content-addressed blocks:

```json
{
  "schema": "enable-ai/sync-bundle/1",
  "bundle_id": "content-pack-demo-public-domain-2026.08.07",
  "kind": "content-pack",
  "version": "2026.08.07",
  "size_bytes": 734003200,
  "priority": "normal",
  "expires_at": "2026-11-07T00:00:00Z",
  "manifest_path": "manifest.json",
  "manifest_sha256": "64 lowercase hex characters",
  "blocks": [
    {
      "index": 0,
      "path": "blocks/00/0123abcd...",
      "offset": 0,
      "size": 1048576,
      "sha256": "64 lowercase hex characters"
    }
  ]
}
```

Kinds:

- `content-pack`: a complete content pack directory plus its manifest.
- `content-index`: a derived index for a content pack; safe to discard and rebuild.
- `model`: a GGUF model file plus model metadata and licence record.
- `os-update`: an OS update bundle as defined in [`UPDATE_BUNDLES.md`](UPDATE_BUNDLES.md).
- `measurement`: small benchmark or health artifacts.
- `message-batch`: user text messages too large or too delayed for direct LoRa delivery.

Blocks default to 1 MiB on the data tier. A later implementation may choose larger blocks for
large model files, but every block must be independently hashed so the receiver can keep good
blocks after a failed transfer and request only what is missing.

## Local Spool

The hub keeps one append-friendly spool under the mutable `library` partition:

```text
/var/lib/enable-ai/sync/
  catalog.json
  bundles/
    <bundle-id>/
      bundle.json
      manifest.json
      blocks/
      complete
  inbox/
    messages.jsonl
  outbox/
    messages.jsonl
  peers/
    <peer-id>.json
```

`catalog.json` is the local advertisement. It lists complete bundles, partial bundles worth
forwarding, free-space limits, and queue pressure. `complete` is created only after every
block hash and the bundle manifest hash have been verified.

The spool is intentionally filesystem-first:

- If `catalog.json` is corrupt, rebuild it by scanning `bundles/*/bundle.json`.
- If a block is corrupt, delete that block and leave the rest of the partial bundle.
- If disk space is low, delete expired partial bundles before complete installable bundles.
- If an OS update was synced, hand it to the same validator used for USB updates before it can
  become a boot candidate.

## Peer Exchange

When a peer appears on the data tier, both hubs run this exchange:

1. Exchange `catalog.json` plus local hub id, software version, and available bytes.
2. Compare bundle ids, versions, priorities, and block hashes.
3. Select wanted bundles by local deployment policy.
4. Request missing block indexes.
5. Verify each received block by SHA-256 before it is advertised onward.
6. Mark the bundle `complete` only after all blocks and the manifest hash pass.
7. For `content-pack` and `os-update`, run the existing content-pack or update-bundle
   validation before making the bundle visible to services.

Transfers are pull-based. A hub asks for the blocks it wants instead of accepting whatever a
peer pushes. That keeps a malicious or misconfigured peer from filling the disk with unwanted
content.

## Resume Rules

A transfer resumes rather than restarts when:

- the receiver still has the same `bundle_id` and `manifest_sha256`,
- at least one block hash matches the advertised bundle,
- the bundle has not expired,
- local policy still allows that bundle kind and jurisdiction,
- enough disk remains for the missing blocks plus a safety reserve.

The receiver requests only missing or corrupt blocks. If the sender disappears, the partial
bundle stays in the spool and can be completed by any later peer advertising the same block
hashes.

The receiver restarts from zero when the `manifest_sha256` changes for the same `bundle_id`.
That is a new bundle version, not a continuation.

## LoRa Text Queue

LoRa carries text envelopes, not library data:

```json
{
  "schema": "enable-ai/mesh-message/1",
  "message_id": "site-a-000001",
  "from": "hub-a",
  "to": "client-or-hub-id",
  "created_at": "2026-08-07T00:00:00Z",
  "expires_at": "2026-08-14T00:00:00Z",
  "kind": "chat",
  "body": "short UTF-8 text"
}
```

Messages are stored in `outbox/messages.jsonl` until they are acknowledged or expire.
Received messages are stored in `inbox/messages.jsonl` before being shown to a client. LoRa
delivery receipts are best-effort; the UI must show "queued" and "sent to mesh" separately
from "read".

## Conflict Rules

Content and model sync is mostly immutable. Conflicts are handled by policy rather than merge:

- Content packs are versioned by manifest. A newer allowed version supersedes an older one,
  but the old pack stays readable until the new index is built.
- OS updates are versioned by bundle id and still go through A/B update validation.
- Model files are addressed by hash and licence record. A hub may keep more than one model
  tier if space allows.
- Messages are append-only. Duplicate `message_id` values are ignored after the first valid
  receipt.
- Local partner policy wins over peer advertisement. A hub must not import a disallowed pack
  just because a neighbor has it.

## Operator Status

The local admin page and CLI should report the same small set of states:

| State | Meaning |
|---|---|
| `queued` | Wanted locally, no peer currently reachable |
| `exchanging` | At least one peer is providing missing blocks |
| `partial` | Some verified blocks are stored and can be forwarded |
| `complete` | All hashes passed; bundle is ready for validation or use |
| `rejected` | Hash, signature, policy, space, or schema check failed |
| `expired` | Partial bundle aged out before completion |

## Local Data-Tier Prototype

The first data-tier implementation slice is local and transport-free. `villagewell-mesh` can
create a complete bundle from one file, split it into content-addressed SHA-256 blocks, pull
missing blocks from a peer spool, reject corrupt peer blocks, and rebuild `catalog.json` by
scanning the filesystem.

Run the local interrupted-transfer demo:

```sh
make data-sync-demo
```

The target creates `.demo/data-sync/`, builds one `content-pack` bundle on `hub-a`, pulls only
one block into `hub-b` to simulate a dropped link, then reconnects and pulls only the remaining
blocks:

```sh
villagewell-mesh data-bundle-create \
  --spool .demo/data-sync/hub-a \
  --source .demo/data-sync/source/demo.txt \
  --bundle-id content-pack-demo-2026.08.09 \
  --kind content-pack \
  --version 2026.08.09 \
  --block-size 16

villagewell-mesh data-pull \
  --spool .demo/data-sync/hub-b \
  --peer-spool .demo/data-sync/hub-a \
  --bundle-id content-pack-demo-2026.08.09 \
  --max-blocks 1

villagewell-mesh data-pull \
  --spool .demo/data-sync/hub-b \
  --peer-spool .demo/data-sync/hub-a \
  --bundle-id content-pack-demo-2026.08.09
```

The automated harness covers the first five data-tier verification cases below: interrupted
content pack, third-hub carry, corrupt block, changed manifest, and policy reject. It does not
yet install completed bundles or exercise `bat0`; those remain hardware and integration work.

## Verification Plan

The first implementation slice is not complete until an automated harness can run two local
hub spools through these cases:

| Test | Expected result |
|---|---|
| Interrupted content pack | Receiver keeps verified blocks, reconnects, and requests only missing blocks |
| Third-hub carry | Hub B receives partial blocks from A, later gives those blocks to C |
| Corrupt block | Receiver rejects only the bad block and keeps other verified blocks |
| Changed manifest | Receiver treats the new manifest hash as a new version |
| Policy reject | Receiver refuses a disallowed content pack before block transfer |
| OS update handoff | Completed `os-update` bundle is passed to `scripts/validate_update_bundle.py` before install |
| LoRa message queue | Text envelope remains queued while offline and is marked sent only after radio handoff |

The roadmap's WP4 done criterion adds real hardware: two hubs must sync a library over a
deliberately intermittent data link, and one message must cross the LoRa tier to a client
with no Wi-Fi. This document and the local filesystem harness are only the design and local
prototype for that hardware run.

The hardware capture runbooks are generated by:

```sh
make mesh-hardware-capture-plan SCENARIO=lora-text
make mesh-hardware-capture-plan SCENARIO=data-sync
```

Those plans keep the repository-owned commands, spools, logs and success criteria fixed while
leaving the adapter-specific Meshtastic and data-link setup outside the proof harness.
For a run that should count as WP4 field evidence, save the same plan as JSON and validate the
captured files after the run:

```sh
python3 scripts/mesh_hardware_capture_plan.py lora-text --json \
  > measurements/wp4-lora-real-radio/plan.json
make mesh-hardware-capture-validate PLAN=measurements/wp4-lora-real-radio/plan.json

python3 scripts/mesh_hardware_capture_plan.py data-sync --json \
  > measurements/wp4-data-interrupted-link/plan.json
make mesh-hardware-capture-validate PLAN=measurements/wp4-data-interrupted-link/plan.json
```

`scripts/validate_mesh_hardware_capture.py` requires every evidence file listed by the plan.
For LoRa it checks that the planned message id is handed to a non-JSONL radio id, appears in
the captured receiver radio file, and lands in the receiver inbox. For data sync it checks
that the first pull stops before completion, the resumed pull does not re-request blocks that
were already copied, and the receiver catalog marks the bundle complete.

The local LoRa queue proof is implemented as `villagewell-mesh`: it queues short text
envelopes, writes them to a radio-adapter JSONL file only during explicit handoff, receives
the same envelopes into an inbox spool, and rejects oversized payloads before they can be
mistaken for bulk sync.

The local data-tier proof is also implemented as `villagewell-mesh`: it writes
`enable-ai/sync-bundle/1` metadata, stores blocks by SHA-256 path, keeps partial bundles
forwardable, and marks a bundle complete only after every block and the manifest hash pass.

## References Checked

- Meshtastic Python CLI:
  <https://meshtastic.org/docs/software/python/cli/>
- Meshtastic port-number guidance:
  <https://meshtastic.org/docs/development/firmware/portnum/>
- Linux kernel batman-adv documentation:
  <https://docs.kernel.org/networking/batman-adv.html>
- Syncthing Block Exchange Protocol, used as a reference pattern rather than a selected
  dependency:
  <https://docs.syncthing.net/specs/bep-v1.html>
