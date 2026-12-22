# GeoMind Product UX — Studio and Lite

## Shared application

Both experiences live in the GeoMind web application and use the same API, project, conversation, map, layer, job and artifact state. The approved Lite target is a web app; native desktop packaging is not part of this consolidation.

## Lite experience

Primary layout:
- conversation list/project switcher kept minimal;
- central chat thread and composer;
- compact map panel that can expand;
- layer/output list associated with the active project;
- visible progress and operation timeline for long-running tasks;
- provider/model selector with basic connection status.

Lite should not expose tool registry editing, system diagnostics, research corpus administration, advanced settings, training/learning labs or workflow authoring. The user asks in natural language; the Agent handles the technical steps.

The map is a result surface, not a requirement to manually configure a GIS project before chatting. When an output is geospatial, the Agent should register it and offer a map/layer preview.

## Studio experience

Studio remains the full professional environment:
- project/workspace management;
- acquisition and data inspection;
- map and layer administration;
- advanced Agent timeline/tool details;
- provider and model configuration;
- research document and memory administration;
- diagnostics, evaluation and training/feedback surfaces already present;
- saved playbook/workflow management where implemented.

Studio is also the place for advanced controls and debugging. Do not add a graphical workflow editor in this roadmap.

## Interaction principles

- The user sees what the Agent is doing, not private chain-of-thought.
- Approval prompts state action, scope, affected data, network destinations and consequences.
- Errors are actionable and do not expose secrets or raw tracebacks.
- A job remains visible after page refresh and can be reopened from project history.
- Map output styling communicates data type, units and nodata; no fabricated visualizations.
- Mobile layout remains usable, but map-heavy tasks may use a compact responsive panel rather than a full desktop split.

## Accessibility and localization

Retain the existing React/MapLibre/i18n direction and RTL support. All visible text must use the established translation system. Keyboard navigation, focus management, screen-reader labels, reduced motion and color-contrast checks are part of acceptance.

## UX acceptance

- New user can start a conversation without learning internal tool names.
- Lite can submit a request, follow progress, approve a risky action, cancel where supported, and inspect the resulting map layer.
- Refresh/reconnect does not lose run state.
- Switching to Studio reveals advanced controls without changing project or conversation identity.
