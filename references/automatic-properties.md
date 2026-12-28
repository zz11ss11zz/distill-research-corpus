# Experimental measurements

## ZIP and directory extraction in 1.0.9

The local reader accepts supported framed I–V–P panels in primary PDFs and title-bound PDF or Word supplements. It requires current density in A or mA per cm², voltage in V and power density in W or mW per cm². Cell labels, sample, temperature and the direction of each printed axis determine the pairing. Each sweep uses visible ink from both ordinates and checks j × V in the plotted units. The relation filters candidates and cannot independently validate them. A visible maximum can miss the true peak near a crossing or an endpoint. Only a unique compatible printed PPD is linked. For normalized relaxation, missing ink remains missing. Separate visible bands may resume across a competitor with an explicit break.

Primary-PDF stability charts can supply visible voltage traces, including vertically aligned cells with a common time axis. ECR curves require a normalized response axis, time in seconds, temperature, and a color legend. The pixel spans are estimates with occlusions left open. They do not supply fitted coefficients or new measured points.

Local SI matching requires the paper's PDF metadata title in the supplement header, with a unique normalized match. The new reader does not infer identity from a filename. It handles selected English-language Rietveld layouts, including explicit equal axes, uncertainty digits and a Word paragraph immediately following the table. It reads the paired oxygen non-stoichiometry and B-site valence layout, own-work deterioration rows with units and a temperature, and selected XPS area/energy tables. Fitted XPS rows retain the sample and printed numeric pair in table order. Do not infer a chemical state from the binding energy. References, computed vacancy energies and ambiguous phases do not supply experimental points.

The additional raster reader targets framed, regular, discrete symbol series. It recognizes linear temperature in °C against electrical conductivity in S/cm and reciprocal 1000/T against separate Dchem and kchem axes with two arrow directions. It expects supported red/dark swatches, distinguishable marker shapes, legible numeric ticks and a caption containing the source sample. It can also use an embedded Word bitmap linked to its adjacent conductivity caption. Dense traces, open frames, missing labels, continuous spectra, overlapping marks and different color conventions may remain unresolved. Always inspect the figures for omissions.

Both routes use the same pipeline. Install requirements-vision.txt. Primary PDFs belong at the root. Keep local author spreadsheets, DOCX and supplementary PDFs under SI/. Unrecognized files are not guaranteed to be parsed. Check the actual source list before remote reading. Select nested papers explicitly when necessary. Do not include SI in the selected paper list.

~~~text
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

The previous run_sofc_archive.py name delegates to the same CLI. No target compositions are required. The ZIP-specific --local-only and --validate-only flags and separate ASR and property exports are retired from this interface. Keep 1.0.4 for replay of older archives. A custom local reader can still be selected through DISTILL_PDF_READER. Optional --cache-dir enables private reading cache reuse outside the output directory. An unchanged cache may avoid reading, but it is not a guarantee of offline execution.

The only delivered artifact is experimental_results.json. The successful batch retains records, coverage, preparation_steps, pending_scope, excluded_scope, paper_runs and source paths. sources lists input members and source hashes where available. measurement_inventory is embedded. measurements contains the sample map, scalar_observation_ids, points, unlinked_point_ids, table and plot evidence, fitted components, activation energies, conflicts and pending items. Link points by observation_ids. Unlinked points are additional candidates to review for overlap. Never add the point count to the number of records. Distinguish D_tracer and k_tracer from Dchem and kchem. The sample index is conservative. Unsupported and ambiguous series remain open for review.

