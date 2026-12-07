<h1 align="center">Research Corpus Distillation</h1>

<h3 align="center">Local-first Research Extraction · Project-owned Material Profiles</h3>

<p align="center">
  Turn research documents, tables and datasets into traceable JSON with incremental updates and preserved evidence history.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Repository-Public-405D50" alt="Public repository" />
  <img src="https://img.shields.io/badge/Status-Development%20preview-D99A36" alt="Development preview" />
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
  <a href="#use-your-own-project">Project Profiles</a> ·
  <a href="#outputs-and-trust-boundary">Evidence</a> ·
  <a href="#development">Development</a>
</p>

## Overview

A local-first extraction engine and Codex skill for research corpora, with **project-owned material profiles**.

Separate reusable extraction machinery from domain assumptions. The shared engine reads documents and tables, deduplicates by SHA-256, retains source locations, and refreshes candidates incrementally. Each project defines its source folders, material patterns, property themes, units, evidence requirements, and references to existing master collections.

**Status: development preview.** See [VERSION](VERSION) for the package version. The included battery, alloy and SOFC corpora are synthetic fixtures. Machine candidates are not verified scientific measurements. No research papers, private datasets, credentials, or deployment-specific master pointers are included.

Existing sample-specific measurement reviews can link cross-page conditions and original result locations to a property candidate. Use the [measurement evidence format](references/measurement-evidence.md) for sample IDs and explicit aliases. The [SOFC screening command](examples/sofc/references/screening.md) consumes primary-page rechecks and reports quantitative and qualitative results separately.

## Architecture

```mermaid
flowchart TD
    src["Research documents, tables and datasets"] --> index["Inventory and SHA-256 deduplication"]
    profile["Project profile or SOFC preset"] --> index
    index --> extract["Extract page text and tables; run OCR when needed"]
    extract --> corpus["Corpus index and page-linked evidence"]
    corpus -->|"When experimental PDF reading is enabled"| readpdf["Read original PDF pages and verify each target property"]
    readpdf --> check["Check specimen, measured quantity and units; link test and preparation conditions"]
    check --> out["experimental_results.json"]
    out --> accepted["In scope · missing conditions flagged for review"]
    out --> review["Unresolved scope or excluded · reasons retained"]
```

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
- `openpyxl` and `pypdf` (see `requirements.txt`).
- `rg` (ripgrep) on `PATH`, used to inventory source files. Hidden and ignored files follow ripgrep's default behavior; use explicit, visible corpus folders.
- For automatic scanned-PDF OCR: Windows PowerShell, Windows OCR language support, and Poppler `pdftoppm` on `PATH`. OCR is optional and not exercised by the cross-platform fixture tests.

## Quick start

From the repository root:

```sh
python -m venv .venv
# Activate the environment using your shell's normal activation command.
python -m pip install -r requirements.txt
python scripts/preflight_corpus.py --root examples/battery
python scripts/run_incremental_distillation.py --root examples/battery
```

Inspect `examples/battery/outputs/json/knowledge_distillation/manifest.json` and `evidence_facts.json`. Run the same command again to exercise incremental reuse. These outputs are ignored by Git.

Try the other synthetic profiles:

```sh
python scripts/run_incremental_distillation.py --root examples/alloy
python scripts/run_incremental_distillation.py --root examples/sofc
```

## Use your own project

### Extract experimental results from PDFs

For a folder of SOFC cathode papers, run the following command from the skill directory.

```sh
python scripts/run_incremental_distillation.py --pdf-dir "/path/to/papers" --preset sofc
```

The default reader sends the original pages to the service configured for your signed-in Codex CLI. Set `DISTILL_PDF_READER` to a local reader executable for offline use. The command writes `outputs/json/knowledge_distillation/experimental_results.json` under the input folder. Each admitted observation identifies its sample, property, conditions and source. Check the measurement basis before comparing results and follow both page references for electrode fabrication and EIS settings. Rows with missing comparison fields carry `needs_review`. For another material system, pass a project profile with `--config`.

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

No open-source license has been selected yet. Public visibility alone does not grant an open-source license. Contributions should not import third-party code without recording its license and provenance.

## Optional literature organization subskill

`skills/organize-literature/` combines local PDF classification/naming and verified library intake. It is self-contained: copy that folder alone to your skills directory for standalone use. When the whole repository is installed as `distill-research-corpus`, the parent can load its nested `SKILL.md` before extraction; no separate installation is needed. Choose one installation layout to avoid duplicate discoverable copies.

File organization preserves source files by default. Organization defaults to <project>/literature/{paper,patent,thesis} and maintains literature/literature-ledger.xlsx. Legacy registration supports project CSV/Markdown/JSON adapters; neither mode performs scientific verification. The project's existing registry and corpus source roots remain authoritative. See [the subskill](skills/organize-literature/SKILL.md) for modes and preview/apply commands.

![Literature intake workflow](skills/organize-literature/docs/workflow.svg)

[Standalone literature organizer](https://github.com/zz11ss11zz/organize-literature) · [Usage guide](skills/organize-literature/README.md)

SI is included under paper/ with an SI filename prefix, original attachment format, and a parent-article ledger link.
