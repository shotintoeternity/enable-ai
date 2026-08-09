# WP1 A/B rollback simulation: Healthy update

Scenario `healthy-update`, verification row `Healthy update` in `docs/OS_IMAGE.md`.

The candidate slot boots and passes its first health check.

This is a slot state-machine transcript. No kernel was started and no image was written.

| Step | Slot | Status | Detail |
|---|---|---|---|
| stage-candidate | b | installed-waiting-for-reboot | update enable-ai-hub-os-2026.08.09-local-usb-proof installed into slot b with 2 boot attempts |
| select-slot | b | selected | bootloader starts the candidate slot b |
| health-check | b | promoted | health check passed, slot b is now active |

Final status: `promoted`. Active slot: `b`. Good slots: `a`, `b`.

# WP1 A/B rollback simulation: Health failure

Scenario `health-failure`, verification row `Health failure` in `docs/OS_IMAGE.md`.

The candidate slot boots but fails its first health check, so userspace marks it bad and the next boot returns to the previous good slot.

This is a slot state-machine transcript. No kernel was started and no image was written.

| Step | Slot | Status | Detail |
|---|---|---|---|
| stage-candidate | b | installed-waiting-for-reboot | update enable-ai-hub-os-2026.08.09-local-usb-proof installed into slot b with 2 boot attempts |
| select-slot | b | selected | bootloader starts the candidate slot b |
| health-check | b | rolled-back | health check failed, slot b marked bad and a kept active |
| select-slot | a | selected | bootloader starts the active slot a |
| health-check | a | passed | health check passed on the previous good slot a |

Final status: `rolled-back`. Active slot: `a`. Good slots: `a`.

# WP1 A/B rollback simulation: Boot failure

Scenario `boot-failure`, verification row `Boot failure` in `docs/OS_IMAGE.md`.

The candidate slot never reaches the health check, so the bootloader attempt counter reaches zero and the next boot returns to the previous good slot.

This is a slot state-machine transcript. No kernel was started and no image was written.

| Step | Slot | Status | Detail |
|---|---|---|---|
| stage-candidate | b | installed-waiting-for-reboot | update enable-ai-hub-os-2026.08.09-local-usb-proof installed into slot b with 2 boot attempts |
| select-slot | b | selected | bootloader starts the candidate slot b |
| boot-timeout | b | no-health-mark | slot b never reached enable-ai-firstboot-health.service |
| select-slot | b | selected | bootloader starts the candidate slot b |
| boot-timeout | b | no-health-mark | slot b never reached enable-ai-firstboot-health.service |
| exhaust-boot-attempts | b | rolled-back | slot b used every boot attempt without a health mark |
| select-slot | a | selected | bootloader starts the active slot a |
| health-check | a | passed | health check passed on the previous good slot a |

Final status: `rolled-back`. Active slot: `a`. Good slots: `a`.
