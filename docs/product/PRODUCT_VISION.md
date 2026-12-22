# GeoMind — Product Vision

## Product statement

GeoMind is a remote-sensing-specialist AI workspace. A user describes an Earth-observation task in natural language; one configurable LLM-driven Agent uses trusted GeoMind tools and, when necessary, generated code inside a restricted sandbox to acquire, inspect, process and explain geospatial data. Results are persisted as project artifacts and can be viewed on a map.

GeoMind is one product, one backend and one execution plane. It offers two levels of interface over the same capabilities:

- **Studio:** the full environment for analysis, project administration, provider configuration, memory/knowledge management, diagnostics and Agent administration.
- **Lite experience:** a deliberately reduced, chat-first web interface with a map and result layers. It is a mode/route within GeoMind, not a separately maintained application or backend.

## Primary user and job

The primary user is a remote-sensing practitioner or researcher who wants to perform geospatial work through conversation without losing control over data, methods, execution and outputs.

Representative requests:
- Find suitable public optical or SAR scenes for an area and period.
- Inspect available bands, masks, CRS, spatial resolution and temporal coverage.
- Calculate an index or run a supported raster operation.
- Compare observations across dates and produce a change layer.
- Extract a time series for a point, polygon or region of interest.
- Explain what was processed, which inputs were used, what failed and where the outputs were saved.

## Product principles

1. **Remote sensing first.** Optical, SAR, time-series and change-detection workflows are the initial domain focus. General GIS operations support these workflows.
2. **Conversation is the primary control surface.** Users should not need to assemble a graphical workflow to perform ordinary tasks.
3. **One Agent, one runtime.** Studio and Lite must not fork planning, tool execution, memory or job semantics.
4. **Tools first, code when needed.** Prefer registered, typed, tested tools. Generated code is a controlled escape hatch, not an unrestricted shell.
5. **Data sovereignty.** Workspace data and artifacts remain in the configured workspace. Only explicitly selected prompt/context is sent to the configured LLM provider.
6. **Memory is a product capability.** Conversation context, project context, user preferences, research documents and execution experience have distinct lifecycles and permissions.
7. **Honest results.** Report provenance, data gaps, validation results and limitations. Technical validation must not be presented as scientific validation.
8. **Progress is observable.** Long-running operations expose durable status, meaningful progress and safe cancellation where supported.
9. **Existing capabilities before new features.** Improve correctness, reliability, usability and documentation before adding major new product surfaces.

## Product boundary

### In scope

- Studio and a reduced Lite web experience.
- Configurable LLM providers and user-selected model.
- One Agent runtime with official tools and secure generated-code execution.
- Local and server deployment, with current single-workspace/single-writer constraints respected.
- Project-scoped conversations, files, layers, jobs and artifacts.
- Multi-layer memory and research-document retrieval with citations.
- Optical, SAR, time-series and change-detection workflows.
- Public data discovery/acquisition from local files, STAC-compatible catalogs and Open-Meteo.
- GeoTIFF/COG and GeoPackage outputs.
- Save and rerun existing declarative/playbook workflows where supported.

### Explicitly deferred

- SaaS and multi-tenant hosting.
- Public developer API/SDK commitments.
- Third-party plugin marketplace or user-supplied executable plugins.
- Multi-agent orchestration.
- Graphical DAG/workflow designer.
- Hyperspectral, biophysical retrieval and advanced physical-model suite as a committed first release.
- Native desktop packaging; the approved Lite interface is web-based.
- Broad vector cartography or a general-purpose GIS feature-completeness claim.

## Success definition

A user can start a project, choose an LLM provider/model, ask a real remote-sensing question, approve only the necessary high-risk actions, observe execution, inspect outputs on a map, return later and continue from project history/memory. The same request semantics and results are available through Studio and Lite, with Studio exposing more administration and detail.

Success is established by reproducible tests and real-data acceptance scenarios, not by the number of implemented tools or a green mock-only UI suite.
