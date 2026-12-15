# 0003: Release label and snapshot from catalog availability

## Status

Accepted — 2026-12-09

## Context

The layer metadata API has no release field. geoBoundaries confirmed that
`/api/catalog/availability` returns `currentRelease.version` (currently "8.0") and
`currentRelease.snapshotId`; `/api/status` only has the snapshot hash and no version yet.

## Decision

- Fetch `currentRelease` from `/api/catalog/availability` each run; the release label is "geoBoundaries gbOpen {version}".
- Keep `/api/current/gbOpen/ALL/ALL/` for layer metadata.
- Abort if any layer's `gjDownloadURL` lacks the `snapshotId`: a release was published between the two calls.
- Set `license_other` to geoBoundaries' summary, "CC BY compatible or ODbL, depending on the layer"; per-level licenses stay in the notes and resource descriptions.
- Change detection stays per dataset (ADR 0002): resource URLs embed the snapshot ID, so a new snapshot changes them.

## Consequences

- No manual version bump; the config `release` key is removed.
- Two API calls per run; a mid-run release fails the run and is fixed by rerunning.
