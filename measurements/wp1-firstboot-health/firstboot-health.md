# WP1 first-boot health check proof

Produced by `make firstboot-health-proof`, which runs [`scripts/hub_firstboot_health.py`](../../scripts/hub_firstboot_health.py) -- the file installed into the image as `/usr/local/sbin/enable-ai-firstboot-health` -- against a staged hub tree. No kernel was booted: the command line and the mount table are staged files, so this proves the promotion, the rollback and both writes, not that a bootloader reached them.

## Fresh flash

Scenario `fresh-flash`, verification row `Fresh flash` in `docs/OS_IMAGE.md`.

A hub flashed and booted for the first time. The state partition is empty, so there is no record to read; the check starts from the template in the root slot, finds the boot healthy, and seeds the record. This is also every ordinary boot afterwards: no candidate, nothing new for the bootloader, so the environment block is left alone.

Checks: `selected-slot` pass, `os-version-readable` pass, `root-read-only` pass, `mounted:/boot/efi` pass, `mounted:/state` pass, `mounted:/library` pass.

| Step | Slot | Status | Detail |
|---|---|---|---|
| run-health-checks | a | passed | every health check passed |
| health-check | a | passed | health check passed on the previous good slot a |
| write-slot-state | a | written | written to /state/enable-ai/slot-state.json |
| write-environment-block | a | unchanged | /boot/efi/grubenv already says this |

Exit status `0`. Active slot `a`, good slots `a`.

Environment block after: `active_slot=a` `boot_candidate=(empty)` `attempts_a=0` `attempts_b=0`.

Commands the check ran: none.

## Healthy update

Scenario `healthy-update`, verification row `Healthy update` in `docs/OS_IMAGE.md`.

The bootloader selected the staged candidate and charged one of its two attempts. Every health check passes, so userspace promotes the candidate and clears it.

Checks: `selected-slot` pass, `os-version-readable` pass, `root-read-only` pass, `mounted:/boot/efi` pass, `mounted:/state` pass, `mounted:/library` pass.

| Step | Slot | Status | Detail |
|---|---|---|---|
| run-health-checks | b | passed | every health check passed |
| health-check | b | promoted | health check passed, slot b is now active |
| write-slot-state | b | written | written to /state/enable-ai/slot-state.json |
| write-environment-block | b | written | written to /boot/efi/grubenv |

Exit status `0`. Active slot `b`, good slots `a`, `b`.

Environment block after: `active_slot=b` `boot_candidate=(empty)` `attempts_a=0` `attempts_b=0`.

Commands the check ran: `mount -o remount,rw /boot/efi`, `mount -o remount,ro /boot/efi`.

## Health failure

Scenario `health-failure`, verification row `Health failure` in `docs/OS_IMAGE.md`.

The candidate boots, but the library partition is not in the mount table. The check marks the candidate bad, keeps the previous good slot active, and reboots.

Checks: `selected-slot` pass, `os-version-readable` pass, `root-read-only` pass, `mounted:/boot/efi` pass, `mounted:/state` pass, `mounted:/library` FAIL.

| Step | Slot | Status | Detail |
|---|---|---|---|
| run-health-checks | b | failed | failed checks: mounted:/library |
| health-check | b | rolled-back | health check failed, slot b marked bad and a kept active |
| write-slot-state | a | written | written to /state/enable-ai/slot-state.json |
| write-environment-block | a | written | written to /boot/efi/grubenv |

Exit status `1`. Active slot `a`, good slots `a`.

Environment block after: `active_slot=a` `boot_candidate=(empty)` `attempts_a=0` `attempts_b=0`.

Commands the check ran: `mount -o remount,rw /boot/efi`, `mount -o remount,ro /boot/efi`, `reboot`.

## Boot failure

Scenario `boot-failure`, verification row `Boot failure` in `docs/OS_IMAGE.md`.

The candidate never reached this check, so the bootloader spent both attempts and cleared the candidate on its own. Userspace mirrors that decision into the record the bootloader cannot write.

Checks: `selected-slot` pass, `os-version-readable` pass, `root-read-only` pass, `mounted:/boot/efi` pass, `mounted:/state` pass, `mounted:/library` pass.

| Step | Slot | Status | Detail |
|---|---|---|---|
| exhaust-boot-attempts | b | rolled-back | slot b used every boot attempt without a health mark, so the bootloader returned to slot a |
| run-health-checks | a | passed | every health check passed |
| health-check | a | passed | health check passed on the previous good slot a |
| write-slot-state | a | written | written to /state/enable-ai/slot-state.json |
| write-environment-block | a | unchanged | /boot/efi/grubenv already says this |

Exit status `0`. Active slot `a`, good slots `a`.

Environment block after: `active_slot=a` `boot_candidate=(empty)` `attempts_a=0` `attempts_b=0`.

Commands the check ran: none.

## Data mount failure with no candidate

Scenario `data-mount-failure`, verification row `Failed data mounts` in `docs/OS_IMAGE.md`.

No update is staged and the library partition did not mount. There is nothing to roll back to, so the hub keeps the slot it has, fails the unit, and leaves the operator a console rather than an emergency prompt.

Checks: `selected-slot` pass, `os-version-readable` pass, `root-read-only` pass, `mounted:/boot/efi` pass, `mounted:/state` pass, `mounted:/library` FAIL.

| Step | Slot | Status | Detail |
|---|---|---|---|
| run-health-checks | a | failed | failed checks: mounted:/library |
| no-rollback-target | a | degraded | slot a is active with no candidate to roll back from |

Exit status `1`. Active slot `a`, good slots `a`.

Environment block after: `active_slot=a` `boot_candidate=(empty)` `attempts_a=0` `attempts_b=0`.

Commands the check ran: none.

