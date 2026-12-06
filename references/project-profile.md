# Project material profile

Use `config/research-corpus.json` by default; `--config` selects another JSON file. Paths inside the profile must be relative to the supplied project root and remain within it. No material system is assumed by the core.

Required fields:
- `schema_version`: `1`.
- `canonical_roots`: a nonempty mapping of `paper`, `thesis`, `patent`, or `dataset` to disjoint source directories. Only present categories are required.
- `formula_pattern`: a case-sensitive Python regex for candidate material identities; validate against realistic formulas, abbreviations and non-material words.
- `value_unit_pattern`: a case-insensitive Python regex for candidate values and units. It does not pair a value with a material automatically.
- `evidence_rules.candidate_status`: exactly `source_located_not_human_verified`.

Optional fields:
- A target in `evidence_rules.property_catalog.targets` can define a `measurement_contract`. List its accepted `quantity_ids` and map each ID to its allowed `numeric_dimensions`. An empty list admits qualitative observations for that ID. For a project-specific unit, use `unit:<literal>`. The optional `definition` describes what was measured and which related quantities require separate treatment. The SOFC example defines these contracts for all twelve properties.
- For contracted properties, each reading supplies `measured_quantity` and a physical-page anchor in `quantity_evidence`. Use an identified component quantity for an individual impedance arc and keep the component in the conditions. A phase identification after thermal exposure can support a stability observation. The lattice spacing used in that identification remains supporting evidence.
- `quantity_relations` can require two separately identifiable operands for a ratio or fractional change. The SOFC profile requires both resistance measurements, their source anchors and the operation. A dimensionless pressure exponent has no such operands. The optional `excluded_quantity_label_pattern` flags a conflicting label in the source quantity definition.
- With `atmosphere_protocol: "cell_power"` on a target, a reported gas needs source text tying it to the power measurement or explicitly to the shared test protocol. Inspect `pending_protocol_conditions.atmosphere` for gas descriptions that apply to another protocol or whose applicability remains unresolved.
- `evidence_rules.experimental_scope.accepted_subject_roles` lists the material and device roles in the requested experiment. Supply a `description` to explain role boundaries to the reader. The role describes the subject of each result; components mentioned in a test fixture can have different roles for different results on the same page. The SOFC example includes cathode materials, composite cathodes, symmetric cells and full cells.
- `material_system`: descriptive domain label.
- `keyword_groups`: theme name to case-insensitive Python regex, used to screen candidate sentences/table rows.
- `inbox`: pending intake directory; project-specific preflights may impose additional rules.
- `evidence_rules.reference`: existing project-relative evidence instruction file; read it for acceptance work. `required_context` lists domain-specific context to verify. These instructions are recorded in the manifest, not automatically certified by regex matching.
- `evidence_rules.context_patterns`: optional required-field name to case-insensitive regex mapping. Normal extraction screens these against each candidate's evidence text and reports unlocated/unconfigured fields in `context_checks.json`. The reserved `source_page` field uses cached page/span checks. Read [context and conclusions](context-and-conclusions.md) when configuring checks or binding downstream claims; neither operation certifies scientific correctness.
- `master_sources`: list of existing collection descriptors. Each has `path`; optionally `pointer` and `pointer_keys` select a current snapshot from a JSON pointer document. `existing_index_type` preserves a unique collection of that database type from the output's existing master index and checks its hash.

Test the profile on a small isolated corpus before processing production. Include relevant positives, confusing negatives, unit/condition variants, changed-profile cache refresh, and retained verified evidence. A chemistry-specific profile requires its own scientific validation; passing parser tests alone does not establish recall or accuracy.
