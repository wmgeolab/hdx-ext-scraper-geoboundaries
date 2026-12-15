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
