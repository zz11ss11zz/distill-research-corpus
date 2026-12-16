# Automatic SOFC property recovery

Use the composition-named archive layout and authorization boundary in
[automatic ASR](automatic-asr.md). Install `requirements-vision.txt` in an isolated
Python environment and use the same versions for replay. Only the root papers
are selected for strict reading. Local supplemental PDFs are staged with a
non-PDF extension. Other archives and binary DOC files remain inventory entries.

~~~text
python scripts/run_sofc_archive.py --archive papers.zip --output run
python scripts/run_sofc_archive.py --archive papers.zip --output run --validate-only
~~~

Preserve prior exports before rebuilding. For offline reuse of a successful
strict batch, retain its complete results directory and archive manifest and use
the same ZIP with `--local-only`. The command checks file identities, strict status,
run ID and the ASR digest. It regenerates both offline JSON files. Validation
recomputes both without updating them. Never provide a comparison file to discovery.

## Interpretation

* `results/experimental_results.json` preserves the full reader output, scope
  decisions and method evidence. Use observation IDs to retrieve source quotes.
* `asr_points.json` covers baseline ASR per designated paper. The wider property
  export can additionally include the same formula in a different paper.
* `property_points.json` schema 1 contains recovered `points`, provenance and
  separate review records. `strict_records` indexes the reader, including controls
  and qualitative observations. `exposure_records` points into this index. Do not
  add these counts together. Keep controls, other cells, time origins, gas
  switches and aging states separate. A missing target match keeps the original
  sample string and a null label.
* `plot_evidence` stores markers before printed-value reconciliation. Readings
  are approximate. Estimates use marker dimensions and tick residuals. Uncertainty
  from digitization is distinct from an author's SD. A printed temperature may
  replace a marker only in the presentation of a uniquely linked pair. The
  marker retains both measured coordinates and its own uncertainty.
* `coverage` indexes every paper and catalog property. Inspect the reader reason,
  recovered links and remaining scope even when a row is reported. Review
  `supplement_inventory`, `pending` and `conflicts` together. Sheet counts in
  the supplement inventory only describe the additional table pass. A sheet
  skipped by the ASR pass can still contain measured data for another property.
  A flag is a request to check the evidence, never proof of a mistake.
* `author_fitted_components` keeps Rct and Rd out of ASR. Do not sum them.
  `activation_energies` requires explicit units and an aligned label. Preserve
  ECR-derived properties and distinguish chemical, bulk and tracer quantities.
  Total conductivity is not automatically electronic or ionic conductivity.

## Supported cases and limits

The adapter checks composition tokens without depending on cation order. It
keeps distinct PDF hashes, looks for measured columns alongside predictions,
and supports simple figure sheets, grouped DOCX headers, title-linked SI
lattice tables and labeled horizontal conductivity bars. An experiment must be
attributed to the current paper on mixed literature tables. Only explicitly
identified data columns are eligible. A method example is stored separately
from the actual gas conditions.

Plots can be embedded bitmaps or rendered PDF panels. The axis and caption
must agree. Dual logarithmic axes must agree in calibration and have separate
tick evidence. Two labeled decades on a single axis require corroborating minor
tick positions. Filled symbols can be recognized by legend text or axis arrows.
A partially covered square needs three complete edges and matching dimensions.
There is no temperature list, curve sampling or interpolation. Keep unsupported
transforms, continuous traces, indistinguishable colors, unknown protocols,
complex spreadsheets, unsupported bar layouts and unresolved SI figures open.
For gaps use [original properties](original-properties.md) and a separately
reviewed plan. No automatic output is an accepted fact or ranking input.
