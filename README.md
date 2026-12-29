<h1 align="center">Research Corpus Distillation</h1>

<h3 align="center">Parallel PDF Extraction · Automatic Scheduling · Traceable Evidence</h3>

<p align="center">
  v1.0.7 recovers ASR, oxygen transport, conductivity and additional measurements from SOFC papers and supporting files. Turn a PDF folder into experimental JSON with samples, properties, test conditions and source pages. Incomplete results stay under review.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Repository-Public-405D50" alt="Public repository" />
  <img src="https://img.shields.io/badge/Version-1.0.7-22795A" alt="Version 1.0.7" />
  <a href="https://github.com/zz11ss11zz/distill-research-corpus/actions/workflows/tests.yml"><img src="https://github.com/zz11ss11zz/distill-research-corpus/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
  <img src="https://img.shields.io/badge/Output-Traceable%20JSON-244652" alt="Traceable JSON output" />
</p>

<p align="center">
  <strong>English</strong> | <a href="README.zh-CN.md">中文</a>
</p>

<p align="center">
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="#overview">Overview</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#inspect-preparation-routes">Preparation routes</a> ·
  <a href="#use-your-own-project">Project Profiles</a> ·
  <a href="#outputs-and-trust-boundary">Evidence</a> ·
  <a href="#development">Development</a>
</p>

## Overview

A local-first extraction engine and Codex skill for research corpora, with **project-owned material profiles**.

Separate reusable extraction machinery from domain assumptions. The shared engine reads documents and tables, deduplicates by SHA-256, retains source locations, and refreshes candidates incrementally. Each project defines its source folders, material patterns, property themes, units, evidence requirements, and references to existing master collections.

**[Version 1.0.7](VERSION)** ships with synthetic battery, alloy and SOFC examples. Scientific use requires checking machine readings against original sources. The package excludes research papers, private datasets, credentials and deployment-specific master pointers.

Existing sample-specific measurement reviews can link cross-page conditions and original result locations to a property candidate. Use the [measurement evidence format](references/measurement-evidence.md) for sample IDs and explicit aliases. The [SOFC screening command](examples/sofc/references/screening.md) consumes primary-page rechecks and reports quantitative and qualitative results separately.

## Architecture

![Research corpus extraction architecture](docs/architecture-en.svg)

```text
Shared core (this repository)
  scripts/                    extraction, OCR, validation, cache preservation
  SKILL.md                    instructions for Codex
  references/                 profile and artifact contracts
          |
          v
Project workspace
  config/research-corpus.json  material system, directories, patterns, masters
  evidence-rules.md            scientific acceptance requirements
  .agents/skills/              optional project-specific workflow adapter
  literature/                 authorized source files
  outputs/json/knowledge_distillation/  generated artifacts
```

The core does not assume a particular project folder name or chemistry. The SOFC-specific measurement staging helper lives under `examples/sofc/`, not in the global extraction core.

## Requirements

- Python 3.11 or newer; the CI matrix targets 3.11 and 3.12.
- Install `openpyxl`, `pypdf`, `pypdfium2` and `Pillow` from `requirements.txt`.
- `rg` (ripgrep) on `PATH`, used to inventory source files. Hidden and ignored files follow ripgrep's default behavior; use explicit, visible corpus folders.
- For automatic scanned-PDF OCR: Windows PowerShell, Windows OCR language support, and Poppler `pdftoppm` on `PATH`. OCR is optional and not exercised by the cross-platform fixture tests.

## Quick start

**Windows distribution** · [Download the v1.0.7 ZIP](https://github.com/zz11ss11zz/distill-research-corpus/releases/download/v1.0.7/distill-research-corpus-v1.0.7.zip) · [中文快速入门](docs/v1.0.7/README.md) · [PDF](docs/v1.0.7/安装与使用说明.pdf) · [HTML source](docs/v1.0.7/安装与使用说明.html)

For the bundled workflow, extract the ZIP and start in `SOFC-1.0.7/`. Open the included HTML guide locally to copy commands. The commands below use the repository root or the extracted `distill-research-corpus/` subfolder.

## ZIP and directory extraction in 1.0.7

For supporting PDFs and Word documents, inspect the unique-title link and each table outcome in `measurements.supplement_inventory`. Fitted XPS rows live in `measurements.supporting_tables`. Calibrated conductivity and ECR markers carry pixel positions, reading bounds and plot-to-point links. See [supported formats and limits](references/automatic-properties.md).

Both routes use the same pipeline. Install requirements-vision.txt. Primary PDFs belong at the root. Keep local author spreadsheets, DOCX and supplementary PDFs under SI/. Unrecognized files are not guaranteed to be parsed. Check the actual source list before remote reading. Select nested papers explicitly when necessary. Do not include SI in the selected paper list.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

The previous run_sofc_archive.py name delegates to the same CLI. No target compositions are required. The ZIP-specific --local-only and --validate-only flags and separate ASR and property exports are retired from this interface. Keep 1.0.4 for replay of older archives. A custom local reader can still be selected through DISTILL_PDF_READER. Optional --cache-dir enables private reading cache reuse outside the output directory. An unchanged cache may avoid reading, but it is not a guarantee of offline execution.

The only delivered artifact is experimental_results.json. The successful batch retains records, coverage, preparation_steps, pending_scope, excluded_scope, paper_runs and source paths. sources lists input members and source hashes where available. measurement_inventory is embedded. measurements contains the sample map, scalar_observation_ids, points, unlinked_point_ids, table and plot evidence, fitted components, activation energies, conflicts and pending items. Link points by observation_ids. Unlinked points are additional candidates to review for overlap. Never add the point count to the number of records. Distinguish D_tracer and k_tracer from Dchem and kchem. The sample index is conservative. Unsupported and ambiguous series remain open for review.

## Inspect preparation routes

Both `--pdf-dir` and `--archive` extract preparation steps from the authors' methods alongside measurements. No extra flag is needed. A step may be recorded even when there is no associated property value. Open `experimental_results.json` and check these fields.

| Field | What to look for |
|---|---|
| `preparation_steps` | Filter `stage` by `material_synthesis` for precursor ratios, pH, drying and calcination, `electrode_fabrication` for ink composition, milling, coating and electrode firing, or `cell_assembly` for casting, pressing, co-firing and current collectors. |
| `test_preparation_steps` | Test contacts, specimen preparation and specimen dimensions. A `record_kind` of `test_specimen_description` supports a description only. Do not infer a fabrication method from it. |
| `pending_preparation_steps` | Operations whose purpose remains ambiguous or conflicting. Review the cited passage before assigning them to a route. |
| `summary.preparation_counts` | Counts by group. Several samples can share operations. Count formulations and measurements separately. |

Set the first line to the actual file path. This PowerShell example reads the existing result locally and shows the group counts, stage counts and first preparation record.

~~~powershell
$file = ".\run\experimental_results.json"
$r = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
$r.summary.preparation_counts | Format-List
$r.preparation_steps | Group-Object stage | Format-Table Name, Count
$r.preparation_steps | Select-Object -First 1 | ConvertTo-Json -Depth 12
~~~

Check `source_path` and `sample` first. Keep batches and controls separate. Within one route, use `sequence` when available. Read `method`, `inputs` and `conditions` for the reported operation, ingredients, heated object, temperature, duration, atmosphere or milling speed. Verify `quote` on the physical PDF `page`. When `status` is `preparation_fields_missing`, inspect `missing_fields`. A `source_quote` entry means the automatic check could not match the passage on that page.

For example, keep powder calcination at 1000 °C for 5 h separate from electrode firing at 1000 °C for 2 h. Where present, check `electrode_firing_temperature_C` and `electrode_firing_duration_h` in `records[].conditions` against the specimen and cell configuration. Verify the measurement temperature separately. Some steps have no reliable link to a measurement. An empty group warrants checking the original methods for omissions.

The following maintenance sections apply to --root projects.

## Use your own project

### Extract experimental results from PDFs

**Parallel extraction is enabled by default.** Submit the whole folder once. Parsing and experimental reading have separate concurrency budgets. Papers can run concurrently while each paper is read in physical page order. Results follow inventory order. A single paper or limited resources may leave only one active worker.

The built-in reader sends indexed text and page images to the service configured for your signed-in Codex CLI. Use it only for papers authorized for that service. For offline work, set `DISTILL_PDF_READER` to a local reader executable. Replace the path below with your PDF folder.

```sh
python scripts/run_incremental_distillation.py --pdf-dir "/path/to/papers" --preset sofc
```

After installing the skill, you can also ask Codex directly.

> Use $distill-research-corpus to read the SOFC cathode papers in /path/to/papers in parallel. Schedule workers automatically, verify every batch, extract all 17 properties and preparation steps, and preserve sample identities, test conditions and page references. Count numeric results, qualitative findings and reasons for review separately.

#### Parallel extraction and verification

| Goal | Options to append to the command above |
|---|---|
| Automatic parallelism with full review | None. The defaults are `--workers auto --verification strict`. |
| Up to four papers at once with selective review | `--workers 4 --verification balanced` |
| Serial troubleshooting | `--workers 1` |
| A subset with isolated output | `--pdf-source-list subset.json --output outputs/pilot` |

For a subset, place `subset.json` in the PDF folder with an array of relative paths such as `["a.pdf", "series/b.pdf"]`. Run one command per output directory. In `experimental_results.json`, a `scheduling.peak_in_flight` above 1 confirms that multiple papers were in flight during reading.

Both folder and `--root` runs default to `--workers auto`. When run directly, the CLI estimates separate parsing and reading limits from pending work, available CPUs and memory. Codex can lower the budget through the per-run `DISTILL_WORKER_LIMIT` environment variable. Existing commands with an explicit positive worker count retain their fixed limit.

Automatic reading gradually adds slots after successful reads. When a paper finishes or fails with a rate limit, connection error or timeout, the dispatcher halves admission down to one slot. In-flight jobs continue. Cache hits do not trigger increases. Pages stay in order within each paper and results follow inventory order. See `scheduling` in `experimental_results.json` for the initial reader count, ceiling, peak in-flight jobs and adjustment reasons. Verification applies only when experimental PDF reading is enabled.

| Mode | Behavior |
|---|---|
| `strict` (default) | Extract and recheck every batch against the source. |
| `balanced` | Read every page. The built-in reader revisits flagged pages and returns changes to specific rows. Ambiguous values, missing conditions, visual evidence, multiple samples and possible omissions trigger review. Unreadable pages or invalid edits trigger full batch review. Initial omissions can survive. |
| `fast` | Screen once with programmatic validation. Every observation remains under review. |

The built-in reader groups up to 12 pages per batch. Custom readers process one whole paper per batch. `paper_runs` reports elapsed time and cache use per paper, plus read time, review time and review triggers for fresh batches. Each verification mode has a separate cache. Changing the worker count reuses validated readings.

The dispatcher rechecks free memory and CPU pressure where supported. Large, long or scan-heavy PDFs consume more of the automatic budget. Follow `experimental_progress.json` for completed papers, failures and changes in concurrency. Timeouts, transient disconnects and rate limits allow up to two retries with backoff.

On failure inspect `failed_sources` and `unfinished_sources`. Repeat the same command without `--full`. The built-in reader resumes validated page batches, while custom readers resume at paper boundaries. A forced refresh invalidates pre-refresh readings for the requested papers before reading begins. The previous complete output is kept separately in `experimental_results.last_success.json`. Use only matching, complete run and result files.

Set `DISTILL_READER_MODEL` and `DISTILL_READER_EFFORT` to pin built-in reader settings. Update `DISTILL_READER_REVISION` when changing an adapter's backing model or an unpinned service default. The first run after upgrading refreshes semantic readings. Changing only the worker limit preserves the cache.

#### Check extraction quality

A printed quote alone cannot certify the numeric value. Check `missing_conditions` and `review_reasons` for unresolved sample, value, unit, bound or temperature evidence. Complex tables can still require review after both passes. `summary.review` records observed token counts and draft changes. Edits alone do not establish accuracy.

```sh
python scripts/evaluate_extraction.py "/path/to/papers/outputs/json/knowledge_distillation/experimental_results.json" reference.json
```

Use an independently reviewed [reference file](references/output-contract.md#reference-evaluation). The report lists unmatched rows, possible mispairings and unexpected results. Only explicitly exhaustive source/property pairs contribute to precision. Pass `--rates rates.json` for a cost estimate when token usage is available.

The extraction command writes `outputs/json/knowledge_distillation/experimental_results.json` under the input folder. Each admitted observation identifies its sample, property, conditions and source. Check the measurement basis before comparing results and follow both page references for electrode fabrication and EIS settings. See `check_results` for all findings and `missing_conditions` for missing fields. For another material system, pass a project profile with `--config`.

### The 17 properties in the SOFC cathode preset

Use the [original property workflow](references/original-properties.md) for all reported points and supplemental tables.

The experimental PDF reader also extracts preparation routes into `experimental_results.json` under `preparation_steps`. Each step identifies its specimen, stage, method, reported inputs and conditions, physical page and source passage. Steps cover material synthesis (including precursor ratios, milling and calcination), electrode fabrication (ink, deposition and firing), and cell assembly. The reported order is retained when available. Missing information or an unmatched source passage is flagged for review. Preparation steps are counted separately from property measurements.

For long papers, the batch containing the page that describes an operation registers that step. Measurement contacts and microscopy specimen preparation appear in `test_preparation_steps`. When the authors give only the shape or dimensions of a test specimen, this group records the description with `record_kind=test_specimen_description`. Steps with unresolved purpose appear in `pending_preparation_steps`. The source quote is preserved and checked against the same physical page with allowance for PDF typography.

For heat treatments linked to a measurement, `preparation_evidence` identifies the preparation and result pages. Electrode-layer firing uses `electrode_firing_*` fields. Firing an assembled cell uses `assembly_firing_*` fields. A link stays under review when the specimen or preparation stage is ambiguous.

With `--preset sofc`, each paper is checked against every property below. Projects define the target quantities and comparison conditions in `evidence_rules.property_catalog.targets`. [SOFC profile](examples/sofc/config/research-corpus.json)

| Property | What is extracted | Default comparison conditions |
|---|---|---|
| Oxygen nonstoichiometry | Measured δ and oxygen content with their published basis | Temperature, gas, method |
| Oxygen vacancy concentration | Separate fraction, number density and molar concentration | Temperature, gas, method |
| Lattice parameters | Measured axes and units | Temperature, method |
| Crystal structure | Space group and symmetry | Temperature, method |
| Operational stability | Aging, poisoning, gas switch and recovery | Temperature, gas, time, load |
| Area-specific and polarization resistance (ASR, Rp) | Distinguish whole-cell, single-electrode and fitted arc resistances. For a ratio or fractional change, identify both source resistances. | Temperature, atmosphere, cell configuration, normalization |
| Electrical conductivity | Conductivity and its ratios, retaining the reported basis, such as total or electronic conductivity. | Temperature, atmosphere |
| Peak power density | Full-cell peak power density and its ratios. The gas assignment must apply to the power test. | Temperature, power-test atmosphere, cell configuration |
| Oxygen surface exchange coefficient | Surface exchange coefficients and their ratios, with the reported coefficient definition. | Temperature, atmosphere |
| Oxygen diffusion coefficient | Diffusion coefficients and their ratios, preserving distinctions such as chemical and tracer diffusion. | Temperature, atmosphere |
| Thermal expansion coefficient (TEC) | Record the coefficient over its stated interval, including the averaging interval for a mean value. | Temperature interval |
| Oxide-ion conductivity | Values and ratios explicitly attributed to oxide-ion transport. Total conductivity alone belongs under electrical conductivity. | Temperature, atmosphere |
| Porosity and pore morphology | Pore fractions, ranges and qualitative microscopy observations. Retain the sampled region for a two-dimensional area fraction. | Specimen layer, measurement or observation method |
| Chromium tolerance | Response to chromium exposure, fractional performance change, degradation rate or time to a specified endpoint. | Temperature, duration, atmosphere, chromium source |
| SO₂ tolerance | Response to sulfur dioxide exposure, fractional performance change, degradation rate or time to a specified endpoint. | Temperature, duration, atmosphere, SO₂ exposure conditions |
| Thermal stability | Phase, microstructural or performance changes linked to heating, a hold, thermal cycling or sustained operation. Examples include transition temperature, degradation rate and cycles to an endpoint. Post-test microscopy with uncertain exposure attribution stays under scope review. | Temperature, duration, atmosphere, load |
| High-temperature compatibility with YSZ | Reaction or new-phase observations, reaction-layer thickness, reaction-phase fraction or onset temperature in contact with yttria-stabilized zirconia. | Temperature, duration, contacting materials and configuration |

Each experimental record retains the material or specimen, test conditions, physical PDF page and supporting evidence. For example, if a paper reports a symmetric-cell Rp and test temperature but leaves division by two unspecified, the result stays in `records` with `comparison_status=conditions_missing` and the normalization listed as missing.

### Configure a project profile

1. Create a project-local `config/research-corpus.json` using an example as a starting point.
2. Set disjoint, workspace-relative source folders in `canonical_roots`. You only need the categories your project uses.
3. Define scientifically appropriate formula, value/unit and theme patterns. The examples are intentionally narrow demonstrations, not complete chemical grammars.
4. Write project-specific evidence requirements and test ambiguous negatives as well as positive examples.
5. Run a preflight and inventory preview, then the incremental orchestrator:

```sh
python scripts/preflight_corpus.py --root /path/to/project
python scripts/distill_complete_knowledge_base.py --root /path/to/project --inventory-only
python scripts/run_incremental_distillation.py --root /path/to/project
```

Use `--config config/another-profile.json` to select a different profile relative to the project root. Different corpora should normally use different `--output` directories. Use the same output for a deliberate compatible profile revision when preserving its prior facts and decisions is intended.

Read [the profile guide](references/project-profile.md), [project integration](docs/project-integration.md), and [the output contract](references/output-contract.md).

## Use as a Codex skill

The repository root is an installable skill (`SKILL.md`, `scripts/`, `references/`, `agents/`). Install the repository with your Codex skill installer. Keep project profiles and evidence rules in each project rather than copying them into the global installation. The optional `.agents/skills/material-corpus` examples show a short project adapter.

You can also run the Python scripts directly without Codex. Keep a version-controlled source checkout for development; deploy tested changes to the installed skill deliberately. Do not assume edits in a clone automatically update an installed copy.

## Outputs and trust boundary

The engine emits a manifest, inventory, deduplication map, document page text, candidate facts, dataset profiles, table conversions and master-collection hash references. PDF page locations and source spans support later auditing; text-file page `1` denotes its extracted text record rather than a physical PDF page.

New facts remain `source_located_not_human_verified`. The profile's `required_context` and evidence reference describe what a reviewer must check; regex screening does not certify those conditions. Existing verified records and decision histories are preserved, not independently re-verified. See [evidence and limitations](docs/evidence-and-limitations.md).

## Context checks and conclusion evidence

Normal extraction now emits `context_checks.json`: project-required fields are screened using optional `evidence_rules.context_patterns`, with explicit missing-match and unconfigured states. Matches concern candidate text only; they do not verify scientific conditions. Existing profiles work without edits.

Bind requested downstream conclusions to actual fact IDs, source hashes, page/span locations and review states. Support, contradiction, background evidence and declared conflicts remain explicit; inferences require a rationale. This checks provenance, not conclusion correctness.

```sh
python scripts/bind_research_conclusions.py --root examples/battery --input conclusions.example.json
python scripts/bind_research_conclusions.py --root examples/battery --input conclusions.example.json --validate-only
```

Run the battery extraction first. For your own project, supply a project-owned conclusion input. See [context and conclusion contracts](references/context-and-conclusions.md) for configuration, states, input format and stale-binding detection.

## Development

```sh
python -m pip install -r requirements-dev.txt
python -B -m unittest discover -s scripts -p "test_*.py" -v
python -B scripts/check_repository.py
```

The GitHub Actions workflow runs the fixture suite and repository checks on Windows and Ubuntu. See [CONTRIBUTING.md](CONTRIBUTING.md) for branch, testing and review expectations, and [CHANGELOG.md](CHANGELOG.md) for changes.

## License

This project is licensed under the [MIT License](LICENSE). Record the license and provenance of any third-party code you contribute.

## Optional literature organization subskill

`skills/organize-literature/` combines local PDF classification/naming and verified library intake. It is self-contained: copy that folder alone to your skills directory for standalone use. When the whole repository is installed as `distill-research-corpus`, the parent can load its nested `SKILL.md` before extraction; no separate installation is needed. Choose one installation layout to avoid duplicate discoverable copies.

File organization preserves source files by default. Organization defaults to <project>/literature/{paper,patent,thesis} and maintains literature/literature-ledger.xlsx. Legacy registration supports project CSV/Markdown/JSON adapters; neither mode performs scientific verification. The project's existing registry and corpus source roots remain authoritative. See [the subskill](skills/organize-literature/SKILL.md) for modes and preview/apply commands.

![Literature intake workflow](skills/organize-literature/docs/workflow.svg)

[Standalone literature organizer](https://github.com/zz11ss11zz/organize-literature) · [Usage guide](skills/organize-literature/README.md)

SI is included under paper/ with an SI filename prefix, original attachment format, and a parent-article ledger link.
