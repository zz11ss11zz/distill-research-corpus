---
name: distill-research-corpus
description: Extract original experimental measurements and discrete points from papers, figures, author data and SI. Use for ASR, oxygen vacancies, diffusion, surface exchange, conductivity, structure, stability and other configured properties with traceable sample conditions.
---

# Research corpus extraction core

Use this shared engine for document text, OCR, table conversion, hashes, incremental caching and candidate provenance. Material systems, property patterns, source directories and evidence requirements belong in the project, not this skill.

## Select the project profile

1. Read the current project rules and its domain extraction skill when present.
2. Read `config/research-corpus.json`, or the explicitly supplied `--config` path. Do not infer directories or property definitions from another project. A missing or invalid profile is an error, not permission to create a parallel corpus.
3. Read [references/project-profile.md](references/project-profile.md) only when creating or changing a profile. Agree on scientifically meaningful fields and conditions; regex matches remain candidates.
4. For requested PDF classification, naming, deduplication or library registration, use [organize-literature](skills/organize-literature/SKILL.md). It is optional for already prepared corpora and can also run independently. Finish authorized intake before extraction. Do not move unrelated inbox files to clear a check. Run the project's intake preflight when it has stronger requirements.

## Experimental evidence priority

Extract the study's own experimental data first from the original paper and its
authorized supporting information, including author source tables and figure data.
Check the provenance of each series or row, even in the authors' supplements.
Use secondary databases and literature compilations only for supplementary
context and cross-checking. Keep their values and locators separate as compiled
evidence. Never use them to fill a missing original point or override primary data.

When sources disagree, recheck the sample, property, units and test conditions
against the original tables, figure markers, axes and legends. Preserve both
readings and locators. Flag unresolved conflicts or unavailable primary evidence
for review. A numerical match alone cannot justify changing a temperature.

## Run

For a ZIP of SOFC papers named by target composition, use the [automatic property adapter](references/automatic-properties.md)
with the optional vision dependencies. Check which root PDFs are authorized before invoking the strict reader.
Keep supplements local. Use a new run directory and pass only the original archive and output path.

~~~text
python scripts/run_sofc_archive.py --archive papers.zip --output run
python scripts/run_sofc_archive.py --archive papers.zip --output run --validate-only
~~~

Report the recovered series by property, source and condition in `property_points.json`.
Check every paper-property coverage row, review conflicts, unsupported sources and ambiguous marks.
Consult `asr_points.json` for the [baseline ASR workflow](references/automatic-asr.md).
Never sum these overlapping outputs. Keep author fits and exposure series separate from baseline points.
Archive runs infer their own plot and worksheet settings. Do not ask for a plan, choose temperatures or
use prior observations during discovery. Use the reviewed workflow below for unsupported sources or
a separate adjudication. Automatic results remain machine candidates.

For a batch of experimental PDFs, run the normal entry point once. Use the requested project's property catalog. For SOFC cathodes in a bare directory:

~~~text
python scripts/run_incremental_distillation.py --pdf-dir "D:\papers" --preset sofc
~~~

### Codex scheduling

Own concurrency decisions for every batch, including project runs and retries. Do not ask the
user for a worker count. Inspect the amount of new work, PDF size and complexity, free memory,
available CPUs, other running work and known reader limits. Choose the budget for this run.
For a known service cap, shared machine or heavy PDFs, set `DISTILL_WORKER_LIMIT` to your
chosen positive ceiling in the child process environment only. Respect tighter existing limits.
Otherwise leave the ceiling to the resource probe. Use one invocation per input folder and
keep `--workers auto` (the default). Never launch competing writers for one output directory.

The dispatcher computes separate parsing and reading limits. It increases reader concurrency
after successful reads and reduces it after transport errors, including retried rate limits.
Check `experimental_progress.json` during a run and final `scheduling` in `experimental_results.json` for changes and peak
in-flight work. Reassess the budget on retries. Keep the user's verification mode unchanged.
Use a numeric `--workers` override only when explicitly requested.

Keep `--verification strict` as the default. Use `balanced` for selective page review and
`fast` only for screening. For a subset, use `--pdf-source-list` with a JSON array of
root-relative paths and a dedicated output. Inspect `paper_runs`, `summary.review` and
`review_reasons`. A quoted number must match the original value, sample, unit and conditions.
Treat review edits as changes, never as confirmed corrections. For an independent benchmark,
run `scripts/evaluate_extraction.py` using the [reference format](references/output-contract.md#reference-evaluation).

On failure, inspect `failed_sources` and `unfinished_sources`. Retry with the same profile,
reader, output and mode without `--full`. Built-in reading resumes completed page batches.
Do not deliver `experimental_results.last_success.json` as the current run. Check matching
run IDs. Update `DISTILL_READER_REVISION` if the underlying service or adapter changes without
an executable or model setting change.

Use `--pdf-dir <folder> --config <profile.json>` for other catalogs. A configured SOFC project, including a pre-0.6.6 copy of the example, uses its existing `--root <project>` command. Other configured projects can enable `evidence_rules.read_experimental_pdfs` alongside their property catalog. Set it explicitly to false to run only deterministic indexing in project mode. The default reader uses the current Codex CLI login and sends each paper's page images and indexed text to its configured ChatGPT service for extraction and a second source check. To keep processing offline, configure a local reader executable through `DISTILL_PDF_READER`. Select a reader authorized to process the input PDFs.

Deliver `outputs/json/knowledge_distillation/experimental_results.json` after the command succeeds and the run and artifact both show `complete`. It contains records and a coverage decision per PDF and catalog property. A row with insufficient conditions stays in the file with `comparison_status=needs_review` and named gaps. `conditions_present` describes available fields; the measurements are machine-read. The deterministic exports, including `reported_sofc_measurements.json`, are intermediate diagnostics. No hand-prepared answer JSON is required. A failed reader exits nonzero; a retry can reuse previously validated individual PDFs.

Resolve the installed skill directory and Python executable before using these templates:

```text
<python> <skill>/scripts/preflight_corpus.py --root <project> [--config <profile>]
<python> <skill>/scripts/distill_complete_knowledge_base.py --root <project> --inventory-only [--config <profile>]
<python> <skill>/scripts/run_incremental_distillation.py --root <project> [--config <profile>]
```

Use a project compatibility entry point when it is part of an existing intake contract. Inventory preview is useful for a first run or changed source layout; routine additions remain incremental. Preserve source files and byte-distinct editions. Hash-identical files share a source ID with alias paths.

The profile fingerprint invalidates candidate caches when extraction configuration changes. Refresh candidates from cached page text; retain prior fact IDs, verified payloads, and disposition history. Use `--full` only when page extraction, OCR merging, dataset profiling or schema changes require re-reading sources. Never promote machine candidates by changing a status string.

Windows OCR is available through the bundled orchestrator. Unsupported or unreadable sources remain explicit failures; `--skip-ocr` is only appropriate for an accepted incomplete text scope. Table conversion retains cells and archive profiling retains structural metadata, not a claim of semantic understanding.

## Evidence and delivery

For all experimental properties, inspect `measurement_inventory.json`
after a successful batch. Treat a reported property as open until every relevant test series
has been checked. Review sample, measurement definition, protocol, printed values, original
figure panels and locally authorized author tables. Check markers visually and record their
axes, labels and uncertainty before applying the [temperature-series workflow](references/temperature-series.md).
Run the offline companion and its validation mode. Keep alternative readings, fitted components
and out-of-range points separate. Report original and recovered point counts plus unresolved
items. A missing or ambiguous point may never be populated from a fitted line.
All numerical sweeps are point-only. Use explicit experimental pairs or visible discrete markers, including
the author's coordinates for the exact plotted series. Do not supply a temperature list,
pick x locations, sample a curve, fill a gap, or force an estimated temperature to a setpoint.
Read both coordinates after locating markers. Report horizontal and vertical reading uncertainty
separately. Keep ranges, ambiguous marks and inconsistent evidence outside the point list.

For defects, transport, structure, stability and author supplements follow the
[original property workflow](references/original-properties.md). Scan authorized sheets,
tables and SI pages before reporting gaps. Keep δ, vacancy fraction and number density
distinct. Separate Dchem, D*, kchem, k*, total, electronic and ionic conductivity.
Verify axis side, gas step, load and specimen. Preserve time origins and gas-switch states.
Deliver the reviewed plan and original properties output. Use `measurement_series.json` with the reviewed plan for adjudicated ASR/Rp series. Keep automatic results separate.
Use `experimental_results.json` as the underlying evidence. Preserve distinct protocols,
replicates and reported temperatures, including off-grid points. Validate returned markers
against the panel and legend. Flag missed or obscured symbols even when no candidate was
detected. A completed reader run alone does not establish that the figure was digitized.
Keep database conversions, standardized values, interpolation and extrapolation outside
the original point set. Compare with past rankings only when requested. Never target
their values or treat an apparent temperature match as proof of the same protocol.

Inspect `preparation_steps` alongside the measured properties. Preserve specimen identity, chronological order when known, precursor and processing details, and page evidence for each synthesis, electrode fabrication or assembly step. Review named missing fields before using a route to compare specimens.

When reviewing a route, inspect `test_preparation_steps` for characterization-only work and `pending_preparation_steps` for ambiguous purpose. Keep supporting cross-page citations with the relevant observation. Each extraction batch owns only the steps on its assigned physical pages.

For each candidate, identify the measured quantity and its source before assigning a property. A fit can yield several quantities from the same experiment. Use the project's measurement contract to check identity and units, keeping the normalization and component label for each resistance. Record electrode firing conditions under fabrication fields and keep the result's operating temperature separately. Apply a preparation method only when the paper links the specimen, layer and cell configuration to that method. Preserve unresolved assignments for review.

In `experimental_results.json`, `records` contains observations admitted by the project's role and evidence rules. A confirmed experimental observation with incomplete conditions stays there with `comparison_status=needs_review`. Inspect `pending_scope` for unresolved specimen or evidence attribution, and `excluded_scope` for documented non-target subjects and indirect evidence. The coverage rows report the counts for each property. For linked EIS settings, `protocol_evidence` identifies both the methods statement and the passage establishing that it applies to the result.

Classify each result by the specimen or device whose property was measured. Retain a source anchor for that role and a separate anchor for how the property was obtained. Direct observations and quantities derived from the paper's measured data can qualify. Mechanistic interpretations, third-party values and simulations remain outside the experimental results. For electrochemical measurements, bind methods-page conditions to each applicable specimen and protocol, including the AC excitation amplitude when reported. Preserve its unit and any stated RMS or peak-to-peak convention. A DC bias, scan range or perturbation used for another test must retain its own meaning.

For multiple formulations measured together, retain a separate result for each explicit sample–value pairing. A shared condition needs a source anchor for the same test. For conductivity tables, match each complete sample row to the temperature headers before interpreting a value. Preserve the scope of a two-dimensional pore-area observation, its image method and any limits on sample identification. Such an observation can remain useful even when a bulk formulation comparison is unresolved.

For an extraction benchmark, reserve new PDFs before changing rules, run into an empty output directory, then compare results with an independent reading of those files. Compare sample, property, value, unit, test conditions and source location. Report missed source observations, incorrect bindings and spurious results separately, with graph-only and unresolved observations marked explicitly. The pipeline validator checks reproducibility of the export; a successful validation alone does not measure recall.

When joining an ordered substitution series, retain the family formula, composition coordinate and electrode formulation. An active oxide, a composite electrode and an interlayer may yield different results at the same temperature. In thermal expansion tables, keep directional coefficients, reported averages and temperature windows distinct. Keep missing test conditions visible for subsequent comparison review.

For a requested full-property delivery, follow the deterministic run with a source-reading pass over each paper and the entire configured catalog. Open the original PDF, inspect tables and figure insets visually, and distinguish printed numbers from curve estimates. Keep the reader independent of evaluation labels. Record its output separately so program-only, PDF-reader and independently verified yields remain measurable. For each document/property pair write a coverage row with source_sha256, property and status (reported, not_reported, figure_only or unresolved). Write records with source_sha256, physical page, property, sample, value, unit, conditions, evidence and result_kind (scalar, interval, bound or qualitative). Preserve missing conditions and attribution conflicts. Validate the two arrays in the reader JSON with:

~~~text
python scripts/validate_source_reading.py --root <project> --input <source-reader.json>
~~~

This checks source identities, page bounds, the document-by-property matrix and result structure. Compare actual records against independent ground truth to measure scientific accuracy.

Use dimensionally specific condition fields for length, thickness, diameter and area. Preserve approximate or bounded geometry, including qualifiers carried by a methods sentence shared by several rows. Inspect the rendered page when text extraction confuses µm and mm. Store the untouched first-pass file and keep adjudicated corrections as a separate derived artifact.

In SOFC results keep a value interval and its temperature window together. Use individual temperature/value pairs only when their ordering is established. Comparative porosity has a specimen and a comparison role and carries no percentage. Read textual Rp with its reported cell configuration and preserve approximations independently of table values. The SOFC catalog checks an ionic-conductivity value against its own property phrase, and a compatibility claim against its contact partner.

For the SOFC example, inspect \`reported_sofc_measurements.json\` alongside the entire configured property catalog. It includes full-cell power, explicitly bound conductivity peaks and symmetric-cell resistance results. Keep published table normalization and humidity/pressure series separate. Panel assignments inferred from corroborating series carry a condition-assignment label; check the figure axes, markers and gas caption when auditing them. An empty property result requires a source review to distinguish unreported measurements from extraction gaps.

The bundled SOFC profile enables `extract_reported_full_cell_power`. A fresh run produces `reported_power_measurements.json` for explicit full-cell power/temperature series and corroborated single points with a bound cathode, geometry, fuel and oxidant. These are machine extractions. Use the original page for subscripts and glyphs in `formula_as_extracted`. Unsupported wording and graph-only observations remain outside this output.

When a project has existing reviews, join them before reporting missing conditions. Give each reviewed result its catalog property and an explicit sample assignment. Use the same sample ID on the result and on sample-specific method or gas conditions. In tables with multiple compositions, use the row label and stoichiometry. In figures, bind the curve legend, temperature and electrode or cell role. Retain a separate source/page anchor for methods and supplementary material. Record ambiguity when the experiment cannot be distinguished. Use a source-scoped observation ID to link aliases of one physical result. The normal property index includes these bindings under `measurement_links`.

In the SOFC example, configure `primary_page_rechecks` when an experimental master already has measurement-level primary-page rechecks. Run the packaged screening command and its validation mode. Count numerical measurements, qualitative observations, and the primary reason for pending records separately.

For a project with a configured property catalog, read `property_candidates.json` after extraction. The [SOFC example](examples/sofc/evidence-rules.md) retains sample candidates, property-specific test conditions, results, source pages and missing fields for review.

For SOFC formulation screening against project acceptance criteria, use the [published-master screening workflow](examples/sofc/references/screening.md). It joins original-source reviews to published measurement IDs and generates a separate comparable set, pending queue and sample-level hard/bonus assessment.

Every normal extraction also writes `context_checks.json`. Project `required_context` fields are screened using optional `context_patterns`; missing patterns remain `not_configured`. Pattern hits concern only the candidate evidence text, not scientific validity or material-to-value pairing. Unlocated conditions remain open review items, not a claim that the whole paper omitted them.

When a task produces downstream research conclusions, bind each conclusion to current `fact_id` references using `scripts/bind_research_conclusions.py`. Keep source facts, inferences and recommendations explicit; record support, contradiction and background relations without resolving scientific conflicts automatically. Read [references/context-and-conclusions.md](references/context-and-conclusions.md) for profile fields, conclusion input and validation commands. Binding validates references and source bytes, never promotes facts or verifies the conclusion. Do not draft unrequested conclusions or bypass project writing approval requirements.

When reviewing numerical values, record how each value was obtained and which sample and conditions it belongs to. Use [measurement evidence](references/measurement-evidence.md) to capture reported values, graph estimates, interpolation and compilation steps, with separate locators for sample assignment and conditions. Leave ambiguous curve or control assignments pending. Every normal run emits the review index, including candidates with no measurement review.

- Every new deterministic fact remains `source_located_not_human_verified`. Source locations support later checking; they do not establish scientific correctness.
- Domain-specific acceptance, normalization, formal master publication and verification belong to the project's skill and evidence rules. This core does not supply a universal promotion script.
- Do not overwrite prior verified facts, erase decisions, or replace project publishers. Use dated snapshots where the project requires them.
- Validate unique source/fact identities, source coverage, unreadable/OCR/table failures, and referenced master hashes. Completion means the agreed scope passed its applicable checks, not that every property was found.
- Report extracted/reused counts, candidates, aliases, failures and remaining evidence limitations. Sync project indexes/wiki only when required and materially changed.

Read [references/output-contract.md](references/output-contract.md) for artifact or schema changes. Do not generate inspection sidecars.
