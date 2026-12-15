# 0004: Provider name in dataset title and slug

## Status

Accepted — 2026-12-14. Supersedes the slug format in 0001.

## Context

IMOs confused these datasets with COD-AB because the titles were identical
("Afghanistan - Subnational Administrative Boundaries", HDXPIPE-219 comment from Maxym
Malynowsky). Kontur's `kontur-boundaries-afghanistan` was suggested as a template.

## Decision

- Title: `{country} - geoBoundaries Subnational Administrative Boundaries`
- Slug: `{iso3}-geoboundaries-subnational-administrative-boundaries`

The ISO3 stays first, as in 0001, to follow the HDX naming conventions.

## Consequences

- Prod datasets (`geoboundaries-admin-boundaries-for-<country>`) must be renamed before the first run, using a local one-off script that is not in the repo;
  otherwise the pipeline creates duplicates.
- Old URLs are not redirected by HDX.
