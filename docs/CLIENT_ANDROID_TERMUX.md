# Android Termux Client Install Notes

Status as of 9 August 2026: first concrete WP5 device class. This is a source-checkout
install path for Android phones and Android e-ink readers. It is not a signed APK, and it
does not yet provide a touch-native reading interface.

The target device class is a standard Android phone or Android e-ink reader running Termux,
with no root access. This path is deliberately plain: it uses the same `villagewell-client`
spool described in [`CLIENT.md`](CLIENT.md), keeps prompts on local storage first, and syncs
to a hub only when Wi-Fi is available.

Use the current Termux app from F-Droid or GitHub releases. Do not use the old Google Play
build; the Termux project deprecated those builds and no longer supports them.

## Device Requirements

- Android 10 or newer.
- 250 MB free storage for Termux, Python, the source checkout and the client spool.
- Wi-Fi access to the hub, or a way to type the hub's local IP address.
- A copy of this repository, either cloned while online or unpacked from a USB/SD-card
  transfer prepared by a technician.

The client does not run inference locally. Older phones are acceptable as long as Termux and
Python run reliably.

## Install

Install Termux, open it once, then run:

```sh
pkg update
pkg install python git
```

Fetch or unpack the repository:

```sh
git clone https://github.com/shotintoeternity/villagewell.git ~/villagewell
cd ~/villagewell
```

For offline deployments, replace the `git clone` step with an unpacked source archive:

```sh
mkdir -p ~/villagewell
cd ~/villagewell
tar -xf /sdcard/Download/enable-ai-source.tar --strip-components=1
```

Enable source-checkout mode by adding a small wrapper to the Termux shell profile:

```sh
cat >> ~/.profile <<'EOF'
export VILLAGEWELL_HOME="$HOME/villagewell"
export PYTHONPATH="$VILLAGEWELL_HOME/tools"
alias villagewell-client='python -m villagewell_client.cli'
EOF
. ~/.profile
```

This avoids a packaging step on the device. The client has no runtime Python dependencies
outside the standard library.

## Local Check

Queue one prompt before connecting to a hub:

```sh
villagewell-client ask \
  --spool ~/villagewell-spool \
  --request-id android-termux-001 \
  --created-at 2026-08-09T00:00:00Z \
  --prompt "Write a one sentence greeting for a new class"
```

Confirm that it is waiting locally:

```sh
villagewell-client status --spool ~/villagewell-spool
villagewell-client show --spool ~/villagewell-spool android-termux-001
```

Expected result: `status` reports one queued request, and `show` prints the waiting text. This
part works with the phone offline.

## Hub Sync

Join the hub Wi-Fi network and sync to the hub's OpenAI-compatible endpoint:

```sh
villagewell-client sync \
  --spool ~/villagewell-spool \
  --endpoint http://192.168.4.1:8080
```

Use the hub's actual local IP address if it is not `192.168.4.1`. Prefer the numeric address
for the first install; local names such as `enable-ai-hub.local` depend on Android and router
multicast behaviour.

Run `status` again after sync:

```sh
villagewell-client status --spool ~/villagewell-spool
villagewell-client show --spool ~/villagewell-spool android-termux-001
```

Expected result: an answered request moves from `outbox/` to `answered/`. If the link drops,
the request stays retryable in `outbox/`; if a partial streamed answer arrived, `show` prints
that partial text.

## Field Notes

- Keep the spool under `~/villagewell-spool`, not shared Android storage, unless a deployment
  has a separate backup policy. The prompt text is private user data.
- Disable Android battery optimization for Termux only if the site runs a scheduled sync loop.
  Manual queueing and manual sync do not need background execution.
- Android e-ink devices should render answers from the saved spool record rather than from
  token-by-token stream events. The CLI already stores one low-churn answer record for that
  purpose.
- A future APK can wrap the same spool format and commands without changing the hub API.

## Upstream References

- Termux project site: <https://termux.dev/>
- Termux Android app installation notes: <https://github.com/termux/termux-app#installation>
