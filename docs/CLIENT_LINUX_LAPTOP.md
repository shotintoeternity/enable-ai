# Linux Laptop Client Install Notes

Status as of 9 August 2026: second concrete WP5 device class. This is a
source-checkout install path for Linux laptops and desktops. It is not a packaged `.deb`,
Flatpak or browser app yet.

The target device class is an ordinary Linux laptop that a learner, teacher or technician
already owns. This path uses the same `villagewell-client` spool described in
[`CLIENT.md`](CLIENT.md): prompts are saved locally first, then synced to the hub's
OpenAI-compatible endpoint when the hub Wi-Fi or LAN is reachable.

## Device Requirements

- Python 3.9 or newer.
- 150 MB free storage for the source checkout and client spool.
- Wi-Fi or Ethernet access to the hub.
- A copy of this repository, either cloned while online or unpacked from a USB drive.

The client does not run inference locally. A low-power laptop is fine as long as Python can
write the spool and contact the hub.

## Install

Install Python and Git using the system package manager. Debian and Ubuntu:

```sh
sudo apt-get update
sudo apt-get install -y python3 git
```

Fedora:

```sh
sudo dnf install -y python3 git
```

Arch Linux:

```sh
sudo pacman -S --needed python git
```

Fetch or unpack the repository:

```sh
git clone https://github.com/shotintoeternity/villagewell.git ~/villagewell
cd ~/villagewell
```

For offline deployments, replace the `git clone` step with an unpacked source archive from
removable media:

```sh
mkdir -p ~/villagewell
cd ~/villagewell
tar -xf /media/$USER/ENABLE_AI/enable-ai-source.tar --strip-components=1
```

Enable source-checkout mode in the current shell:

```sh
export VILLAGEWELL_HOME="$HOME/villagewell"
export PYTHONPATH="$VILLAGEWELL_HOME/tools"
alias villagewell-client='python3 -m villagewell_client.cli'
```

To keep the command available in new terminals, add those three lines to `~/.profile` or
`~/.bashrc`.

## Local Check

Queue one prompt before connecting to a hub:

```sh
villagewell-client ask \
  --spool ~/villagewell-spool \
  --request-id linux-laptop-001 \
  --created-at 2026-08-09T00:00:00Z \
  --prompt "Write a short welcome note for tomorrow's lesson"
```

Confirm that it is waiting locally:

```sh
villagewell-client status --spool ~/villagewell-spool
villagewell-client show --spool ~/villagewell-spool linux-laptop-001
```

Expected result: `status` reports one queued request, and `show` prints the waiting text.
This check does not require network access.

## Hub Sync

Join the hub Wi-Fi network or connect to the same wired LAN, then sync to the hub:

```sh
villagewell-client sync \
  --spool ~/villagewell-spool \
  --endpoint http://enable-ai-hub.local:8080
```

If local names are not available on the network, use the hub's numeric address:

```sh
villagewell-client sync \
  --spool ~/villagewell-spool \
  --endpoint http://192.168.4.1:8080
```

Run `status` and `show` again after sync:

```sh
villagewell-client status --spool ~/villagewell-spool
villagewell-client show --spool ~/villagewell-spool linux-laptop-001
```

Expected result: an answered request moves from `outbox/` to `answered/`. If the link drops,
the request stays retryable in `outbox/`; if a partial streamed answer arrived, `show`
prints that partial text.

## Field Notes

- Keep the spool under the user's home directory. Prompt text is private user data.
- On shared laptops, create one spool per user account instead of sharing one global spool.
- A desktop wrapper can call the same commands and watch the spool directories without
  changing the hub API.
- For first installs, verify local queueing before troubleshooting Wi-Fi or hub discovery.
