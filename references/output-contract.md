# Output contract

## ZIP and directory extraction in 1.1.1

* `impedance_evidence[].points[].separation` is optional. A `separated_highlight` stores a local reflection and contrast. `paired_highlights` also locates the same-color trough, its drop and the companion center. A `resolved_outer_rim` stores external boundary support and prominence. A corrected icon keeps `previous_pixel` and `previous_diameter_px`. Count a correction once. Angles and scores are diagnostics. `visible_bands[].intersecting_symbols` lists zero-based indices of disks that meet the band in the same image. A color band is never another symbol.
* For raster ECR, `visibility.partial_ink` holds exposed narrow edges, the neighboring color, an allowance in pixels and an interval without a center. `reclassified_from` marks a previous center estimate now retained only as a bound. `visibility.occlusions` holds strictly missing columns bracketed by same-series contacts, the continuous covering stroke and `conditional_value_bounds`. These bounds apply only if the missing stroke continues within the covering ink. Distinct missing runs may have the same anchors. A tail without a second contact has no implied range. Measurements and fitted parameters cannot be reconstructed from these windows.
* `contact_return` and `contact_ink` require independently visible ink in their own columns at the original sampling stride. Trace audit counters distinguish extra samples and reclassified samples. A fully untraceable raster legend is reported in pending where other series remain readable. Never use the covering trace as a substitute.
* A vector ECR record uses `acquisition=pdf_path_vertices` with `coordinate_system=rendered_pdf_page`, render scale and pixel dimensions instead of a bitmap index. The trace gives its zero-based page object index and stroke width. Samples keep zero-based vertex indices and page coordinates in PDF points. `pixel` stores the x coordinate and the center y twice. `layer_under_stroke` records the top object's index. Each underlying path must pass a separate in-memory paint check. These are original drawing vertices, which can differ from measured data.

* ivp_evidence stores paired visible estimates with axes.current, axes.voltage and axes.power. Each pair has independent values, reading bounds, two native pixel centers and ink_y_px. check_jV is a consistency filter, with residual equal to the power-axis reading minus j × V in that unit. visible_maximum identifies the selected pair by zero-based pair_index and labels an endpoint separately. A unique printed reference_check preserves its original value and unit. It never replaces a measured point. The normalized absolute difference is relative to the printed reference.
* impedance_evidence uses kind Nyquist or Bode_phase. Read ordinate using axes.y.quantity, including the sign. Nyquist points have real and real_bounds with no frequency. Phase points keep frequency_Hz and frequency_bounds_Hz. Native pixel coordinates refer to frame_px in the full embedded image. Insets retain parent_frame_px and their own anchors. point_order is image order only. symbol_score ranks shape matches and is not a calibrated probability. A sparse_fragment contains fewer than six accepted locations.
* visible_bands gives x locations, an ordinate envelope and the observed upper and lower ink intervals. A bounds_only series has no accepted points. Never add band counts to symbol counts. Fitted curves, extrapolated intercepts and ASR estimates are outside this channel. These candidates are excluded from ranking and normalization.
* For normalized ECR samples, support may indicate adjacent_colors or reappeared. trace.overlap_audit stores the stride, retained and additional sample counts, and distinct blocks. Do not draw lines across break_before. Numeric bounds describe image resolution and calibration alone. Measurements remain traceable by source_sha256, optional supplement_sha256, page or Word image, figure, frame and legend.

* Under measurements, asr_plot_evidence may contain ASR Arrhenius traces. For the new entries, x is 1000/T in reciprocal kelvin and y is log10 of the reported area resistance. Anchors store the visible tick labels. Numeric bounds are in °C and Ω cm² after inverse transformation. Check the cell, time, atmosphere and measured quantity before comparing.
* asr_time_series keeps discrete stability markers with time_h and time_bounds_h. asr_bars holds categorical atmosphere readings. Both carry source identity and frame geometry. They remain separate from temperature points. A gas switch may have ambiguous markers near it.
* curve_evidence holds normalized_ECR and voltage traces. Each sample has time_s or time_h, value, time bounds, value_bounds, pixel [x, top, bottom] in the original bitmap and break_before. Sampling density depends on image width. A break or a missing tail does not authorize interpolation. Bounds describe digitization, not experimental precision. No curve estimate becomes a discrete measurement or a screening input.

* A supporting point carries the primary paper's source_sha256, the supplement_sha256 and a local page or Word locator. A title link proves document identity only. The points are machine candidates. Repeated axes can share a single supporting value with explicit equal_axes and separate linked observations.
* In measurements.supplement_inventory, binding and parent_sha256 describe the support match. tables_read describes the new local parser's outcomes. measurements.supporting_tables contains XPS peak fits separate from candidate point totals. An inventoried file can yield zero points.
* For new calibrated panels, measurements.plot_evidence retains frame_px, bitmap or embedded-image identity, axis anchors and per-series trace details. Pixel coordinates refer to the original bitmap. Temperature and value bounds propagate the marker radius plus pixel and calibration residuals. They are not experimental uncertainties. A signal_near_axis_resolution finding means the reading interval reaches zero.
* A marker's linked_point_id identifies an existing printed point with a compatible reading, or an independent candidate. A marker and its linked point are one observation for counting purposes. Check pending and conflicts for uncertain associations. Associated ECR temperature alone does not populate a missing coefficient temperature. Never promote a machine reading to a verified result based on numerical agreement alone.

The summary counts in-scope records once each. In priority order:

* `source_conflict` flags distinct scalar values with identical source, sample, property, unit, complete conditions and tracked qualifiers. Replicates may explain the difference.
* Report specific findings such as `source_quote_unmatched`, `value_unmatched`, `unit_unmatched`, `sample_pairing_unconfirmed`, `temperature_unmatched` or `atmosphere_unmatched`. An unmatched claim may reflect the limits of literal matching. It does not establish an error in the paper.
* Record screening as `single_pass_screening`. Preserve reader-supplied issues in `review_reasons` and distinguish an explicit reader request from a machine default.
* `conditions_missing` flags missing fields. A qualitative paraphrase with missing fields and no other issue stays in this bucket with `qualitative_grounding` retained. Check both detail lists. Only `auto_verified` receives `automatic_check=passed`.
* `auto_verified` means the record passed scope, required-field and page checks. Numeric checks cover sample, value, unit, supported temperatures and literal gas labels. Qualitative checks look for the sample and wording in the quote. Additional conditions are checked for presence. Automatic checks cannot establish scientific comparability or confer `human_verified`, reserved for documented human review.

From 1.0.6 onward, do not emit a generic review flag. Each record contributes one primary `comparison_status`. Preserve all simultaneous findings in `check_results`, raw reasons in `review_reasons`, and missing fields in `missing_conditions`. Recovered points marked `comparison_not_assessed` were not compared. Use `by_review_reason` and `by_missing_condition` for overlapping diagnostics. Recovered points and scope queues are separate. Existing `conditions_present` records retain their original meaning.

Both routes use the same pipeline. Install requirements-vision.txt. Primary PDFs belong at the root. Keep local author spreadsheets, DOCX and supplementary PDFs under SI/. Unrecognized files are not guaranteed to be parsed. Check the actual source list before remote reading. Select nested papers explicitly when necessary. Do not include SI in the selected paper list.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

The previous run_sofc_archive.py name delegates to the same CLI. No target compositions are required. The ZIP-specific --local-only and --validate-only flags and separate ASR and property exports are retired from this interface. Keep 1.0.4 for replay of older archives. Production rejects DISTILL_PDF_READER. A paper-free CLI probe precedes the first uncached call. Optional --cache-dir enables private reading cache reuse outside the output directory. An unchanged cache may avoid reading, but it is not a guarantee of offline execution.

The only delivered artifact is experimental_results.json. The successful batch retains records, coverage, preparation_steps, pending_scope, excluded_scope, paper_runs and source paths. sources lists input members and source hashes where available. measurement_inventory is embedded. measurements contains the sample map, scalar_observation_ids, points, unlinked_point_ids, table and plot evidence, fitted components, activation energies, conflicts and pending items. Link points by observation_ids. Unlinked points are additional candidates to review for overlap. Never add the point count to the number of records. Distinguish D_tracer and k_tracer from Dchem and kchem. The sample index is conservative. Unsupported and ambiguous series remain open for review.

## Project mode only (--root)



The default output root is `outputs/json/knowledge_distillation/`.

| Artifact | Purpose |
|---|---|
| `manifest.json` | Counts, reuse/extraction statistics, quality boundary and artifact paths |
| `source_inventory.json` | Every canonical path, type, size and SHA-256 |
| `deduplication.json` | Duplicate paths mapped to one canonical source |
| `documents.json` | Page text and document-level distilled indexes |
| `experimental_results.json` | For experimental PDF runs, accepted observations, unresolved or excluded candidates, and per-paper property coverage |
| `experimental_run_status.json` | Completion or failure of the experimental PDF stage. Match the final run ID against the result. |
| `experimental_progress.json` | Indexing stage, then live per-paper counts and scheduling decisions |
| `measurement_inventory.json` | Base run ID, numeric measurements with single temperatures, other temperature scopes, excluded_asr for flagged secondary or unverified ASR candidates, and figure or supplement gaps. |
| `observations` in the inventory | Primary scalar points, bounds, qualitative results, components, protocol links and unresolved quantities. |
| `original_properties.json` | Reviewed [multi-property extraction](original-properties.md), scan inventories, source hashes and calibrated traces. |
| `measurement_series.json` | Schema 2. Observed points only. Estimates keep marker positions and both axis uncertainties. Intervals and unresolved marks stay outside points. See [temperature series](temperature-series.md). |
| `experimental_results.last_success.json` | Previous successful publication when present. Historical only. |
| `evidence_facts.json` | Page-located machine fact candidates |
| `datasets.json` | Dataset, archive, code and model profiles |
| `tabular_data_manifest.json` | CSV/XLSX conversion index and aggregate counts |
| `tabular/*.json` | Complete table rows and cells, one JSON per unique source |
| `ocr_pages.json` | OCR text keyed by source hash and page |
| `master_collections.json` | Existing authoritative JSON collections referenced by hash |
| `context_checks.json` | Per-fact required-field screening, matched text, unresolved review items and input fingerprints |
| `measurement_evidence.json` | Reviewed value derivations, sample and condition bindings, and fact IDs awaiting measurement review. See [measurement evidence](measurement-evidence.md). |
| `conclusion_bindings.json` | Opt-in downstream conclusion references, verification states, context checks and declared conflicts |

## Reference evaluation

Run `python scripts/evaluate_extraction.py experimental_results.json reference.json [--rates rates.json]`.
Create the reference independently. This synthetic example uses a placeholder SHA-256.

```json
{
  "records": [{
    "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "property": "electrical_conductivity", "sample": "A12", "page": 1,
    "result_kind": "scalar", "value": 21, "unit": "S/cm",
    "conditions": {"temperature_C": 640, "atmosphere": "dry air"}
  }],
  "exhaustive": [{
    "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "property": "electrical_conductivity"
  }]
}
```

Each reference must supply all fields shown in the example observation. Include any additional required fields such as a bound operator. Matching checks the specified conditions and qualifiers exactly without rounding or unit conversion. Each in-scope result can match one reference. Unmatched indexes are zero-based. Possible mispairs are diagnostic hints and may overlap misses and extras. Precision requires explicitly exhaustive source/property pairs. Recall covers the provided observations. A matched observation can still need review.

For rates use a JSON object with `input`, `cached_input` and `output` prices per million tokens in one currency. The estimate covers completed calls with usage in this invocation only. It excludes failed transport attempts, prior runs and other charges. Missing usage yields no estimate. Throughput and unit cost require a fresh run. Report timing separately from scientific quality.

## Identity and deduplication

Profiles with an `evidence_rules.property_catalog` also emit `property_candidates.json`. The SOFC example configures twelve property categories, material matching and property-specific context. Unresolved assignments remain review candidates.

- Source identity is the uppercase SHA-256 of file bytes.
- `source_id` is deterministic from SHA-256 and stable across path changes.
- Same hash means one extracted record plus alias paths.
- Same DOI or normalized title with different hashes is not enough to discard a file.

## Evidence statuses

- `source_located_not_human_verified`: deterministic extraction with a source and page locator; not a formal verified measurement.
- Existing project-specific verified/page-anchored records retain their stronger status and are referenced as master collections.
- OCR text is evidence-location support, not proof that chemical symbols, subscripts or units were recognized perfectly.
- Context pattern matches and conclusion reference validation do not strengthen a fact's status. Human and agent review states remain distinct. See [context and conclusions](context-and-conclusions.md) for the new additive artifact contracts and stale-binding validation.

## Large-data rule

Do not inflate the knowledge directory by duplicating large raw archives or existing master JSON payloads. Convert unique CSV/XLSX cells, profile archive members and compressed JSON shapes, and reference authoritative master JSON files by path plus hash.

## Cache invalidation

For experimental PDF runs, check `status` in the result and run-status files before using the data. `records` includes in-scope observations with missing conditions marked in `missing_conditions`. Inspect `pending_scope` for unresolved assignments and `excluded_scope` for a documented reason for exclusion. In-profile results may still need scientific review. Linked electrode firing fields in `conditions` have a `preparation_evidence` object with `method` and `applies_to` page anchors. EIS protocol links are recorded separately in `protocol_evidence`.

Check the preparation step before comparing firing temperatures. When the paper specifies firing the assembled cell, the `assembly_firing_*` fields describe the assembly. A separate comparison specimen can carry its own preparation evidence and gas. A later exposure or operational dwell stays with the test conditions.

Profile changes refresh candidates from cached pages automatically using the profile fingerprint. Use a full rebuild when page extraction, OCR merging, dataset profiling or output schema requires re-reading sources. Path-only moves and newly added sources remain incremental; existing verified facts and decisions are preserved.
