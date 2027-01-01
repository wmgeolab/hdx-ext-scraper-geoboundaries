# geoBoundaries to HDX cutover

The W&M implementation is based on [Michael Rans’s PR #4](https://github.com/wmgeolab/hdx-ext-scraper-geoboundaries/pull/4), head `79911dfae4e6270d2d4de9c6f86f317b696dce3a`. Its merge base and the inspected `wmgeolab/main` were both `3426b6a2ac23d1eac7a5a14d09266a9ae29b9330`. PR #4 supersedes PR #3. Michael’s 129 updates came from his staging run after renaming. Use the current production inventory to establish coverage.

The connector checks the numbered gbOpen release in the availability catalog and validates the bulk metadata against it before planning. It reads the catalog again before applying the plan. Each layer contributes four snapshot-pinned links. The all-formats ZIP uses HDX’s SHP classification and its description identifies the bundle contents. The dataset uses HDX’s Other license field and credits geoBoundaries in the notes. Source, represented year and license appear by administrative level in the notes and resource descriptions.

## 1. Dry-run and save the pre-rename inventory

Use Python 3.13 and the locked dependencies.

```sh
uv sync --frozen --python 3.13
HDX_SITE=prod uv run --frozen python -m hdx.scraper.geoboundaries
HDX_SITE=prod uv run --frozen python -m hdx.scraper.geoboundaries --inventory hdx-production-pre-rename.json
```

The workflow also accepts **dry-run** and **inventory** manual dispatches for `demo`, `stage`, or `prod`. Use `iso3=PER` for a focused dry-run. Use the complete site for an inventory. Both modes read public metadata without an HDX credential. **Inventory** uploads a site-specific crosswalk artifact. Keep the original in the W&M cutover record outside Actions artifact retention. It contains each old slug, new slug, package UUID, resource IDs, and the prior values of fields used for reconciliation. Treat a pre-rename plan as a preview.

Record who confirmed shutdown of the legacy writer, what was stopped, and when. Check the legacy workflow state and its in-flight and queued runs, and confirm that any other host or scheduler running the legacy connector is stopped. Generate a fresh complete inventory after shutdown and immediately before HDX runs the migration. Reconcile it against any earlier inventory.

## 2. HDX owns the rename

Give HDX the reviewed crosswalk and ask HDX to confirm completion. Old dataset page URLs will stop resolving without redirects. Use the retained crosswalk to update external references.

Review the frozen production inventory and place the approved slug and ID crosswalk at `.github/hdx-production-crosswalk.json` on W&M `main` before using the trusted writer. Keep the full independent saved copy for reconciliation. Run the following check after HDX confirms the rename.

```sh
HDX_SITE=prod uv run --frozen python -m hdx.scraper.geoboundaries \
  --crosswalk .github/hdx-production-crosswalk.json
```

Every new slug must resolve to the inventoried package UUID in both HDX search and package lookup. The old slug must stop resolving and the inventoried resource IDs must still be present. The planner stops before writes if it sees duplicate packages, unverified existing new slugs, missing migrated packages or resources, collisions with curated resource names, or a managed resource that would otherwise disappear. A new country without a legacy or existing package is eligible for a create on the daily writer. Review any planned creates during cutover.

## 3. Approved Peru pilot and zero-write repeat

Restrict deployments to the `hdx-production-pilot` environment to W&M `main` and record explicit W&M approval for the manual Peru pilot. Restrict `hdx-production` to W&M `main` for autonomous daily writes after cutover. The writer step maps the existing Actions secret `HDXKEY` to `HDX_KEY`. The workflow uses a shared production writer concurrency group. Demo and stage in this workflow are read-only.

After explicit W&M approval and legacy shutdown confirmation, set the repository variable `HDX_LEGACY_WRITER_OFF=true`. Keep the schedule commented out and leave `HDX_PRODUCTION_DAILY_WRITES` unset. On W&M `main`, dispatch **pilot**, select **prod**, and enter `PER`. The pilot workflow accepts only Peru. Check the planned and actual counts. Expect an update of the existing Peru package on first publication. Confirm the package UUID and the previously recorded resource IDs, the four URLs per level, and the Public Domain entries for ADM0 and ADM1 and CC BY 3.0 IGO for ADM2. Afghanistan’s ADM0, ADM1 and ADM2 represented years are 2014, 2007 and 2014 in the reviewed release. Kosovo (`XKX`) is an explicit skip because the connector’s HDX country lookup cannot match it.

Repeat the same approved Peru pilot against the same release. Require one unchanged skip, zero creates, zero updates, and zero failures. If the release changes between pilots, redo both checks against the same release.

## 4. Enable the daily writer

Review a fresh full production dry-run and obtain explicit W&M approval. After approval, restore the 00:00 UTC schedule and set `HDX_PRODUCTION_DAILY_WRITES=true`. Confirm GitHub is delivering the scheduled workflow after cutover. Record the first scheduled result and confirm the next unchanged run produces zero writes. The logs show planned and actual counts for creates, updates, skips and failures. A failed write request can leave its outcome unconfirmed. Read the current package state before retrying it.

## Rollback

Pause new writes by clearing `HDX_LEGACY_WRITER_OFF` and `HDX_PRODUCTION_DAILY_WRITES`. Cancel queued production deployments. Check the status of any running writer and reconcile any in-flight request. Compare current package UUIDs, resource IDs and managed metadata with the saved pre-rename inventory and the Actions results. Have HDX decide how to resolve any slug or identity conflict. Keep the legacy writer stopped while records have the migrated slugs. Resume only after the crosswalk, the production state and the approved cutover plan agree.

## 9.0: explicit retirement of historical resources

The 9.0 release deliberately removes 23 ODbL ADM3–5 source layers (source-data
commit `6896048d7ea85b7e3fc0681bf3ae7e161d24d5ad`). Of those, 15 layers in
13 production HDX packages have four managed gb80 links each (60 links).
`.github/hdx-gb90-retirements.json` records the exact production package UUID,
resource UUID, filename, and immutable historical URL for every link. No
geoBoundaries archive or HDX dataset is deleted by this change; only these
links are eligible for removal from active HDX packages. gb80 remains available
on geoBoundaries for reproducible research.

Run the full **read-only** production plan before any approval:

```sh
HDX_SITE=prod uv run --frozen python -m hdx.scraper.geoboundaries \
  --crosswalk .github/hdx-production-crosswalk.json \
  --retirements .github/hdx-gb90-retirements.json
```

Confirm the current number is 9.0 with snapshot
`64c2d8ecd0fe8481558ab931dbeeb8a5f74353ee79406e3b10576d22fb4e03ed`,
that preflight passes, and that the plan accounts for exactly the still-present
approved resources (60 on the initial run). `--only ALB` is useful for a
focused dry run but does not substitute for the complete check. Review the
manifest and obtain explicit owner approval before setting the repository
variable `HDX_RETIREMENT_SNAPSHOT_APPROVED` to that exact snapshot. The
existing production workflow refuses all writes if it plans retirements and
this variable does not equal the release snapshot. Keep the ordinary writer
and migration gates in place.

The crosswalk is immutable: only listed retired IDs may be absent on later
numbered releases. Later releases cannot remove any remaining historical link
using this manifest; a new reviewed manifest is required for further removals.
A name collision, changed historical URL, wrong package, old/mismatched
snapshot, missing format, or unlisted stale resource still stops preflight.
A reintroduced level can be added normally after the old links are retired.
The writer uses CKAN `package_revise` with full UUID filters, a checked package
revision and resource list, then checks that retired IDs are absent and all
other original IDs survive. If a write outcome is uncertain, reconcile the
live package before retrying. Clear the approval variable after the release
is verified; repeat the dry run to confirm zero retirements remain.
