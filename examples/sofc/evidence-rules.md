# Sofc evidence rules (demonstration)

The default property catalog writes `property_candidates.json` on each normal run. Each record retains the original page, source path and quote, possible materials, property-specific results and test conditions. Empty lists identify unresolved evidence. All automated matches await sample and value assignment, including apparently complete sentences. A mention of YSZ, a buffer layer, SO2 or chromium does not establish compatibility or tolerance. Check whether ionic conductivity specifically concerns oxygen ions. Preserve separate Cr and SO2 results when both occur. The numerical staging helper remains limited to its explicitly supported primary measurements.

This example is a configuration tutorial, not a validated extraction model or scientific database.

Keep machine output at `source_located_not_human_verified`. Check the original source and the following context before accepting a property:

- `exact_composition`
- `property_definition`
- `unit`
- `temperature`
- `atmosphere`
- `cell_configuration`
- `source_page`
- `normalization_required_vs_applied`

Keep ambiguous or missing context unresolved. Never fill it using the synthetic sample. Material identity and numerical matches are candidates; the listed context is not automatically validated by the extraction engine.
