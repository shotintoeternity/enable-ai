# WP1/WP3 corpus build machine: provisioning record

Run on 11–12 August 2026 (UTC) from the development Mac with
[`scripts/aws_build_machine.sh`](../../scripts/aws_build_machine.sh), account `891377233647`,
region `us-east-1`. The sizing and the reasoning behind it are in
[`docs/BUILD_MACHINE.md`](../../docs/BUILD_MACHINE.md).

## What exists now

| | |
|---|---|
| Volume | `vol-0e6ef9e4df05d279e` — 200 GB gp3, `us-east-1a`, tagged `Name=enable-ai-library` |
| Filesystem | ext4, label `enable-ai-lib`, `-m 0` (no reserved blocks: 5% of 200 GB is 10 GB of library nobody could use) |
| Usable | 196 GB, measured with `df` on the mounted volume |
| Instances | none. Two were created during this run and both were terminated. |
| Key pair | `enable-ai-builder`; private key at `~/.ssh/enable-ai-builder.pem` on the development Mac, not in the repository |
| Security group | `enable-ai-builder-ssh`, port 22 from one address |

## The test suite on the machine

`make test` on `i-098d35f8159a79b8a`, from the working tree pushed over rsync rather than a
clone, so what ran is what was about to be built:

```
396 passed in 1.99s
Linux 6.1.0-52-cloud-arm64 aarch64
Python 3.11.2
4 vCPU, 15 GiB total memory
/dev/nvme1n1    196G  106M  196G   1% /library
```

Python 3.11 on the builder against 3.9 in the local Colima CI check and 3.14.6 in the
development Mac's virtualenv, which is the spread the suite is expected to pass across.

## The volume outliving the instance, proved rather than asserted

The `DeleteOnTermination=false` flag is set on the attachment, but a flag is a claim. What was
measured:

| Step | Result |
|---|---|
| Write `/library/survives-the-instance.txt` on `i-098d35f8159a79b8a` | sha256 `5ab7f8651e02559bec97285be4857bd58d6ce7966d6c2617c2771e8c8bafa738` |
| `terminate` | instance gone; volume reported `available`, 200 GB, `us-east-1a` |
| `launch` a second instance | `i-04a66df8aa42f89b7`, volume attached |
| `prepare` on the second instance | **did not reformat** — reported `filesystem already present: ext4, label enable-ai-lib` |
| Read the marker back | same bytes, sha256 `5ab7f865…8afa738`, and the 106 MB checkout still present |
| `terminate` again | volume `available`, contents intact |

The marker names the instance that wrote it (`i-098d35f8159a79b8a`) and was read on a different
one (`i-04a66df8aa42f89b7`), so the two instances in that table are not the same machine
restarted.

## Cost

From the AWS pricing API on the day, `us-east-1`:

| | |
|---|---:|
| gp3 provisioned storage | USD 0.08 / GB-month |
| 200 GB, standing | USD 16.00 / month |
| `m7g.xlarge` | USD 0.1632 / hour |
| This provisioning run: two instances, about 40 minutes total | under USD 0.15 |

## What this does not prove

No corpus has been fetched onto this volume. The machine exists, mounts its storage, runs the
suite and keeps its disk across a termination; the full-archive fetch is the next row and has
not been run.
