# ASR recovery

## ZIP and directory extraction in 1.1.1

For crowded disks, template matches are supplemented by compact reflections calibrated against the swatch or opposed outer rims in the legend color. The reader looks for repeated independent features to distinguish ribbons and drawing annotations. Neighboring bright maxima may qualify as separate reflections when a darker pixel in the same color separates them. Near the resolution limit some disks remain inseparable. Inspect the original image even when a match is strong. Disk bounds, color bands, corrected centers and repeated zoom views never add to ASR totals.

Nyquist and Bode phase evidence are in measurements.impedance_evidence. Check the sign in axes.y.quantity and the printed Ω or Ω cm² unit before comparing panels. The reader prefers one independently calibrated view of each series, excludes unresolved overlays and keeps purely bounded bands separate. A Nyquist image alone does not supply pointwise frequencies, fitted circuit parameters or ASR. No arc diameter, area normalization or symmetric-cell factor is applied.

For framed primary-PDF images, the local reader uses independently located ticks and numeric labels on both axes. Arrhenius panels require 1000/T and a logarithmic area-resistance axis. Symbols are matched against the sample legend or an explicit This work entry, with a separate SOFC or PCFC context where required. Reported comparison series with citations are excluded. No line interpolation, symmetric-cell division or area conversion is performed.

Review markers in asr_plot_evidence and follow linked_point_id to the printed value when the source, cell, sample, temperature and resistance agree. Conflicting or multiple matches stay unresolved. Durability panels in asr_time_series use hours, temperature and conditions. switch_window denotes unresolved gas assignment near a divider. Categorical gas bars in asr_bars use color-matched fill and require separate, legible category labels. Time series and bars are separate review evidence and are not automatically eligible for screening.

Both routes use the same pipeline. Install requirements-vision.txt. Primary PDFs belong at the root. Keep local author spreadsheets, DOCX and supplementary PDFs under SI/. Unrecognized files are not guaranteed to be parsed. Check the actual source list before remote reading. Select nested papers explicitly when necessary. Do not include SI in the selected paper list.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

The previous run_sofc_archive.py name delegates to the same CLI. No target compositions are required. The ZIP-specific --local-only and --validate-only flags and separate ASR and property exports are retired from this interface. Keep 1.0.4 for replay of older archives. Production rejects DISTILL_PDF_READER. A paper-free CLI probe precedes the first uncached call. Optional --cache-dir enables private reading cache reuse outside the output directory. An unchanged cache may avoid reading, but it is not a guarantee of offline execution.

The only delivered artifact is experimental_results.json. The successful batch retains records, coverage, preparation_steps, pending_scope, excluded_scope, paper_runs and source paths. sources lists input members and source hashes where available. measurement_inventory is embedded. measurements contains the sample map, scalar_observation_ids, points, unlinked_point_ids, table and plot evidence, fitted components, activation energies, conflicts and pending items. Link points by observation_ids. Unlinked points are additional candidates to review for overlap. Never add the point count to the number of records. Distinguish D_tracer and k_tracer from Dchem and kchem. The sample index is conservative. Unsupported and ambiguous series remain open for review.

