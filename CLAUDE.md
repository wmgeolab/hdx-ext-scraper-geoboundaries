# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This pipeline connects to the [geoBoundaries API](https://www.geoboundaries.org/api) (`/api/current/gbOpen/ALL/ALL/`,
which follows the latest versioned release) and creates one HDX dataset per country, with
simplified GeoJSON, GeoJSON, TopoJSON and shapefile (zip) resources for each admin level. High-income
and no-income-group countries, and countries whose boundaries all come from HDX, are skipped.

## Commands

Environment setup (Python 3.13, managed with `uv`):

```shell
uv sync
```

Run the pipeline (requires `~/.hdx_configuration.yaml` with an HDX key or the `HDX_KEY` env var — see README.md):

```shell
uv run python -m hdx.scraper.geoboundaries
```

Run all tests (with coverage, configured in `pyproject.toml`):

```shell
uv run pytest
```

Lint and format:

```shell
uv run ruff check
uv run ruff format
```

Pre-commit (runs ruff on every commit once installed):

```shell
pre-commit install
pre-commit run --all-files
```

Build:

```shell
uv build
```

Adding a dependency: add it to `project.dependencies` in `pyproject.toml` (or `[dependency-groups]`
for test-only deps), then run `uv lock --upgrade` to refresh `uv.lock` (pre-commit also does this
automatically on commit).

## Architecture

- `src/hdx/scraper/geoboundaries/__main__.py`: entry point. Downloads the API JSON, loops over countries
  (progress persisted via `progress_storing_tempdir`, `--start` ISO3 to resume), creates datasets in HDX
  and reorders resources.
- `src/hdx/scraper/geoboundaries/pipeline.py`: `get_data` groups API records by ISO3 and filters countries;
  `generate_dataset` builds the dataset and resource list.
- `src/hdx/scraper/geoboundaries/config/`: `project_configuration.yaml` (API url) and `hdx_dataset_static.yaml`.

## Code Style

- Formatted with `ruff` via pre-commit hooks. After changing any Python code, run:

```bash
pre-commit run --all-files
```

- Python ≥ 3.13

## Collaboration Style

- Be objective, not agreeable. Act as a partner, not a sycophant. Push back when you disagree, flag
  tradeoffs honestly, and don't sugarcoat problems.
- Keep explanations brief and to the point.
- Don't rely on recalled knowledge for facts that could be stale (API behaviour, library versions,
  external systems). Search or read the actual source first. If you lack verified information, say
  so rather than speculate.

## Scope of Changes

When fixing a bug or addressing PR feedback, change only what is necessary to resolve the specific
issue. Do not refactor surrounding code, rename variables, adjust formatting, or make improvements
in the same commit unless they are directly required by the fix. Unrelated changes obscure the
intent of the fix and complicate review and blame.

## Decision Records

Non-trivial design decisions are recorded in `docs/decisions/` (see `docs/decisions/README.md`) —
the distilled decision, not the full planning narrative, belongs here.
