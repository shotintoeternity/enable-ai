# LoRa Text-Tier Proof of Concept

Status as of 8 August 2026: implemented local proof of concept. This has not crossed real
LoRa hardware yet.

The first WP4 implementation slice is `villagewell-mesh`. It proves the text-tier queue
contract from [`SYNC.md`](SYNC.md) with local files:

- outbound messages are written to `outbox/messages.jsonl` as `queued`,
- messages become `sent-to-mesh` only after a radio handoff command writes them to a JSONL
  adapter file,
- expired messages are not handed to the radio,
- received messages are written to `inbox/messages.jsonl` and duplicate `message_id` values
  are ignored,
- payloads are capped at 180 UTF-8 bytes so this path cannot become bulk content sync.

The JSONL adapter is not pretending to be a radio. It is the boundary where the next slice
plugs in a Meshtastic USB, serial, Bluetooth, or TCP transport. Keeping that boundary as a
plain file makes the queue behaviour testable on any development machine.

## Envelope

Queued and handed-off messages use the same short text envelope as the WP4 sync design:

```json
{
  "schema": "enable-ai/mesh-message/1",
  "message_id": "hub-a-000001",
  "from": "hub-a",
  "to": "client-1",
  "created_at": "2026-08-08T00:00:00Z",
  "expires_at": "2026-08-15T00:00:00Z",
  "kind": "chat",
  "body": "Bring workbook 2 tomorrow"
}
```

Allowed `kind` values are `chat`, `receipt`, `beacon`, and `bundle-hint`. A `bundle-hint`
can advertise that a hub has a bundle id, but the bundle bytes still move only on the data
tier or by USB.

## Demo

Run the local handoff demo:

```sh
make lora-text-demo
```

The target creates `.demo/lora-text/`, queues one outbound message, hands it to
`.demo/lora-text/radio.jsonl`, receives it into a second spool, and prints queue status on
both sides.

The individual commands are:

```sh
villagewell-mesh lora-enqueue \
  --spool .demo/lora-text/hub-a \
  --from hub-a \
  --to client-1 \
  --message-id hub-a-000001 \
  --created-at 2026-08-08T00:00:00Z \
  --body "Bring workbook 2 tomorrow"

villagewell-mesh lora-handoff \
  --spool .demo/lora-text/hub-a \
  --radio-out .demo/lora-text/radio.jsonl \
  --radio-id jsonl-radio \
  --now 2026-08-08T00:01:00Z

villagewell-mesh lora-receive \
  --spool .demo/lora-text/client-1 \
  --radio-in .demo/lora-text/radio.jsonl \
  --received-at 2026-08-08T00:02:00Z
```

## Next Hardware Step

Replace the JSONL radio adapter with a Meshtastic transport that reads the same validated
envelopes and reports whether the device accepted the send. A message should count as
`sent-to-mesh` only after that adapter returns success. Delivery receipts can then call
`villagewell-mesh lora-ack` to mark the original outbound record as acknowledged.

Print the field runbook and evidence paths with:

```sh
make mesh-hardware-capture-plan SCENARIO=lora-text
```

For a field run that should count as real-radio evidence, save the plan as JSON before the
run and validate the captured files after the Meshtastic transfer:

```sh
python3 scripts/mesh_hardware_capture_plan.py lora-text --json \
  > measurements/wp4-lora-real-radio/plan.json
make mesh-hardware-capture-validate PLAN=measurements/wp4-lora-real-radio/plan.json
```

The validator requires the saved sender and receiver spools, the radio input and output JSONL
files, and the command logs listed in the plan. It rejects captures that still identify the
handoff as the local `jsonl-radio` adapter.
