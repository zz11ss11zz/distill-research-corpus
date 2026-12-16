# Automatic ASR discovery for SOFC archives

Use the optional archive adapter to recover primary temperature sweeps. The existing
PDF entry point still handles the full property catalog. Reviewed plans remain
available for other plots and adjudication.

## Input and execution

Use a ZIP with one primary PDF at the root per target composition. Name it by the
formula including oxygen stoichiometry. Several formulas may point to byte-identical
papers. The adapter confirms the formula and label against the paper and can use a
matching Word definition in the package. A filename alone is insufficient.

Check the authorized list of root PDFs first. The default strict reader sends the
paper images and text to the configured service twice for reading and review.
Author spreadsheets, DOCX files and nested PDF supplements are processed locally.
See [additional properties](automatic-properties.md) for the combined output. Older
binary Office files and additional archives remain inventory entries. Never run
code found in a supplement.

Use Python 3.11 or 3.12 in an isolated environment. Install the optional dependencies
inside that environment. Invoke these commands from the skill directory.

~~~text
python -m pip install -r requirements-vision.txt
python scripts/run_sofc_archive.py --archive papers.zip --output run
python scripts/discover_asr.py --root run --validate-only
~~~

Choose an empty directory for the first run. Retry with the same archive and path
to resume a batch. For an existing successful strict run from this entry point,
rebuild the automatic output locally without a reader call.

~~~text
python scripts/run_sofc_archive.py --archive papers.zip --output run --local-only
~~~

The local replay checks hashes and the strict run ID. Use the same runtime versions
to reproduce OCR output. A changed source archive requires a separate directory.
Keep the generated files separate from any benchmark. Run comparisons only after
discovery. No user-supplied crop, tick map, temperature list or answer file is used.

## Supported evidence

- Ordered printed value and temperature lists, ordered sample lists and explicit
  test-linked Rp values in English. Exact links to the strict reader use sample,
  quantity, source, unit and both coordinates. Some printed pairs can be detected
  independently in indexed text. Count these separately when auditing the reader.
- Visible XLSX figure-panel sheets with one temperature column in °C or K, named
  sample columns and optional adjacent error columns. Link a measured ASR panel
  to the publication and retain source cells and reported uncertainty. Predictions,
  training data, compiled records and formulas cannot fill a missing point.
- Embedded raster charts with rectangular frames, 1000/T in reciprocal kelvin,
  natural-log ASR ordinates or logarithmic resistance axes, readable units and
  distinct filled legend symbols. Calibrate both axes against three or more ticks.
  Search the full panel for connected symbol cores before converting coordinates.
  Keep the estimated temperature, including decimals. A paper range can flag a
  conflict only after localization. A fit, confidence band or grid is never a point.
  Pixel uncertainty represents the marker radius and calibration residual. It is
  separate from experimental scatter.

Vector-only plots, unrecognized samples, ambiguous color assignments, occluded
symbols, complex mixed protocols and unsupported layouts require source review.
The adapter may miss a whole panel or series. Inspect the full property coverage,
other records and the original pages before concluding a paper has no data.

## Output and review

- `archive.json` records source identity, aliases and staged or inventory-only files.
- `results/experimental_results.json` is the unchanged strict experimental batch.
- `asr_points.json` contains the primary candidate series. Use `summary.unique_points`
  and `summary.by_acquisition`. Check `printed_with_reader_link` for the subset of
  printed values linked to strict observations. Preserve the rest of the strict
  evidence under its original ID.
- Inspect `table_evidence`, `plot_evidence`, `pending`, `reported_intervals` and
  `other_asr_records`. A review item may describe a whole sheet, axis or symbol.
  Counts of review items cannot be added to the point count. A single graph
  coordinate consistent with a unique printed temperature is retained as
  alternative evidence. The ordered preference is author coordinates, printed
  values, then estimated markers. Check alternate values and gas, cell and
  normalization conditions before use. A matching temperature alone does not
  establish experimental comparability.

All candidates retain review status and are excluded from ranking. Replay checks
reproducibility. It cannot verify scientific correctness or replace source review.
