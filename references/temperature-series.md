# Review a temperature series locally

After a successful batch, check measurement_inventory.json. The list of review_candidates
uses the reader's coverage notes as hints. A missing hint does not establish full coverage.
A range, bound, isolated gas-switching state and a temperature sweep are distinct.
Preserve the base output. When reprocessing historical batches use the records and coverage
arrays directly. Run IDs in experimental_run_status.json and experimental_results.json must agree.

## Offline command

    python scripts/extract_measurement_series.py --root PROJECT --batch BATCH --results results --plan BATCH/plan.json --output review/measurement_series.json

Repeat with --validate-only to compare the saved output to an independent replay.
Batch and plan are relative to PROJECT. Results and output are relative to BATCH.
Keep output separate from the original results directory. Install requirements.txt.
Use a new output filename when changing inputs. The command reads only local files.

## Plan

Start with the following skeleton, replacing every placeholder with the reviewed evidence.
Use JSON numbers for temperatures and exact sample and unit strings from the batch.

    {
      "defaults": {
        "property": "ASR", "quantity": "polarization_resistance", "unit": "Ω cm²",
        "series": "fresh symmetric electrode, air", "normalization_required": "unresolved"
      },
      "papers": [{
        "path": "source/example.pdf", "sha256": "PDF_SHA256",
        "series": [{
          "label": "A", "sample": "A",
          "record_ids": ["OBSERVATION_ID_FROM_RECORDS"],
          "conditions": {"cell":"A|SDC|A","atmosphere":"air","source":"p.3, Fig. 2"},
          "notes": "Separate CO2 exposure experiment omitted."
        }]
      }]
    }

Only include matching homogeneous measurements. Check electrode, preparation, gas, sample state,
pressure, method and uncertainty. Supply the entire observation ID or a unique prefix of at least
16 characters. One exact sample, property and measured quantity per series. Use [] for a purely
graphical series. Use only direct reported observations. Never use a customer workbook,
a desired temperature, a regular interval, a fitted curve or interpolation to create points.
Paths to supplements are relative to PROJECT and PDF paths are relative to BATCH.

## Plot geometry

Use a full panel and reviewed legend per trace. The following is example geometry only.

    "plot": {
      "page":3, "figure":"Fig. 2", "scale":5, "crop_pt":[40,250,300,450],
      "panel_px":[100,50,1101,851], "exclude_px":[[116,63,410,151]],
      "x_scale":"1000/K", "x_ticks":[[100,1],[1100,1.3]],
      "y_axis":{"ticks":[[50,0],[850,-2]],"scale":"log10"}
    }
    "trace": {
      "legend":"black square A", "rgb":[0,0,0], "tolerance":60,
      "core_px":8, "min_core_px":10, "max_span_px":21,
      "x_radius_px":8, "reading_radius_px":8, "basis":"marker size and calibration precision"
    }

Use PDFium display points from the top left for crop_pt. Pixel coordinates are relative
to the rendered crop. Exclude only legends or annotations. Never mask individual data
regions to create a temperature selection. Ticks are [pixel, axis value]. Use C, K or
1000/K on x. Use linear, ln or log10 on y with transformed tick values.

The detector searches contiguous filled marker cores across the entire panel before
converting either coordinate. Choose the minimum core above the stroke thickness and
confirm it against the legend. Inspect all candidates against the figure. Reject ambiguous
overlaps. Hollow, unseparated, very small or unusual symbols may be missed. Review manually.
Use reported_range_C and range_evidence only for a documented range conflict after
digitization. Never use a point window or a nominal temperature grid. Earlier plans require
recalibration. Retain both estimated coordinates and their reading uncertainty.

Only use source_table for an author's actual plotted coordinates. Document marker_review
and visible_markers after checking the panel, legend and row mapping. Supply relative path,
sha256, page, figure, sheet, start and end rows, columns [temperature,value,error],
temperature_header, error_header and error_type. Verify the value column matches the label.
Do not combine fitted components into an ASR point.

## Output

Use points for scalar observations. Direct evidence and matching author coordinates
take precedence over a single overlapping graph estimate. The original estimate remains in
alternatives with its own coordinates. Keep reported_intervals and pending separate.
A rejected mark has no assigned ASR. A clear mark outside the reported domain may have a
reading in pending. Neither is a primary observation. Marker absence creates no dummy row.
No expected count follows from axis ticks. A processed plan does not imply that all
measurements in the paper were recovered.
