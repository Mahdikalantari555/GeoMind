# GeoMind Remote-Sensing Engine

## Scope

Initial product specialization:
- optical satellite data;
- SAR satellite data;
- multi-temporal analysis and time series;
- change detection.

General GIS capabilities are supporting infrastructure. Advanced hyperspectral and biophysical retrieval are deferred until separately prioritized.

## Sensor/data families

### Optical

The engine should support catalog discovery, asset selection, download, reflectance scaling, QA/SCL masking, band mapping, reprojection/resampling and analysis-ready raster creation. Sentinel-2 and Landsat are priority data families. Cloud and shadow masks must have documented semantics and preserve NoData.

### SAR

The engine should support Sentinel-1 GRD/RTC assets as currently exposed by the data engine, including VV/VH polarization metadata and orbit/processing metadata where available. Do not apply optical cloud masks to SAR. Distinguish GRD from RTC and preserve calibration/terrain-correction provenance.

### Time series

A time-series operation must define:
- target grid and CRS;
- temporal sorting and duplicate-scene handling;
- valid-pixel mask policy;
- missing-observation representation;
- resampling policy;
- temporal aggregation/statistics;
- source scene IDs and acquisition timestamps.

Never treat a missing observation as zero. Never compare misaligned grids without an explicit alignment step.

### Change detection

A change workflow must state input dates/periods, index or variable, mask intersection policy, grid alignment, minimum valid observations and output units. The system should distinguish raw difference, normalized difference and statistically assessed change; do not label a simple difference as a statistically significant change.

## Processing contracts

Every processing tool declares:
- sensor/product compatibility;
- input bands and required metadata;
- units and scale/offset handling;
- CRS/grid/resolution expectations;
- nodata and mask behavior;
- parameter ranges and defaults;
- output type and naming;
- computational/resource estimate;
- provenance and validation checks.

## Technical validation

The user selected technical/numeric validation, not scientific validation. Therefore:
- validate dimensions, transform, CRS, bounds, nodata, data type, expected bands and output file integrity;
- validate numeric finiteness, physical/range constraints where defined and deterministic reference calculations;
- report valid-pixel fractions, mask statistics and missing-data warnings;
- do not claim accuracy, causality, crop stress, biomass, water content or other biophysical truth without appropriate ground/reference data and a separate validation design.

## Reproducibility

Persist exact scene IDs, collection, asset URLs/identifiers, download checksums, software/tool version, parameters, input artifact hashes, target grid, mask policy and output hashes. For time-series outputs, preserve per-observation provenance.

## Test data strategy

Use:
1. small synthetic rasters with known values for unit tests;
2. stable public sample scenes for integration tests where licensing and availability permit;
3. real user-provided data only in clearly labelled acceptance tests, never silently in CI.

CI must not depend on live STAC services for deterministic unit tests. Live catalog checks are separately labelled smoke tests with explicit network dependencies.

## Acceptance scenarios

- Optical scene search and download preserve metadata and scale/offset.
- QA/SCL mask correctly excludes clouds, shadows, cirrus and fill according to product semantics.
- SAR processing preserves polarization and product metadata and does not use optical cloud logic.
- Multi-date rasters align to an explicit target grid and retain missing-observation masks.
- Time-series extraction is temporally ordered and handles duplicate/missing dates.
- Change detection output has expected values on synthetic reference arrays.
- COG outputs pass structural and overview checks; map tiles match expected bounds.
