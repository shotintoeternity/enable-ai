# WP5 Asking the library a question, over the whole archive

Run on 12 August 2026 on the build machine described in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md): `m7g.xlarge`, 4 vCPU aarch64
(Graviton3), 16 GiB, Debian 12, Python 3.11, corpus and index on the 200 GB gp3 volume at
`/library`. Real hardware, not a fixture — but **CPU-only**, and that is the number that
matters most here.

The interface served `/library` directly: the whole Project Gutenberg pack, 59,585 titles
behind the 16.96 GB version-3 index, with `llama-server` on loopback holding
`Qwen3-4B-Q4_K_M` (2.5 GB, `-c 4096 -ngl 0 --no-webui`).

**No hub has a Graviton3 in it.** `docs/HARDWARE.md` designs Hub A around a machine with an
accelerator; this measurement was taken on four general-purpose CPU cores because that is the
machine the corpus is on. Treat the generation figures as the slow end of the range, not as
what a hub does.

## The finding that shaped the page

| | |
|---|---:|
| Find the passages | **0.022 s** |
| Write a paragraph about them | **62.6 s** |

Three and a half thousand times. That is not a ratio you design one page around, and it is why
asking does not wait for the answer.

Where the 62.6 s went, from `llama-server`:

| | | |
|---|---:|---:|
| Prompt eval | 707 tokens | 28.3 s (24.98 tok/s) |
| Generation | 431 tokens | 34.3 s (12.57 tok/s) |

**Nearly half the wall clock is spent reading the citations into the model before a word comes
back.** That is worth knowing before anyone tries to make this faster by picking a smaller
model: at three citations of about 120 tokens each plus the system prompt, the prompt is fixed
cost paid before the first token, and it scales with how many passages the answer is grounded
in. Fewer citations is a cheaper answer and a worse-sourced one.

## What the reader actually waits for

Measured against the running interface on loopback, whole archive, model attached:

| Request | Time | What the reader has |
|---|---:|---|
| Front page, first request | 0.501 s | The question box (reads the 105 MB manifest once) |
| **Ask a question** | **0.030 s** | **The question, and three passages with their books** |
| The waiting page reloading itself | 0.002 s | The same, plus "this takes about a minute" |
| The answer arriving | 62.6 s after asking | The paragraph, with `[C1]`-style citations |
| Opening a citation | 0.517 s | *Soap-Making Manual*, 537 kB, at lines 4345–4354 |

The reload costing 2 ms is what makes the design affordable: the page asks for itself every
four seconds while it waits, and the hub answers each of those from a record it already has
rather than searching again.

## The question that was asked

*how is soap made from ash and fat*

Retrieval planned it to `AND soap ash fat`, dropping `made` — which is in 9.58% of the
archive's chunks — and returned:

| | Title | Lines |
|---|---|---|
| C1 | Soap-Making Manual, Edgar George Thomssen | 4345–4354 |
| C2 | Soap-Making Manual, Edgar George Thomssen | 1173–1185 |
| C3 | A system of pyrotechny, James Cutbush | 9784–9794 |

The model's answer cited `[C1]` and `[C3]` in the body, and every citation on the page opens
the book at those lines — checked, not assumed: the C1 link returns 200 and the reading view
marks two blocks as cited.

## What this does not show

- **A phone.** Every number here is loopback on the machine itself. Nobody has opened this page
  on a phone, which is still the open clause on the interface task.
- **Two readers at once.** One question was asked at a time. `llama-server` was given one slot;
  what a second reader gets while the first is being answered is not measured.
- **A hub.** CPU-only on server-class cores. A Pi 5 is slower per core; a hub with the
  accelerator `docs/HARDWARE.md` designs for should be substantially faster. Neither is
  measured, so neither is claimed.
- **A long answer.** 431 tokens against the 512-token cap for quick mode. An answer that hits
  the cap costs proportionally more.

## Serving the same thing over HTTPS

Added 12 August 2026, same machine, same archive, same model. The certificate is the
self-signed pair in `tests/fixtures/tls-test-only/`, for a name in a reserved TLD: it proves
the serving path and nothing else. **No Let's Encrypt certificate has been issued or served
yet** — that needs a domain, and the DNS-01 route in
[`docs/WEB_INTERFACE.md`](../../docs/WEB_INTERFACE.md#serving-over-https) is a design until one
has been through it.

| | |
|---|---|
| TLS version negotiated | **TLS 1.3** (`TLS_AES_256_GCM_SHA384`) |
| TLS 1.1 | refused |
| HTTPS front page | 200 in 0.556 s |
| **HTTPS question, whole archive** | **200 in 0.056 s** |
| HTTP front page, with a certificate present | 200 |
| `/generate_204` over HTTP, with a certificate present | **204, unredirected** |

The last row is the one worth keeping. A hub that redirected HTTP to HTTPS would break the
captive-portal probe, and the page would stop opening by itself when a reader joins the
network — trading a working front door for a padlock. Both listeners serve the same
`HubInterface`, so a question asked over one is the same question over the other rather than a
second generation.

Run in the container as well, from the image in [`docker/`](../../docker/), with the library
mounted read-only: HTTPS front page 200, a question answered over HTTPS in 0.77 s citing
*The Sea: Its Stirring Story of Adventure, Peril, & Heroism* and
*The great probability of a North West Passage*.
