# Offline-First Client Shell

Status as of 9 August 2026: implemented local proof of concept. This is not a polished
Android, Kobo, Kindle or browser application yet.

The first WP5 client slice is `enable-ai-client`. It proves the client-side contract around
the hub's OpenAI-compatible endpoint:

- prompts are written to a local filesystem spool before the client contacts the hub,
- failed sends remain in `outbox/` and can be retried when the link returns,
- answered requests move to `answered/`,
- streamed OpenAI-compatible responses are accumulated into one low-churn answer record,
- if a stream drops mid-response, the partial answer is kept for display and the request
  remains retryable.

The shell deliberately avoids runtime dependencies. It is a small, portable layer that later
device-specific clients can wrap without changing the hub API.

## Spool Layout

Each client has a local spool:

```text
client-spool/
  outbox/
    req-001.json
  answered/
    req-000.json
```

Queued request records use:

```json
{
  "schema": "enable-ai/client-request/1",
  "request_id": "req-001",
  "conversation_id": "default",
  "status": "queued",
  "attempts": 0,
  "partial_answer": "",
  "request": {
    "model": "qwen3-4b-quick",
    "messages": [{"role": "user", "content": "Translate this sentence"}],
    "max_tokens": 512,
    "stream": true,
    "chat_template_kwargs": {"enable_thinking": false}
  }
}
```

The `request` object is the body sent to:

```text
/v1/chat/completions
```

That keeps the hub side compatible with existing OpenAI-style servers while the first-party
client keeps offline state locally.

## Demo

Run the local queue demo:

```sh
make client-shell-demo
```

The target creates `.demo/client-shell/`, queues one request, prints local status, and shows
the waiting text. It does not require a hub.

The individual commands are:

```sh
enable-ai-client ask \
  --spool .demo/client-shell \
  --request-id req-001 \
  --created-at 2026-08-09T00:00:00Z \
  --prompt "Translate 'good morning' into Spanish"

enable-ai-client status --spool .demo/client-shell

enable-ai-client show --spool .demo/client-shell req-001
```

To send queued work to a hub:

```sh
enable-ai-client sync \
  --spool .demo/client-shell \
  --endpoint http://enable-ai-hub.local:8080
```

The endpoint must expose OpenAI-compatible chat completions. The client requests streaming by
default so slow links can update one answer record incrementally, but it only redraws the
saved text rather than treating every token as a UI event. That is the e-ink-friendly part of
this first shell: network churn and display churn are separated.

## Next Device Step

Wrap the same spool in three installable clients:

- an Android e-ink reader shell using the local filesystem spool,
- a jailbroken Kobo or Kindle launcher,
- a phone or laptop browser/desktop wrapper.

Each wrapper should use `enable-ai-client status` for low-refresh queue state, call
`enable-ai-client sync` opportunistically when Wi-Fi is present, and show `partial_answer`
when a stream fails after producing useful text.
