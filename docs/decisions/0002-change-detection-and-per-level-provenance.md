# 0002: Change detection and per-level provenance

## Status

Accepted — 2026-12-08

## Context

geoBoundaries asked that HDX only change when the numbered snapshot changes, and that
each level show its source, year and license. The API has no release field, and the
HDX format list has no `zip` (only `SHP`, which maps "zipped shapefile").

## Decision

- Skip `create_in_hdx` only when every field we set (metadata and resource name, url, description, format) already matches the existing dataset, so metadata changes still apply when the snapshot is unchanged.
- Put source, year represented and license per level in each resource description and a notes bullet list (HDX does not render markdown pipe tables).
- Set `license_id: hdx-other` with per-level text in `license_other` (levels are not all ODbL; AFG is Public Domain).
- Keep the all-formats ZIP as format `shp`, described as "All formats (ZIP)".
- ~~Take the release label from `project_configuration.yaml`, bumped manually.~~ Superseded by 0003.
- `dataset_source` leads with "geoBoundaries".

## Consequences

- Changing `license_id` affects every dataset: check license facets on stage first.
- Matching is by dataset name (ISO3 slug); `create_in_hdx` uses `id` if set, else `name`, so renamed datasets keep their package ID.
