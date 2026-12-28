# Measurement evidence

For a paired, property-scoped original measurement, an anchor in another document requires a reviewed `related_sources` entry with the referenced `source_id`, `role` (`supplement` or `primary_result`) and `basis` linking it to this experiment. Pages within one source share its identity. When explicit observation aliases are present, `measurement_evidence.json` includes `unique_measurement_ids` for a deduplicated inventory; apply acquisition, pairing and condition filters before using those IDs in comparisons.

Set `evidence_rules.measurement_reviews` to a workspace-relative JSON file outside the generated output directory. Run the usual incremental distillation. With no review input, the index lists all existing fact IDs as unreviewed. Add one measurement per distinct result, including separate entries for values from the same candidate sentence. Keep stable measurement IDs when revising assignments.

The input object has `schema_version: 1` and a `measurements` array. Each entry has a unique `measurement_id`, an existing `fact_id`, ordered `steps`, and a `pairing`. In each step record a unique local `step_id`, `kind`, verbatim `value` and `unit` strings (use “dimensionless” when appropriate), and an `anchor`. For documents the anchor contains a current `source_id`, one-based `page`, and a specific `locator` such as “Fig. 2b, square markers”. For datasets use the source ID and a locator such as “Measurements!D12”. One step must refer to the candidate page. The validator checks source and page references. Reviewers check figure labels, cells, assignments and arithmetic against the originals.

| Kind | What to record |
|---|---|
| `reported` | Value stated explicitly in the primary source text or table. |
| `graph_read` | Value estimated from a figure. Preserve the reading precision or range in `precision_note`. |
| `interpolated` | At least two earlier step IDs in `inputs`. In `method`, record the coordinates, target, interpolation model and rounding. |
| `compiled` | A secondary source value with its own locator. Link known earlier steps in `inputs`. Empty inputs mean the upstream derivation is unknown. |

Every input step must lead to the last step, which identifies the result. For example, use two graph readings, an interpolation referencing both, and a compilation referencing the interpolation. To retrieve original directly reported values, filter `measurements` for `directly_reported: true`. For a sample-specific query also require `pairing.status: paired` and the appropriate sample, conditions and units. Graph estimates carry `includes_graph_estimate: true` through the chain.

Use individual anchors for the assignment and for each condition. For example:

```json
{
  "status": "paired",
  "sample": "sample B, exposed group",
  "basis": "The legend assigns filled squares to exposed B; these are the markers used for the reading.",
  "anchor": {"source_id": "SOURCE_ID", "page": 4, "locator": "Fig. 2b legend"},
  "conditions": [{"field": "atmosphere", "value": "dry air", "anchor": {"source_id": "SOURCE_ID", "page": 2, "locator": "Methods, exposure protocol"}}]
}
```

If two traces could match, use `status: pairing_unresolved`, give a `reason`, and retain any located conditions. The pairing concerns only the named sample and listed conditions. Review the project's required fields separately. Original fact verification and disposition remain authoritative.

To expose an existing review in `property_candidates.json`, set its top-level `property` to a catalog target key. The join uses `(fact_id, property)` even if the paragraph only refers to a table and the property name is absent. The original candidate and its text-only gaps remain available. Each `measurement_links` entry includes the reviewed result, pairing anchors, and fields still missing from that specific measurement. Reviews with no declared property remain in the measurement index.

Identify sample-specific evidence by placing the same `sample_id` on `pairing`, on the final step, and on each sample-specific condition. To mark two records as reports of the same original observation, supply the same `observation_id` within the primary source and use the same `pairing.sample_id`. The result locator, acquisition, value, unit, property and conditions must agree. Aliases share the lexicographically first measurement ID as their `canonical_measurement_id`; count that ID once. Give independent replicates distinct observation IDs even when their values agree.
