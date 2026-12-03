# Gujarati localisation

Edit only the current batch in this directory. Fill the `gu` fields with everyday Gujarati and use digits 0–9. Keep the catalog, key, path and source fields intact. Keep format arguments such as `%@` and `%lld` compatible with the source.

- `python3 Tools/gu_catalog.py validate` checks batch structure and updates `progress.json`.
- `python3 Tools/gu_catalog.py validate --require-complete` also fails while any translations are missing.
- `python3 Tools/gu_catalog.py merge` applies completed translations to the original Apple catalogs. XcodeGen runs it before project generation. The JSON batches are the source of truth for Gujarati. Commit the batches and progress, leaving the generated Gujarati catalog edits out of the branch.
- `python3 Tools/gu_catalog.py seed` adds batches for new catalog entries. If upstream changes a tracked source or removes it, resolve that batch row before regenerating the backlog.

Coverage counts translatable Apple catalog strings, including individual plural and device variants. Android and iOS system permission descriptions are outside that catalog count.
