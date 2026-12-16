# Original experimental property workflow

Use the current SOFC preset for a fresh batch. Custom profiles keep their own catalog.
For an older batch check coverage against the current preset. A replay can add new
table or plot readings, but cannot recover content never extracted from the text.
Keep the original batch immutable. Use the normal two-pass reader for a fresh text review
only when authorized. Never upload extra supplements as a side effect.

## Offline review

    python scripts/property_observations.py --root PROJECT --batch BATCH --results results --plan BATCH/plan.json --output review/original_properties.json

Repeat with --validate-only. Batch and plan are relative to PROJECT. Results and output
are relative to BATCH. Use a new output name when changing inputs. The plan has a papers
array. Each item has path (relative to BATCH), sha256, optional series and supplements.
Hash original files before binding. Each supplement has path (relative to PROJECT),
sha256 and optional bindings. First omit bindings to inventory every supplied worksheet,
DOCX table, CSV/TSV and SI PDF page. Review candidate labels, legends and units. PDF
pages with tables require visual inspection, including scans and continued tables.
Reconcile all files referenced by the paper. Explicitly list missing, inaccessible,
unreadable and review-only material. This step never downloads files.

## Reading rules

- Use only the paper's actual measured pairs, explicitly associated author coordinates
  and independent markers. Preserve formula, physical specimen, protocol, phase, method,
  normalization, pressure direction, gas, temperature, time and source. Never sample a line,
  error bar, fit, prediction, database conversion, interpolant or standardized series.
- Preserve the author's measured δ, oxygen content and vacancy definitions. A formula
  suffix, oxygen loss, XPS area fraction, formation energy or model prediction cannot
  establish vacancy concentration. Record room temperature literally unless quantified.
- Keep Dchem, D*, Dself, bulk diffusion, kchem, k*, total, electronic and oxide-ion
  conductivity separate. Preserve dimension, pressure step, ECR or isotope method,
  specimen and heating direction. A fitted coefficient at an actual test condition may
  be retained as author-derived. A free point along its Arrhenius line is never admissible.
- Retain σT, ln(σT), normalized changes and area-specific quantities in their own basis.
  Do not silently reinterpret them as σ. If a transformation is ambiguous, withhold the
  number and identify the issue. Inspect both axes and color arrows on dual-axis plots.
- Preserve aging, poisoning and recovery events separately with original time base, dose
  and load. An activity duration or firing temperature is not a test coordinate. Use
  preparation_candidate_ids only for review. Check stage, source and specimen before
  accepting any link. Do not propagate one route to unrelated samples.

## Reviewed inputs

For each series include sample, property, basis, unit, axis_label, axis_side (left/right),
origin "experimental_markers", evidence, conditions, plot and trace. See
[panel geometry](temperature-series.md). Both axes are read only after marker detection.
Set quantity and record_ids to bind a matching reported text series after verifying its
protocol. The graph's original coordinates remain in alternatives. An isolated glossy
symbol with a white highlight may use isolated_glossy_symbols true and highlight_filter_px
3, 5 or 7 on its trace. Inspect the original marker first. Never use this for touching
symbols or parallel curves. Use signed_axis true for a documented signed quantity.
For time, pressure or other sweeps replace x_scale with independent_axis, for example
{"name":"elapsed_time","unit":"h","scale":"linear"}. Its ticks are in the stated
coordinates. Never enter a requested grid or per-point search windows.

For a reviewed workbook binding use one-based columns and literal header checks. Example:

    {"sheet":"Fig_A","header_row":2,"header_checks":{"A1":"Sample A","A2":"T (°C)","B2":"Measured δ","C2":"SD"},
     "sample":"Sample A","property":"oxygen_nonstoichiometry_delta","basis":"delta","unit":"1",
     "x_name":"temperature_C","x_col":1,"value_col":2,"error_col":3,"error_type":"SD",
     "conditions":{"method":"thermogravimetry"},"origin":"author_measurement","locator":"Fig. A"}

Do not bind a mixed-sample column without a unique verified block. Include the sample
header, coordinate and value labels. Formulas and unresolved pairs stay pending.
For DOCX tables supply physical table number, exact preceding caption, sample_headers,
origin, conditions and property. Use layout rows with sample_col, value_col, header,
basis and unit for labeled scalar rows. Layout structure supports explicit cubic
a = b = c refinement rows and space-group symbols. Other layouts require review.

## Reading the output

observations.points is the text index. Check basis, evidence, status and missing_conditions.
Intervals, qualitative claims, components and ratios stay separate. time_and_exposure links
observations to protocol metadata. series contains calibrated traces. supplements holds the
full inventories and approved bindings. Report the number of graph-only observations,
matching alternatives, table rows, pending marks and limitations separately. Counts across
channels can overlap. Never sum them without source, specimen and protocol reconciliation.
Review every retained point against its original figure or table before scientific use.
