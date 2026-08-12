# Working on this repository

## Nothing heavy runs on the local machine

**Downloads, corpus builds, index builds and long-running servers run on a VM, never on the
development Mac.** The working directory being local is not permission to compute in it.

This is a rule because it was broken. On 11 August 2026 a Project Gutenberg fetch put 7.4 GB of
text and ~7 GB of packs and indexes into `.build/` on the Mac, whose disk was already 87% full.
It took the machine to 993 MB free and a SQLite index build failed with *"database or disk is
full"*. All of it had to be deleted.

Before starting any fetch or build, decide where it runs and check the destination has room.
For the Gutenberg corpus that is the text plus roughly **1.75×** for normalised text and index.

**Colima is not the answer.** The local Colima VM runs Docker and the Python 3.9 CI checks, and
that is all it is for. Its disk image lives on the Mac's filesystem, so writing a corpus
"inside the VM" still fills the Mac's disk.

What may run locally: `make test`, `make lint`, the external-origin check, and the small
fixture demos. Everything else goes to the VM.

## The VM

Provision one for the work, keep the storage, terminate the instance when the work is done.
The design is deliberate: an EBS volume that outlives the instance means the library survives
while the compute bill does not.

See `TASKS.md` under *Blocked on a machine to build on* for the current state and the exact
steps. The AWS CLI on the development Mac has working credentials, so instances and volumes can
be inspected freely — but **provisioning costs money and is the owner's call**, not something to
do unasked.

Two existing `t4g.nano` instances (`i-08106835cc5495abc`, `i-06149a1a52a126f0c`) are too small:
0.5 GiB RAM and 8 GiB root volumes, and their `zztmmo-test-key` private key is not on the Mac.

## What this project values

The rest of the ground rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md). The one that shapes
most decisions here: **nothing gets claimed that has not been measured**, and a measurement
names the machine it was taken on and whether the hardware was real or a fixture. Docs record
decisions and their reasoning, not just descriptions. A guard that refuses to build something
wrong is preferred to a comment asking people to be careful.

Before a pull request:

```sh
make lint
make test
```
