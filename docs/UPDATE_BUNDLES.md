# OS Update Bundles

Status as of 7 August 2026: package format and local validation path. This does not yet build
or install a hub image.

WP1 treats USB updates as a normal delivery channel. An update bundle is the same whether it
arrives over a network link, from another hub, or from removable media: a manifest, root image,
boot artifacts, hashes, and detached signatures.

## USB Layout

The removable drive contains one top-level update directory:

```text
enable-ai-update/
  manifest.json
  root.img
  boot/
    vmlinuz
    initrd.img
  signatures/
    manifest.json.sig
    root.img.sig
    boot/
      vmlinuz.sig
      initrd.img.sig
```

The same directory may be packed as `enable-ai-hub-update-<version>-<arch>.tar` for transport,
but the mounted USB layout is the canonical operator interface.

## Manifest

`manifest.json` uses schema `enable-ai/os-update-manifest/1`:

```json
{
  "schema": "enable-ai/os-update-manifest/1",
  "bundle_id": "enable-ai-hub-os-2026.08.07",
  "version": "2026.08.07",
  "architecture": "x86_64",
  "state_schema_min": "enable-ai/os-slot-state/1",
  "manifest_signature": "signatures/manifest.json.sig",
  "artifacts": [
    {
      "role": "root",
      "path": "root.img",
      "sha256": "64 lowercase hex characters",
      "signature": "signatures/root.img.sig"
    },
    {
      "role": "kernel",
      "path": "boot/vmlinuz",
      "sha256": "64 lowercase hex characters",
      "signature": "signatures/boot/vmlinuz.sig"
    },
    {
      "role": "initramfs",
      "path": "boot/initrd.img",
      "sha256": "64 lowercase hex characters",
      "signature": "signatures/boot/initrd.img.sig"
    }
  ],
  "health_checks": [
    "root-mounted-read-only",
    "state-mounted",
    "library-mounted",
    "local-api-starts"
  ]
}
```

Every file path is relative to the bundle root. Absolute paths and `..` path traversal are
invalid. The manifest itself is signed, but not self-hashed; all payload artifacts are both
hashed in the manifest and signed with a detached signature.

## Validation Command

The first concrete command is:

```text
python3 scripts/validate_update_bundle.py /media/usb/enable-ai-update
```

By default it verifies the manifest shape, required fields, artifact hashes, required
signatures, and optional target architecture:

```text
python3 scripts/validate_update_bundle.py /media/usb/enable-ai-update --architecture x86_64
```

When a public key is available, the same command also verifies detached signatures through
OpenSSL:

```text
python3 scripts/validate_update_bundle.py /media/usb/enable-ai-update \
  --architecture x86_64 \
  --public-key /etc/enable-ai/update-signing.pub
```

The installer must run this validation before it writes the inactive slot or changes slot
state. A failed validation leaves `active`, `boot_candidate`, and `attempts_remaining`
unchanged.

## Signature Path

The verification path is deliberately boring:

1. Parse `manifest.json`.
2. Check the manifest declares `enable-ai/os-update-manifest/1`.
3. Check all paths are relative bundle paths.
4. Verify every required file and detached `.sig` exists.
5. Verify payload SHA-256 values against the manifest.
6. Verify the detached signature for `manifest.json`.
7. Verify each detached payload signature.
8. Only after all checks pass, write the inactive root slot and stage the boot candidate.

`scripts/validate_update_bundle.py` implements steps 1-5 always, and steps 6-7 when
`--public-key` is supplied. It shells out to `openssl dgst -sha256 -verify` for the
cryptographic check so the image does not need a Python crypto dependency.

## Rejection Rules

A bundle is rejected before slot state changes when:

- `manifest.json` is missing or invalid JSON.
- The schema is not `enable-ai/os-update-manifest/1`.
- The target architecture does not match the hub.
- The manifest has no `root` artifact.
- Any artifact path is absolute, escapes with `..`, or is duplicated.
- Any payload hash does not match.
- Any required signature file is missing.
- OpenSSL signature verification fails when a public key is supplied.

These rejection rules cover the first half of the roadmap's corrupted-update requirement:
bad bytes must be rejected before they become a boot candidate. The boot-failure and
health-failure rollback cases are covered in [`OS_IMAGE.md`](OS_IMAGE.md).
