# Request Modes

The first runtime admission slice makes the user's latency/quality trade explicit before a
generation starts. It does not run a model server. It takes the boot-time backend selection,
combines it with live memory and queue pressure, and returns a decision a client can show:
admitted, downgraded, or rejected.

Schema:

```
enable-ai/request-admission/1
```

## Modes

| Mode | Public alias | Thinking | Token cap | Admission intent |
|---|---|---:|---:|---|
| Quick | `qwen3-4b-quick` | off | 512 | Keep ordinary turns responsive |
| Think | `qwen3-4b-think` | on | 1024 | Allow harder work when the queue is reasonable |
| Deep Think | `qwen3-4b-deep-think` | on | 2048 | Only admit when the hub is idle and has extra headroom |

Aliases are stable API names. They map to the same installed GGUF tier with different request
settings. For example, `qwen3-4b-quick`, `qwen3-4b-think`, and `qwen3-4b-deep-think` all map
to the `qwen3-4b-q4_k_m` tier.

Quick mode adds:

```
{"chat_template_kwargs": {"enable_thinking": false}}
```

Think and Deep Think omit that override, leaving Qwen3 thinking enabled.

## Admission Inputs

The admission command can derive the boot-time selection from a probe fixture:

```
villagewell-runtime admit --from tests/fixtures/hub_b_p40.json \
  --mode deep-think \
  --available-gib 24 \
  --queued-cost 0
```

Or it can consume a saved selection document from:

```
villagewell-detect --from tests/fixtures/hub_b_p40.json --json
```

The runtime state currently needs:

- available memory in the selected pool, either VRAM or system RAM,
- queued work cost,
- seconds per queue-cost unit, defaulting to six seconds.

Run the repeatable demo:

```
make request-admission-demo
```

## Policy

The policy tries the requested mode first, then less expensive modes. For each mode it tries
the selected model tier, then smaller installed tiers. This is the same memory rule described
in the architecture: if the selected model floor is not currently available, try a smaller
installed model; if none fits, reject before the hub swaps.

Deep Think requires an extra 1 GiB of memory headroom and a nearly empty queue. This is a
deliberate product rule, not a benchmark claim: Deep Think is allowed to be slow, but it is
not allowed to make normal Quick turns unusable for everyone else.

The client-facing feedback string is intentionally plain:

- accepted as requested,
- accepted with a smaller model,
- accepted as a cheaper mode,
- rejected because the hub is short on memory,
- rejected because the queue is too long.

Those strings are not the final UI copy. They are the runtime contract the UI can translate
into e-ink-friendly status text.

