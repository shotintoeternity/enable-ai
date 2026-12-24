# Offline-First Client Shell

Status as of 9 August 2026: implemented local proof of concept. This is not a polished
Android, Kobo, Kindle or browser application yet.

The browser half is now a separate document. [`WEB_INTERFACE.md`](WEB_INTERFACE.md) covers
the pages a hub serves to a phone on its own network, and what the hub answers when that
phone asks whether it can reach the internet. This document covers the shell that installable
device clients wrap; the two share the hub's API and nothing else.

The first WP5 client slice is `villagewell-client`. It proves the client-side contract around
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
villagewell-client ask \
  --spool .demo/client-shell \
  --request-id req-001 \
  --created-at 2026-08-09T00:00:00Z \
  --prompt "Translate 'good morning' into Spanish"

villagewell-client status --spool .demo/client-shell

villagewell-client show --spool .demo/client-shell req-001
```

To send queued work to a hub:

```sh
villagewell-client sync \
  --spool .demo/client-shell \
  --endpoint http://enable-ai-hub.local:8080
```

The endpoint must expose OpenAI-compatible chat completions. The client requests streaming by
default so slow links can update one answer record incrementally, but it only redraws the
saved text rather than treating every token as a UI event. That is the e-ink-friendly part of
this first shell: network churn and display churn are separated.

## Device Install Notes

The first concrete device class is a standard Android phone or Android e-ink reader running
Termux. The install notes are in
[`CLIENT_ANDROID_TERMUX.md`](CLIENT_ANDROID_TERMUX.md). They cover source-checkout setup,
local offline queue verification, and hub sync over Wi-Fi.

The second concrete device class is a Linux laptop or desktop. The install notes are in
[`CLIENT_LINUX_LAPTOP.md`](CLIENT_LINUX_LAPTOP.md). They cover source-checkout setup,
local offline queue verification, and hub sync by local name or numeric address.

## Next Device Steps

Wrap the same spool in the remaining installable client:

- a jailbroken Kobo or Kindle launcher,

The wrapper should use `villagewell-client status` for low-refresh queue state, call
`villagewell-client sync` opportunistically when Wi-Fi is present, and show `partial_answer`
when a stream fails after producing useful text.
