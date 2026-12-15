# 0001: ISO3-first dataset slug

## Status

Accepted — 2026-12-04

## Context

Datasets were named `geoboundaries-admin-boundaries-for-<country name>`. The HDX
naming conventions (hdx-ai-hub) use the ISO3 code in the slug and derive it from the title
("Afghanistan - Subnational Administrative Boundaries" gives
`afg-subnational-administrative-boundaries`).

## Decision

Name datasets `{iso3}-subnational-administrative-boundaries`. Resource names stay as the
geoBoundaries URL filenames (e.g. `geoBoundaries-AFG-ADM1.geojson`) so that name and
filename match. Expected update frequency is "As needed".

## Consequences

- Existing prod datasets must be renamed with `scripts/rename_datasets.py --execute`
  before the first run, otherwise the pipeline creates duplicates.
- `datastore_active` on existing resources should be checked first. The script only logs it.
- Resource names do not follow the lowercase-underscore style in the conventions.
