# Collector for GeoBoundaries Datasets
[![Build Status](https://github.com/OCHA-DAP/hdx-ext-scraper-geoboundaries/actions/workflows/run-python-tests.yaml/badge.svg)](https://github.com/OCHA-DAP/hdx-ext-scraper-geoboundaries/actions/workflows/run-python-tests.yaml) [![Coverage Status](https://coveralls.io/repos/github/OCHA-DAP/hdx-ext-scraper-geoboundaries/badge.svg?branch=main&ts=1)](https://coveralls.io/github/OCHA-DAP/hdx-ext-scraper-geoboundaries?branch=main)

This script connects to the [geoBoundaries API](https://www.geoboundaries.org/api.html) and extracts data from each dataset creating a dataset per country in HDX.


## Development

### Environment

Development is currently done using Python 3.13. The environment can be created with:

```shell
    uv sync
```

This creates a .venv folder with the versions specified in the project's uv.lock file.

### Installing and running

The connector is read-only by default and targets the HDX demo site. Use
`HDX_SITE=stage` or `HDX_SITE=prod` to check another site. To plan against one
country, use `--only` with its ISO3 code.

```sh
uv run --frozen python -m hdx.scraper.geoboundaries
HDX_SITE=prod uv run --frozen python -m hdx.scraper.geoboundaries --only PER
```

See the [HDX cutover runbook](docs/hdx-cutover.md) for the pre-rename inventory,
the required package-ID verification, and the approved pilot and production workflow.

### Pre-commit

pre-commit will be installed when syncing uv. It is run every time you make a git
commit if you call it like this:

```shell
    pre-commit install
```

With pre-commit, all code is formatted according to
[ruff](https://docs.astral.sh/ruff/) guidelines.

To check if your changes pass pre-commit without committing, run:

```shell
    pre-commit run --all-files
```

## Packages

[uv](https://github.com/astral-sh/uv) is used for package management.  If
you've introduced a new package to the source code (i.e. anywhere in `src/`),
please add it to the `project.dependencies` section of `pyproject.toml` with
any known version constraints.

To add packages required only for testing, add them to the
`[dependency-groups]`.

Any changes to the dependencies will be automatically reflected in
`uv.lock` with `pre-commit`, but you can re-generate the files without committing by
executing:

```shell
    uv lock --upgrade
```

## Project

[uv](https://github.com/astral-sh/uv) is used for project management. The project can be
built using:

```shell
    uv build
```

Linting and syntax checking can be run with:

```shell
    uv run ruff check
```

To run the tests and view coverage, execute:

```shell
    uv run pytest
```
