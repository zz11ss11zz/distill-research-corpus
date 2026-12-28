# 1.1.1

Preflight the signed-in Codex CLI once before fresh paper reading. Distinguish sandbox access, invisible login, transport and service errors. The host requests scoped approval. Production rejects reader overrides and incomplete read or review events. Adapter use requires explicit developer test mode. OpenAI reading defaults on for authorized primary papers. SI stays local.

Existing profiles remain compatible. Output adds reader mode, preflight and usage fields. The version and audit contract change the reading cache key. No new dependencies or changes to scientific extraction, scoring, vision, or evidence rules.

# 1.1.0

Separate dense Nyquist and Bode markers by independent rim or highlight evidence and keep the original location when a close pair changes a center. Check the two sides of smooth strokes to reject false disks. Expose trace contact, conditional occlusion and partial color bounds separately. Retain each original line vertex of a qualifying vector ECR panel after independent paint verification. Keep original scalar, screening and SI-local handling rules. No dependencies were added. The version changes the primary reading cache key.

# 1.0.9

The local chart reader handles calibrated current–voltage–power density panels, color-separated ECR fragments, Nyquist symbols and Bode phase markers. It retains independent zoom calibrations, signed ordinates and unresolved band bounds. Power consistency and printed peak comparisons remain separate. Raw chart estimates are excluded from scalar counts and screening. The original reader contract and dependencies are unchanged. The version changes the PDF cache key. Only authorized primary PDFs use the configured reader. Supporting files stay local.

# 1.0.8

Read framed primary-PDF charts locally. Calibrate ASR log and inverse-temperature axes, distinguish study markers from reference legends and keep gas bars and time traces separate. Match visible ECR and cell voltage paths with source pixels, uncertainty and gaps. Preserve earlier SI parsing, avoid fitted-line substitution and retain existing printed observations when chart markers agree. PDF cache identity changes with the engine version.

# 1.0.7

The ZIP and directory entry points now bind supporting PDFs and Word files by a unique paper title. They read supported refinement tables, adjacent Word paragraphs, oxygen non-stoichiometry, average B-site valence, own-work deterioration rates and fitted XPS pairs. The new local plot reader checks tick geometry, units, legends and discrete symbols on supported conductivity and dual ECR panels. It retains the measured pixels, reading bounds and source links. It does not digitize fitted lines.

Profiles and the main records schema are unchanged. Supporting fit rows and plot evidence are additive. New point kinds include lattice_b, lattice_c and B_site_average_valence. Use observation IDs and linked_point_id when comparing evidence. The engine version changes the PDF cache key. A normal run may read the authorized primary PDFs again. Supplements remain local.

# 1.0.6

Existing profiles remain compatible. The reader recipe invalidates prior PDF caches. Consumers of comparison_status must accept the new values described in references/output-contract.md.

Report concrete check results in place of a generic review flag. Keep all missing fields and reasons, including those for records with multiple findings. Context checks now use has_context_gaps and locator_unmatched. Unresolved measurement pairings use pairing_unresolved. Report reason and missing-field counts. Check qualitative quotes and numeric atmosphere labels. Older results require reprocessing to receive these statuses.

# 1.0.5

## ZIP and directory extraction in 1.0.5

Both routes use the same pipeline. Install requirements-vision.txt. Primary PDFs belong at the root. Keep local author spreadsheets, DOCX and supplementary PDFs under SI/. Unrecognized files are not guaranteed to be parsed. Check the actual source list before remote reading. Select nested papers explicitly when necessary. Do not include SI in the selected paper list.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

The previous run_sofc_archive.py name delegates to the same CLI. No target compositions are required. The ZIP-specific --local-only and --validate-only flags and separate ASR and property exports are retired from this interface. Keep 1.0.4 for replay of older archives. A custom local reader can still be selected through DISTILL_PDF_READER. Optional --cache-dir enables private reading cache reuse outside the output directory. An unchanged cache may avoid reading, but it is not a guarantee of offline execution.

The only delivered artifact is experimental_results.json. The successful batch retains records, coverage, preparation_steps, pending_scope, excluded_scope, paper_runs and source paths. sources lists input members and source hashes where available. measurement_inventory is embedded. measurements contains the sample map, scalar_observation_ids, points, unlinked_point_ids, table and plot evidence, fitted components, activation energies, conflicts and pending items. Link points by observation_ids. Unlinked points are additional candidates to review for overlap. Never add the point count to the number of records. Distinguish D_tracer and k_tracer from Dchem and kchem. The sample index is conservative. Unsupported and ambiguous series remain open for review.

# Changelog

## 1.0.4

Extend automatic archive discovery to additional SOFC properties, local supplemental
pages, experimental columns next to predictions, temperature series on dual axes,
vector panels, discrete symbols and labeled conductivity bars. Preserve separate
experimental states, fitted components, conflicting reports and source identities.
Add a coverage checklist and replay for the combined property output. The strict
reader, manifest and reviewed plans keep their existing formats. Run the archive
entry point with the original ZIP and --local-only to rebuild both offline
outputs from a compatible completed strict batch. Preserve earlier outputs first.

## 1.0.3

Add a ZIP entry point for composition-named SOFC papers and a local ASR adapter.
It infers author columns, sample definitions, panel bounds, tick transforms and
filled legend symbols. It exports evidence, alternative reports and review items
separately. The adapter uses optional vision dependencies and a completed strict
PDF batch. No migration or cache reset is required for existing PDF projects.
The automatic ASR output uses its own schema version 1. The reviewed plan format,
property catalog and manifest are unchanged. Reject secondary-source provenance
even when an original reference is present.

## 1.0.2

Extend primary-point extraction to all configured measurements. The SOFC preset now covers
17 properties. Add reviewed supplemental columns, trace-specific axes, time series,
event and preparation links, and separate queues for nonprimary and ambiguous records.

This release includes the 1.0.1 ASR/Rp changes below. Existing project profiles keep
their configured targets. The first run refreshes the semantic reader cache. Previous
results remain readable, but a replay cannot recover text for properties skipped in
an earlier run. Recalibrate any plot plans that used fixed temperatures or search
windows. The observed-point export uses schema 2. The manifest schema stays at 1.0.0.

## 1.0.1

- Extract original ASR/Rp data from reported measurements and discrete markers. Preserve reading uncertainties and keep ambiguous marks separate.

## 1.0.0

- Parallel PDF extraction is enabled by default. Submit a folder once with `--workers auto`. Each paper stays in page order and the final output follows inventory order.
- Check printed numeric evidence separately from quote presence. Keep uncertain sample, value, unit, bound and temperature bindings under review. Preserve repeated source locations.
- Add page-scoped review for the built-in balanced reader, validated page checkpoints, isolated PDF lists, refresh generations, live progress and recovery information.
- Consider CPU pressure, available memory and paper size when admitting work. Retry transient failures and distinguish HTTP status codes from unrelated numbers.
- Record requested reader settings, observed usage and draft changes. Add offline one-to-one reference evaluation with optional pricing.
- Existing profiles remain usable. The first run rebuilds semantic caches. Strict verification stays the default. Project-specific intake, evidence approval and publication remain separate.

## 0.7.1

- Let Codex choose concurrency for each run. Both PDF entry points default to automatic scheduling, with independent parsing and reader budgets and feedback from completed papers.
- Report reader scheduling decisions and transport errors. Keep explicit worker limits and strict verification compatible. Updated reader code refreshes the semantic cache on first use.

## 0.7.0

- Process two PDFs concurrently by default. Set `--workers` to control both local parsing and model reading. Results follow inventory order.
- Keep strict two-pass reading as the default. Add risk-based batch review with `--verification balanced` and review-only screening with `--verification fast`.
- Record paper and batch timings, retry transient reader errors and preserve successful per-paper caches on failure.
- Existing profiles and result arrays remain compatible. This version refreshes semantic readings and keeps separate caches per mode. Changing the worker count reuses validated readings. Local page-text caches remain compatible.

## 0.6.10

- Assign preparation steps to their source-page batch, distinguish test preparation from fabrication, and verify quotes with PDF typography normalization.
- Preserve specimen descriptions and link reported heat treatments to the matching electrode or assembled cell.
- Require an attributable thermal exposure for SOFC thermal stability observations.

## 0.6.9

- Extract page-anchored material synthesis, electrode fabrication and cell assembly steps alongside experimental measurements.

## 0.6.8 — 2026-12-06

- Check the quantity actually reported, its source and its unit against the target property's measurement contract. Keep auxiliary fit and characterization parameters traceable. Distinguish total and component electrode resistances.
- Link electrode firing conditions from the preparation section to results for the matching specimen and cell. Preserve the fabrication and result pages and record unresolved assignments for review.
- Use the figure, specimen and preparation series to distinguish electrodes with the same composition fired at different temperatures. Check whether a reported gas applies to the cell power test before exporting it as an operating condition.

## 0.6.7

- Gate direct experimental records on the measured subject's role and evidence type, with physical-page anchors. Preserve the measurement basis of cathode-containing composites and cells. Bind method-page EIS excitation parameters to results from the same protocol.

## 0.6.6

- Run original-PDF reading and a second property-by-property source check in the default SOFC pipeline. Publish experimental results with evidence, coverage, missing conditions, and per-PDF resume support. The same entry point accepts a plain PDF folder and a property catalog.

## 0.6.5

- Bind explicit cathode operating points and substitution series across electrochemical properties. Retain crystallographic direction, temperature window and method when extracting thermal expansion tables.
- Expose empty direct exports in CLI validation and document an independent source-reading workflow with document-by-property coverage checks.

## 0.6.4

- Bind composition-specific values to shared test conditions, including explicit temperature columns in conductivity tables. Preserve the source scope and image method for regional porosity.

## 0.6.3

- Preserve conductivity intervals, comparative porosity observations and reported Rp with its electrode scope and evidence. Scope SOFC ionic-conductivity and YSZ compatibility candidates to the measured quantity or contact partner.

## 0.6.2

- Recover a sample-labelled temperature/power series through a corroborated panel assignment. Preserve author-reported symmetric-cell ASR and electrical conductivity peaks in the SOFC measurement export.

## 0.6.1

- Extract explicitly bound full-cell peak power observations in the SOFC example, including ordered temperature series. Preserve source hashes, physical pages, formula aliases and acquisition qualifiers. Exclude common PDF temperature encoding artifacts and impedance circuit labels from material candidates.

## 0.6.0 — 2026-12-05

- Connect explicitly scoped measurement reviews, including conditions on other pages, to the property candidate index. Validate reviewed sample identities and identify explicit aliases of an original observation.
- Consume primary-page rechecks through the SOFC screening CLI. Check raw sample/property/value bindings and duplicate references, report quantitative and qualitative counts, and evaluate multi-point measurements under their individual conditions.

## 0.5.1 — 2026-12-05

- Reuse sample-specific measurements and contextual reviews in published SOFC snapshots, verify primary source identities, and distinguish documented source gaps from incomplete bindings. Preserve verified specimen routes, temperature intervals and derived resistance provenance.

## 0.5.0 — 2026-12-05

- Add opt-in SOFC published-master screening: bind samples to reviewed page evidence, retain original measurements and condition gaps, evaluate versioned hard/bonus criteria, and validate a reproducible derived report. Existing extraction profiles and caches are compatible.

## 0.4.1 — 2026-12-05

- Add a profile-defined property review index to the SOFC example. Preserve incomplete quantitative and qualitative evidence with source positions, possible materials and condition gaps. The changed example profile refreshes cached candidates.

## 0.4.0 — 2026-12-05

- Emit measurement acquisition chains and explicitly reviewed sample/condition bindings during incremental distillation. Optional review inputs can reference different pages and data sources.
- Existing profiles remain valid. The additive index is rebuilt from current reviews and retained candidates. Existing page caches, fact IDs and verification decisions can be reused.

## 0.3.1 — 2026-11-02

- Include verified supporting information beside main articles with SI-prefixed filenames and original attachment formats.
- Preserve distinct same-DOI attachments, stable incremental names, and main/SI separation during deduplication.
- Append document type and related-main-article ledger columns, upgrading existing ten-column ledgers without dropping rows.
- Add attachment, duplicate, incremental naming, unresolved relationship and ledger migration regressions.
- Extraction schemas and cache fingerprints remain unchanged.

## 0.3.0 — 2026-11-02

- Bundle the optional, independently usable organize-literature intake subskill.
- Default organization to project/literature/{paper,patent,thesis} with an incremental Excel master ledger.
- Preserve source files, block path conflicts, and retain the legacy project-catalog registration adapter.
- Add offline intake regressions, bilingual documentation and a workflow diagram.
- Compatibility: extraction schemas, engine cache fingerprints and existing project profiles are unchanged. Intake is optional; no source relocation or scientific promotion happens automatically.

## 0.2.0 — 2026-10-10

- Added per-fact `context_checks.json` to normal extraction, with project-owned context patterns, explicit unlocated/unconfigured states and cached-page/span validation.
- Added opt-in conclusion binding with support/contradiction/background relations, inference rationale, preserved conflicts and distinct human/agent/machine review states.
- Validate original source hashes, current fact references and input fingerprints; reject stale binding checks and protect inputs, raw sources and master collections from overwrite.
- Added 13 evidence-audit regressions and a runnable synthetic battery conclusion example; repository checks now exercise binding and stale-input validation.
- Pinned repository text fixtures to LF so the example's byte-derived fact references remain stable across Windows and Ubuntu checkouts; actual corpus identity still follows original source bytes.
- Compatibility: manifest schema remains `1.0.0`, existing fact payloads and IDs remain unchanged, and old project profiles work without context patterns. New audit reports use additive `1.0.0` contracts. Inventory-only and migration staging behavior is unchanged.
- Trust boundary: condition pattern hits do not establish scientific completeness; validated references do not verify conclusions or promote machine candidates.

## 0.1.0 — 2026-09-15

- Extracted a shared research-corpus engine from a project-specific workflow.
- Added project-owned material profiles with source-path boundaries and machine-evidence status validation.
- Preserved verified payloads, existing identities and disposition histories during candidate refresh and migration.
- Added synthetic battery, alloy and SOFC examples, plus an optional SOFC measurement staging helper.
- Added English development documentation and a Windows/Ubuntu fixture-test workflow.
- Kept automatic Windows OCR as an optional host-specific capability; no real-corpus accuracy benchmark is claimed.
