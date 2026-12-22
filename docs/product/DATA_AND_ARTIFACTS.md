# GeoMind Data, Projects and Artifacts

## Workspace as system of record

A workspace/project owns:
- settings and project metadata;
- conversations and Agent runs;
- input assets and ingested documents;
- layer registry and selected AOI;
- jobs and event history;
- generated artifacts and provenance;
- project-scoped memory and retrieval collections.

The current GeoMind gateway documents one active workspace per process and SQLite single-writer serialization. This plan does not authorize changing that invariant.

## Input sources

Approved initial sources:
1. User-selected local files.
2. Public STAC-compatible catalogs and the existing supported catalog integrations.
3. Open-Meteo for weather/context inputs when relevant and supported.

Do not add arbitrary URLs or cloud-provider integrations as implicit capabilities. Every connector has an allowlist, timeouts, response-size limits, retry policy and provenance record.

## File and layer handling

- Layer metadata includes stable ID, title, type, source artifact, CRS, extent/bounds, resolution/transform, band/field metadata and nodata where applicable.
- Raster and vector layers must be distinguishable; do not represent every geospatial object as a raster.
- Layer visibility, order, style and selection are presentation state; source data and derived artifacts remain immutable where possible.
- Layer paths must resolve inside approved workspace roots. Symlinks and relative paths are checked after canonical resolution.

## Output formats

Required initial outputs:
- GeoTIFF/COG for raster results;
- GeoPackage for vector outputs and related tabular/spatial results.

Other formats such as GeoJSON, Parquet, CSV, NetCDF and Zarr are not first-release commitments unless already required by a current API contract. Existing support may remain, but it must not be over-promised.

## Artifact contract

Each artifact should include:
- stable artifact ID and workspace/project ID;
- artifact kind and media type;
- relative storage location;
- SHA-256 content hash;
- size and creation time;
- source run/job and tool/code version;
- input artifact and scene references;
- parameters/configuration;
- CRS, extent, resolution, nodata and band/field schema where relevant;
- validation report and warnings;
- lifecycle state (temporary, completed, failed, retained/deleted).

Artifact creation should be atomic: write to a temporary path, validate, hash, then register and publish. Failed artifacts must not be exposed as completed layers.

## Provenance

Preserve the chain:
`request → conversation turn → run → tool execution → input assets → output artifact → validation`.

For research answers, preserve:
`answer → citation → segment → asset revision → content-addressed object`.

## Backup and migration

Before Lite repository retirement, document and test:
- export of Lite project metadata and source files;
- import into a GeoMind workspace;
- checksum verification;
- preservation of conversation/run history where schema compatibility allows;
- explicit handling of unsupported fields and raster styles;
- rollback and recovery from interrupted migration.

Never overwrite an active destination workspace during import. Require a backup and a new target or explicit safe merge strategy.
