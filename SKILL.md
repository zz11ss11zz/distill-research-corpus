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

## Default extraction for a ZIP or directory

For dense spectra inspect point.separation and any previous_pixel before counting changes. Use one symbol per accepted center. Keep visibility.partial_ink bounds and conditional visibility.occlusions outside ECR sample counts. A flattened raster can lose an entire series. Inspect pending for unresolved legends. For pdf_path_vertices verify page_object_index, page_xy_pt, vertex_index and the independently rendered path. Drawing vertices and reading intervals remain chart evidence outside screening.

Version 1.1.1 reads selected SI tables and calibrated marker panels locally. Inspect parent_sha256 and tables_read in measurements.supplement_inventory. Check measurements.supporting_tables for fitted XPS rows, and follow linked_point_id from plot_evidence to points before counting. Preserve uncertain temperatures, weak signals and unsupported files as such. See [the output contract](references/output-contract.md).

Inspect measurements.ivp_evidence for paired visible current density, voltage and power density. Compare the measured power axis with check_jV and any printed reference. Inspect measurements.impedance_evidence for sign, axis units, zoom provenance, isolated symbols and unresolved bands. Do not infer resistance from a plotted arc, assign frequencies to a Nyquist series, replace a marker with a fitted line or interpolate an occlusion. A color fragment may resume after a gap. Respect break_before, bounds and the original pixels.

Check measurements.asr_plot_evidence for source-matched ASR temperature markers, asr_time_series for durability markers, asr_bars for gas categories and curve_evidence for visible ECR and voltage trace estimates. Respect breaks, check the original legend, and keep time, temperature and gas-switch measurements separate. Do not combine alternative readings into additional experimental measurements.

Use the bundled SOFC preset unless another catalog is requested. Do not ask for a material list, a formula filename, or a measurement plan. Use Python 3.11/3.12 with requirements-vision.txt installed.

### Production paper reading and approval

1. OpenAI paper reading is ON by default for the primary PDFs selected for this extraction. Briefly disclose the number of primary PDFs, the destination (OpenAI model service), and the data (page text and images). Keep SI local. Honor local-only restrictions and the current user's authorization. Reuse valid approval for this scope without asking again. If authorization is unclear, ask once for this batch before transmitting paper data. Never assume a package author's consent applies to someone else's papers.
2. Use the original signed-in Codex CLI. Run the normal command below. On the first uncached model call the built-in check validates version, login and a paper-free OK turn with the same isolated CLI flags. A fully cached run needs no model probe. Do not launch an extra probe by default.
3. On `permission_required`, the host agent must proactively request normal platform approval for the narrowly scoped retry, including runtime access and the selected OpenAI transfer. On `login_unavailable` first check whether the sandbox hides the login using a scoped, approved `codex login status` check. If it does, request the scoped extraction retry. If genuinely signed out, direct the user to sign in securely. Do not request credentials in chat. A service denial, quota issue or timeout does not justify local elevation.
4. After approval retry the original entry with the same sources and strict settings, a fresh output and any valid private cache. Retain prior failures. Keep the child read-only. If approval is denied, unavailable, or the retry fails, stop and report the error code and stage. Never bypass host approval or alter sandbox settings permanently.
5. Never create, substitute or invoke a custom reader for production, set DISTILL_PDF_READER, enable developer test mode, hardcode observations, modify source or caches to pass checks, or repackage a draft as verified. If an override already exists, report it and use the standard CLI only within the authorized scope. Never switch a local-only job to remote processing.
6. Before returning results require exit 0, status complete, reader_mode codex and summary.review.reader.backend codex. For fresh calls check preflight, completed calls, verification and usage_status. Report missing usage or unknown model honestly. Exclude test_only results from production. See [reader checks](references/reader-checks.md).

### Run extraction

Place papers at the input root, supplements in SI/. Nested PDFs and common SI filenames default to local supplements. Check the input layout and use --pdf-source-list with only authorized root-relative primary paths for nested papers. Explicit lists override PDF classification and exclude every unlisted PDF. Use a fresh output directory. Choose one command.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

Relative output paths resolve from the PDF folder or ZIP parent. Return only experimental_results.json after exit code 0 and status complete. Both commands run sample inference, plots, table and SI recovery, reconciliation and conflict checks automatically. Read records and measurements together. Follow observation_ids from measurements.points to records. Do not add overlapping counts. Inspect unlinked_point_ids, pending, conflicts and supplement_inventory. The scalar_observation_ids index includes all numerical scalar records, even if no sample label was resolved. Keep measurements, conditions, original evidence, temperatures, uncertainties and controls separate. Keep visible curve estimates in curve_evidence and never fill missing measurements from a fitted line. Machine readings require source review.

Use --workers auto and --verification strict by default. Use --cache-dir outside the output only when keeping a private reading cache is appropriate. Without this option staging and cache are temporary. Do not deliver intermediates or run additional export scripts for the default request. See [extraction details](references/automatic-properties.md).

## Separate project maintenance mode

Only when explicitly managing an existing configured corpus with --root, use the project procedures below.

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

In `experimental_results.json`, inspect `records` for in-scope observations, `pending_scope` for unresolved attribution and `excluded_scope` for non-target subjects or indirect evidence. Check `comparison_status` and both detail lists (`review_reasons`, `missing_conditions`). Missing fields, including those on unverified qualitative paraphrases, can give `conditions_missing`. From 1.0.6 onward, report concrete findings from `check_results` and preserve both detail lists. Never collapse findings into a generic review status. Competing scalar readings give `source_conflict`. Treat `auto_verified` as a machine check only. See references/output-contract.md for limits. Coverage reports counts per property. For linked EIS settings, `protocol_evidence` identifies the methods statement and the passage establishing applicability.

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
