# Architecture Decision Records

This directory is the canonical log of load-bearing decisions for
`frictionless-architect`. Each record is a single Markdown file in
[MADR](https://adr.github.io/madr/)-lite format (`NNNN-short-title.md`).

Before this log existed, decisions were scattered across `ARCHITECTURE.md`,
`TECHNICAL.md`, `PROJECT_SPECIFICATION.md`, the constitution files, and the
feature specs. ADRs 0001–0024 were back-filled from those documents on
2026-08-30; the "Date" field of a back-filled record is the decision's original
date where known, otherwise `unknown (pre-dates this log)`.

`PROJECT_SPECIFICATION.md` was retired on 2026-09-26 (constitution v1.3.0). ADR
`Sources` lines that cite it refer to its last version:
`git show 38ff242:PROJECT_SPECIFICATION.md`.

## Keeping it honest

The [`adr-auditor`](../../.claude/agents/adr-auditor.md) agent sweeps the
decision-bearing docs (`ARCHITECTURE.md`, `TECHNICAL.md`, the constitution files,
`specs/**`) and recent commits for choices that were made without a record, for
ADRs that have drifted from their sources, and for conflicting records. It opens
a **draft** PR with `Status: Proposed` stubs and status-line edits — a human
still writes the decision and attests it. Run it before a release (`RELEASE.md`
step 5) or any time you suspect the log has fallen behind.

## How to add one

1. Copy [`0000-adr-template.md`](0000-adr-template.md) to the next free number.
2. Fill in Context / Decision / Consequences. Keep it to one screen.
3. Set `Status: Proposed`; flip to `Accepted` once agreed.
4. When a later ADR overturns this one, set `Status: Superseded by ADR-NNNN`
   and add the reverse link to the new record. Never delete a record.
5. Link the record from the table below and, if it changes the wiki, it is
   already covered by `wiki/sources.yaml` (`architecture` topic globs
   `docs/adr/*.md`).

## Index

Status key: **A** = Accepted · **P** = Proposed (captured from the vision docs,
not yet re-ratified in a spec).

- **A** — [0001](0001-root-is-governance-only.md) — Root is governance-only;
  app code lives one level below
- **A** — [0002](0002-poetry-monorepo-forks-as-submodules.md) — One Poetry
  monorepo for first-party code; forks as `third_party/` submodules
- **A** — [0003](0003-poetry-not-uv.md) — Poetry is the package manager, not `uv`
- **A** — [0004](0004-two-tier-spec-numbering.md) — Two-tier spec numbering
  (`EPIC-` at root, `NNN-` per package)
- **A** — [0005](0005-visualiser-api-ui-split-first-extraction.md) — Controls
  catalog is the first extraction; visualiser API/UI split follows the knowledge graph
- **A** — [0006](0006-prototype-neo4j-reference-only.md) — `prototype-neo4j` is
  reference-only, not a merge source
- **A** — [0007](0007-architecture-model-as-graph-loadable-yaml.md) — Model
  stored as graph-loadable YAML; everything else generated
- **A** — [0008](0008-model-type-is-bare-archimate-name.md) — Model `type` =
  bare ArchiMate 3.2 concept name
- **A** — [0009](0009-c4-diagrams-generated-from-archimate.md) — C4 diagrams are
  generated from the ArchiMate model
- **A** — [0010](0010-load-bearing-skeleton-only.md) — Central model is a
  load-bearing skeleton only (contents extended by 0027)
- **A** — [0011](0011-six-subsystem-decomposition.md) — Platform decomposes
  into 6 subsystems (replacing the 8-component grouping)
- **A** — [0012](0012-adr-as-attested-fsm.md) — ADRs are an attested
  finite-state machine
- **A** — [0013](0013-authorization-separate-from-authentication.md) —
  Authorization is a dedicated policy component, separate from authentication
- **A** — [0014](0014-pii-anonymization-gateway.md) — Mandatory PII/PHI
  anonymization before any LLM processing
- **A** — [0015](0015-machine-readability-first.md) — Machine-readability first:
  all artifacts are structured/executable data
- **A** — [0016](0016-every-change-linked-to-an-adr.md) — Every technical change
  links to an ADR ("why over what")
- **P** — [0017](0017-knowledge-graph-on-standard-ontology.md) — Knowledge graph
  built on a standard ontology (Backstage/C4)
- **A** — [0018](0018-postgres-plus-neo4j-data-layer.md) — Data layer: Postgres
  for metadata, Neo4j for the knowledge graph
- **P** — [0019](0019-opa-rego-policy-engine.md) — Policy engine is OPA (Rego);
  bypass raises managed-drift debt
- **A** — [0020](0020-per-subsystem-uis.md) — Each subsystem ships
  its own UI (`ui/` beside `api/`); no central dashboard (revised from a single
  Vite/Backstage dashboard)
- **A** — [0021](0021-schema-visualiser-cytoscape.md) — Schema visualiser uses
  cytoscape.js + coordinated tables
- **A** — [0022](0022-schema-visualiser-lxml-xmlschema.md) — Schema visualiser
  parses ArchiMate with `defusedxml` ElementTree, validates with `xmlschema`
- **A** — [0023](0023-visualiser-reuses-neo4j-credentials-with-cache-fallback.md)
  — Visualiser reuses Neo4j read credentials; caches payloads offline
- **A** — [0024](0024-single-user-local-mvp.md) — MVP is single-user and locally
  run (explicit scoping compromise)
- **A** — [0025](0025-conventional-commits-scm-versioning.md) — Conventional
  Commits + commitizen; SCM-derived versions; branch model; local/CI gates
  tighten from advisory to blocking once real coverage backs them
- **A** — [0026](0026-fsm-action-endpoints-for-governed-entities.md) —
  Governed-lifecycle entities are FSMs with action-based endpoints
- **A** — [0027](0027-capability-value-stream-and-motivation-spine.md) —
  Capability layer carries a value stream and an explicit motivation spine
- **A** — [0028](0028-relationship-view-refs-not-relationship-fact-node.md) —
  Relationships are edges only; views reference them by identifier list, not a
  `RelationshipFact` node
- **A** — [0029](0029-it4it-as-vendored-touchpoint-model.md) — IT4IT vendored
  as a `third_party/` model, imported at touchpoints via shared `det_id`/`NS`
- **A** — [0030](0030-vendor-oscal-reference-content.md) — NIST/FedRAMP OSCAL
  content vendored as plain tracked files under `third_party/`; `compliance-trestle`
  consumed as a Poetry dependency, not vendored; `oscal-document-workbench`'s
  scripts are ported as native Python, not vendored or depended on
- **A** — [0031](0031-fr016-no-redaction-for-policy-documents.md) — Policy/
  standard document conversion bypasses the PII anonymization gateway
  (`ADR-0014`), scoped to that one ingestion path
- **A** — [0032](0032-archimate-exchange-namespace-3-0.md) — ArchiMate
  exchange files use the `archimate/3.0/` namespace (schema version 3.1);
  any other namespace is rejected loudly
- **A** — [0033](0033-value-streams-per-outcome.md) — One value stream per
  outcome, organised by value recipient (not by role); streams take stages
  over rather than duplicate them
- **A** — [0034](0034-shared-packages-and-llm-provider-config.md) — Shared
  cross-subsystem functionality gets its own `platform/packages/` sibling
  package per concern; first instance is `llm-provider-config`
  (OpenAI/Gemini/Claude/Ollama via `litellm`, global+per-component overrides,
  secrets via OS keychain, never `.env`)
- **A** — [0035](0035-github-roadmap-as-implementation-migration-layer.md) — GitHub milestones,
  issues and releases imported into the Implementation & Migration layer by
  `import_gh_roadmap.py`; generated layer merged by `build.py`, never hand-edited
- **A** — [0036](0036-element-id-prefix-scheme.md) — An element id prefix names
  the element's own ArchiMate type; `art-*` is reserved for genuine `Artifact`
  elements, `DataObject` elements use `do-*`
- **A** — [0037](0037-conversational-model-authoring-architecture.md) — Conversational
  model authoring: new `platform/packages/modelling-specification` package, validation
  logic ported from `build.py`/`render_diagrams.py`, Enterprise Convention Rules in
  `conventions.yaml`, overrides as auto-drafted ADR stubs, new `vs-intent-to-model`
  business wiring
- **A** — [0038](0038-section-b-roles-canonical.md) — The six section-B `BusinessRole`s are
  canonical; GH #45's role-journey list is modelled as `Specialization`s of them; spec 001's
  single "Architect" persona is split into Enterprise, Solution and Security Architect
- **A** — [0039](0039-conversational-solution-modelling-scope.md) — New
  `fn-solution-modelling` (subsystem 2, `sub-library`) edits a Solution Design
  (`do-solution-design`/`store-patterns`), distinct from ADR-0037's `fn-conversational-authoring`
  (enterprise knowledge graph); its new business process Composes into the existing
  `bfn-solution-design`, not a new `BusinessFunction`
- **A** — [0040](0040-bounded-contexts-as-generated-groupings.md) — Bounded contexts
  are generated `Grouping`s + Aggregations from `context:` tags; oversized views
  split per-context with `include_neighbours` to keep cross-context edges; a
  generated context map derives Serving edges between contexts from element-level
  crossings
- **A** — [0041](0041-structured-suggestion-options-in-delta-py.md) — `delta.py` gains
  structured, validated suggestion options ("ways forward") built against today's
  ADR-0037 agent, a deliberate documented deviation from GH #68's filed #140-#151
  breakdown rather than waiting for #142's journey-API rework
- **A** — [0042](0042-maintenance-agents-and-generated-wiki.md) — Maintenance subagents and a
  generated wiki as repo-governance tooling; transitive security floors pinned in each package
  manifest
- **A** — [0043](0043-pii-gateway-detector-library-presidio.md) — `pii-gateway`
  (GH #136) uses Presidio as its detection/anonymization engine;
  third-party `sether`, `scrubadub`, cloud DLP APIs, and regex-only were
  considered and rejected
- **A** — [0044](0044-adrd-dependency-gets-technology-element.md) — A runtime
  dependency decided by its own ADR (not just mentioned in passing) gets a
  Technology-layer `SystemSoftware` element; backfills `sw-litellm`, adds
  `sw-presidio`/`sw-pyarchimate`/`sw-rapidfuzz`
- **A** — [0045](0045-tool-model-separation-for-multi-tenant-use.md) — The model
  root is env-configured (`FRICTIONLESS_MODEL_DIR`/`FRICTIONLESS_THIRD_PARTY_DIR`);
  viewpoint checking and diagram projection move from `.claude/skills/*/scripts`
  into the `modelling-specification` package so it is installable standalone by
  a different repo holding an unrelated model. Amended 2026-12-20: the dependency
  surface splits into a lean model-tooling core plus an `authoring` extra, a
  project-local `[tool.modelling_specification]` config-file source supplements
  the env vars, and `check_derived.py`'s logic moves into the package as a
  `check-derived` CLI subcommand
- **A** — [0046](0046-pii-gateway-engine-error-fail-closed-semantics.md) —
  `pii-gateway`'s engine-error redaction replaces the whole text (the zero-length
  synthetic span was a no-op redaction, the actual bug); `Resolution.ALLOW` is
  rejected outright for that case, `REDACT`/`EDIT` remain available
- **A** — [0047](0047-sanitised-markdown-rendering-for-llm-chat-text.md) — Untrusted
  LLM chat replies are rendered server-side via `markdown` + `nh3` against a fixed
  tag/attribute/URL-scheme allowlist, not escaped-only text or a hand-rolled client-side
  parser
- **A** — [0048](0048-ci-security-scan-topology.md) — CI's security gate is SonarQube
  plus GitHub's CodeQL default setup; Snyk runs local-only (`pre_merge_checks.sh`), not
  in `ci.yml`, after repeated test-quota exhaustion
- **A** — [0049](0049-pluggable-adr-attestation-gpg-first.md) — ADR attestation is a
  pluggable, admin-configurable method registry (FR-006); GPG/OpenPGP detached signatures
  are the first implemented method
- **A** — [0050](0050-adr-conflict-detection-triple-trigger.md) — FR-014 ADR-conflict
  detection runs on three triggers: automatic on submission, on demand, and a weekly
  scheduled audit sweep over the accepted log
- **A** — [0051](0051-derived-relationship-overlay-rendering.md) — Derived-relationship
  overlay (`views.yaml`'s `derived: true`) is render-time-only, drawn as a dashed
  `<<derived>>` arrow, never written back to the model
- **A** — [0052](0052-sample-azure-as-standalone-reference-model.md) — `sample-azure` and
  `sample-gcp` are vendored as standalone reference models for the multi-tenant case, excluded
  from the merge sweep that pulls IT4IT in (ADR-0029); `sample-oscal` (OSCAL + Rego content, no model) is vendored alongside
- **A** — [0053](0053-browser-ui-tests-extend-behave-playwright.md) — Browser-level UI
  tests (GH #119) extend the existing `behave` + Playwright harness already shipped for
  the playground and LLM provider config page, not a new `pytest-playwright` toolchain;
  the visualiser gets a minimal placeholder page pending GH #74
- **A** — [0054](0054-authn-authz-and-tenancy-approach.md) — OIDC token-based
  authentication; RBAC authorization expressed as OPA/Rego policies (ADR-0019);
  Workspace is the tenancy boundary, one owning workspace per model
- **A** — [0055](0055-package-local-diagram-output-path.md) — A context-split view may
  redirect a context's diagram slice into that package's own `specs/diagrams/`, when the
  directory already exists, instead of the central `architecture/model/diagrams/`
- **P** — [0056](0056-api-error-wire-format.md) — Wire format for structured API error
  responses, deferred by `spec.md` but already split between the EPIC-001 contract
  (`problem+json`) and three built routers' plain `HTTPException` shape
