# Content Packs

Content packs are deployment-specific bundles of library material. A partner should be able
to inspect a pack before it is copied onto a hub and answer three questions:

- What is inside it?
- Where did each item come from?
- Why are we allowed to redistribute it in the default image?

The manifest format is JSON and versioned by the `schema` field:

```
enable-ai/content-pack-manifest/1
```

The machine-checkable schema is
[`schemas/content-pack-manifest.schema.json`](../schemas/content-pack-manifest.schema.json).
A constructed example lives at
[`examples/content-packs/demo-public-domain/manifest.json`](../examples/content-packs/demo-public-domain/manifest.json).
That fixture now includes two markdown records and a generated local index at
[`examples/content-packs/demo-public-domain/index.json`](../examples/content-packs/demo-public-domain/index.json).

## Required Shape

Each manifest has:

- `pack`: the pack id, human name, semantic version, description, languages, jurisdictions
  and creation date.
- `contents`: one entry per upstream work or archive.

Each content entry records:

- `upstream.name`: the source project, publisher or archive.
- `upstream.homepage`: the human-facing upstream page, when one exists.
- `upstream.source_url`: the exact URL or canonical location used to retrieve the artifact.
- `upstream.version`: upstream's version, edition, ZIM date or fixture label.
- `upstream.retrieved_at`: when the artifact was fetched.
- `licence.expression`: SPDX id where one exists, otherwise a short project-local expression
  such as `Public-Domain`.
- `licence.url`: the licence text or upstream rights page that was checked.
- `licence.checked_at`: when the licence was checked.
- `licence.redistributable`: whether the pack may be copied to a partner.
- `licence.field_of_use_restriction`: whether the terms restrict use by field, such as
  research-only or non-commercial-only.
- `licence.requires_account_or_clickthrough`: whether retrieving the artifact requires an
  account, token or click-through agreement.
- `licence.default_image_allowed`: the final decision under
  [`LICENSING.md`](LICENSING.md#the-test-a-component-has-to-pass).
- `artifacts`: every file copied into the pack, with relative path, media type, size and
  SHA-256.

`default_image_allowed` is intentionally explicit even though it can be derived from the other
licence booleans. Someone assembling a hub should not have to reconstruct the policy decision
from first principles while standing next to a bad link.

## Rules

- A content pack may include non-default content only when `default_image_allowed` is `false`
  and the deployment explicitly opted into it. The manifest still records the restriction.
- Artifact paths are relative to the pack root. Absolute paths do not belong in a manifest.
- Hashes are SHA-256 of the exact files copied onto the hub, not hashes from an upstream web
  page unless the bytes were independently checked.
- Licence checks are stale by default. Preparing a release means refreshing `checked_at` for
  every content entry whose upstream terms could have changed.
- Fixtures must say they are fixtures in `pack.notes` or the content `licence.notes`; do not
  let an example look like a shipped archive.

The first retrieval slice supports markdown and plain-text artifacts. It builds heading-based
chunks, splits long sections with overlap, filters stopwords, and returns line-span
citations; see [`RETRIEVAL.md`](RETRIEVAL.md).
