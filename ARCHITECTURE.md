# Repository Architecture & Topology

Canonical description of how this repository is structured and the target it is being
restructured toward. Read alongside `specs/EPIC-001-governance-platform/spec.md` (the business specification),
`.specify/memory/constitution.md` (the platform constitution), and `TECHNICAL.md`.

**Status:** target adopted; migration in progress (see §8).

The load-bearing decisions behind this document — and the platform's other
decisions gleaned from the specs, constitution, and `TECHNICAL.md` — are now
recorded as individual MADR records under [`docs/adr/`](docs/adr/README.md).
This document remains the narrative; the ADR log is the decision index.

---

## 1. Principle

All application code lives **one level below** the repository root. The root is a thin
**governance / orchestration layer**: vision, constitution, cross-cutting specs,
coordination scripts, submodule pointers, and the CI that fans out to components. It holds
**no application code**.

This is a packaging decision only. The product vision in `specs/EPIC-001-governance-platform/spec.md` — a
Frictionless Architecture & Governance Platform automating APRA CPS 230 / 234 compliance —
is unchanged; its decomposition is the six subsystems of
[ADR-0011](docs/adr/0011-six-subsystem-decomposition.md), modelled in `architecture/model/`. The
"single-user, locally run MVP" target
([ADR-0024](docs/adr/0024-single-user-local-mvp.md)) is treated as an early scoping compromise, not a
constraint on the topology.

---

## 2. Current state

```plantuml
@startuml
title Current state — a flat JSON visualiser (plus a placeholder page) and the extracted platform packages
skinparam componentStyle rectangle

package "frictionless-architect (repo root)" {
  [Governance docs\nARCHITECTURE / TECHNICAL\nNONFUNCTIONALS / RELEASE] as docs
  [.specify/ Spec Kit machinery\n(constitution, templates)] as speckit
  [architecture/model/\ncanonical YAML model] as model
  [scripts/neo4j_schema.py\nseeding CLI] as seedcli

  package "src/frictionless_architect/" {
    [app.py\nFastAPI entry point] as app
    [visualizer/api.py\nJSON router + payload service] as api
    [visualizer/placeholder_page.py\nGET / placeholder HTML (ADR-0053)] as placeholder
    [visualizer/cache.py / config.py] as vsupport
    [visualizer/data_loader.py\nNeo4j read] as loader
    [visualizer/sample_parser.py\nsample_validator.py / namespaces.py\nArchiMate XML -> payload] as parser
    [schema/manager.py\nconstraints, ingest, audits] as schema
  }

  [sample-data/\nArchiMate sample + XSDs + OSCAL] as sampledata
  [tests/ (unit / api / features)] as tests
}

package "platform/packages/ (own lock + venv)" {
  [controls-compliance-catalog\nOSCAL conversion + playground] as ccc
  [modelling-specification\nconversational authoring + model CLI] as ms
  [llm-provider-config] as llm
  [portal\ncomposition host] as portal
  [digital-twin-knowledge-graph\nlibrary, not yet consumed] as dtkg
  [schema-visualizer-api\nspecs-only placeholder] as svapi
  [pii-gateway\nPII/PHI scrubbing, Presidio-backed] as pii
}

[Neo4j] as neo4j

app --> api : mounts router
app --> placeholder : mounts router
placeholder --> api : reads payload
api --> vsupport
api --> loader
api --> parser
loader --> neo4j
parser --> sampledata
seedcli --> schema
schema --> neo4j
portal --> ccc : mounts
portal --> llm : mounts
portal --> pii : mounts
ms ..> model : builds / validates
ms ..> pii : scrubs PII/PHI before every LLM call
svapi ..> api : will extract
svapi ..> dtkg : will consume

note bottom of docs
  Vision = six-subsystem platform (ADR-0011).
  Built  = the visualiser, plus the platform packages listed below.
end note
@enduml
```

**What is built today:**

| Component | Location | State |
|---|---|---|
| Schema visualiser (JSON API + placeholder page) | `src/frictionless_architect/visualizer/`, `app.py` | Runnable: `/schema-payload`, `/schema-payload/refresh`, `/schema-payload/status`, and a minimal placeholder HTML page at `GET /` (ADR-0053). Extracts to `schema-visualizer-api` in §8 step 7 |
| Neo4j schema manager and seeding CLI | `src/frictionless_architect/schema/`, `scripts/neo4j_schema.py` | Runnable operator tooling |
| `controls-compliance-catalog` | `platform/packages/controls-compliance-catalog/` | Policy-to-OSCAL conversion pipeline and playground UI |
| `modelling-specification` | `platform/packages/modelling-specification/` | Conversational authoring service, split-screen UI and model build/render/validate/pipeline CLI; the authoring service's dependencies are an opt-in `authoring` extra and the CLI's model location can also be set via a project-local config file (ADR-0045 amendment) |
| `llm-provider-config` | `platform/packages/llm-provider-config/` | Shared provider/model/credential resolution |
| `pii-gateway` | `platform/packages/pii-gateway/` | Shared PII/PHI scrubbing gateway (Presidio-backed, ADR-0014/ADR-0043); called from `modelling-specification` today |
| `portal` | `platform/packages/portal/` | Composition host mounting the package UIs |
| `digital-twin-knowledge-graph` | `platform/packages/digital-twin-knowledge-graph/` | Library with the read path; the visualiser has not cut over to it yet |
| `schema-visualizer-api` | `platform/packages/schema-visualizer-api/` | Specs-only placeholder |
| Architecture model | `architecture/model/` | Canonical YAML plus generated XML and diagrams |

---

## 3. Target state

### 3.1 Shape

- **Root repo = governance + orchestration only. Zero application code.**
- **First-party components live as packages in a single Poetry monorepo**
  (`platform/`). One tree, per-package `pyproject.toml`, one shared `poetry.lock`,
  independent build/publish.
- **Vendored upstream forks are git submodules under `third_party/`, and only there.**
  They are low-touch (rebased customisation branch, periodic `fork-sync`), so submodule
  pointer-churn is acceptable. Never a submodule for actively-developed first-party code.
- **Each subsystem ships its own UI** ([ADR-0020](docs/adr/0020-per-subsystem-uis.md)) —
  a `ui/` `pnpm` sub-tree beside its `api/`, inside the same monorepo, not a separate repo,
  until JS weight demands `turborepo`. There is no central dashboard package; composition
  is server-composed per role journey, not a client-side shell or Backstage plugins
  (ADR-0020); build tooling for the `ui/` trees remains open (#55). The composition
  host is `packages/portal`: it mounts each package's router under its own prefix and
  owns only chrome, navigation and role landing pages, never feature logic (ADR-0020
  update 2026-10-11, #120).

### 3.2 Target directory layout

```text
frictionless-architect/                 # ROOT — governance & orchestration
├── ARCHITECTURE.md  NONFUNCTIONALS.md  TECHNICAL.md
├── .specify/                            # PLATFORM SpecKit: constitution + epic templates
├── specs/                               # EPIC / cross-cutting specs only  (see §6)
│   └── EPIC-xxx-.../
├── orchestration/
│   ├── compose/                         # docker-compose for Neo4j (+ Postgres / OPA if kept) — target through MVP (ADR-0018)
│   └── scripts/                         # cross-component coordination
├── third_party/                        # git submodules — vendored forks ONLY
│   ├── <archimate-parser-fork>/
│   └── <oscal-tooling-fork>/
└── platform/                            # the Poetry monorepo (the "level below")
    ├── pyproject.toml                   # root project; packages/* as path dependencies
    ├── poetry.lock                      # single shared lock
    └── packages/
        ├── controls-compliance-catalog/     # subsystem 1  (each: api/ + ui/, ADR-0020)
        ├── reusable-architecture-library/   # subsystem 2
        ├── digital-twin-knowledge-graph/    # subsystem 3
        ├── architecture-governance/         # subsystem 4
        ├── conformance-drift-assurance/     # subsystem 5
        ├── modelling-specification/         # subsystem 6
        ├── schema-visualizer-api/           # from today's src/, after step 4 (§8)
        ├── llm-provider-config/             # shared, not a subsystem (ADR-0034)
        ├── pii-gateway/                     # shared, not a subsystem (ADR-0034/0043)
        └── portal/                          # composition host, no feature logic (ADR-0020, #120)
```

Each `packages/<name>/` carries its own `pyproject.toml`, `src/`, `tests/`, `README.md`,
and `specs/` (per-package feature specs — see §6). Not every package is one of the six
subsystems: a capability needed by more than one of them gets its own sibling package
instead of being duplicated per subsystem or dumped in a catch-all `common`
([ADR-0034](docs/adr/0034-shared-packages-and-llm-provider-config.md)); the first
instance is `llm-provider-config` (§4), the second is `pii-gateway`
([ADR-0043](docs/adr/0043-pii-gateway-detector-library-presidio.md)).

### 3.3 Target diagram

Packages as ArchiMate Artifacts realising the subsystems they ship, deployed onto the
shared runtime (`sw-uvicorn-fastapi`/`node-app-server`), in an *Implementation and
Deployment* viewpoint (`architecture/model/` `view-packaging`, GH #55). Generated from
`architecture/model/`, never hand-drawn (constitution Principle X); `node-app-server`
itself is not a member — the viewpoint's allowed-concept list excludes `Node` (see the
view's own comment in `views.yaml`).

[![Packaging](architecture/model/diagrams/implementation/packaging.svg)](architecture/model/diagrams/implementation/packaging.svg)

§3.2 gives the package layout in prose; the generated C4 container view
([`container.svg`](architecture/model/diagrams/c4/container.svg)) gives the logical one.

---

## 4. Subsystem → package mapping

The six subsystems are those of [ADR-0011](docs/adr/0011-six-subsystem-decomposition.md),
modelled in `architecture/model/` (section B). Each package holds an `api/` and a `ui/`
([ADR-0020](docs/adr/0020-per-subsystem-uis.md)).

<!-- pyml disable md013 -->
| # | Subsystem | Home | Build vs wrap | Notes (absorbs, from the old 8-component grouping) |
|---|---|---|---|---|
| 1 | Controls & Compliance Catalog | `packages/controls-compliance-catalog` | **build**, wraps `compliance-trestle` | Policy/standard documents → OSCAL Catalogs and Profiles (AI-assisted Markdown, Trestle round-trip). Consumes the vendored OSCAL reference content; the OSCAL sample-data work belongs here. **First extraction** (§8.1, ADR-0005). |
| 2 | Reusable Architecture Library | `packages/reusable-architecture-library` | **build** | Patterns, blueprints, solution designs, candidate options, and threat modelling of them (old 8.3, the user-facing part). |
| 3 | Architecture Knowledge Graph | `packages/digital-twin-knowledge-graph` | **build**, wraps forked ArchiMate parser | Old 2 + old 6: the intent and twin planes, the forensic ledger, and querying them (traceability matrix, NL-to-graph). Absorbs today's `schema/manager.py`, `sample_parser.py`; port `prototype-neo4j` seeding ideas (§7). |
| 4 | Architecture Governance | `packages/architecture-governance` | **build** | Old 3: option evaluation, impact assessment, ADR generation, conflict detection, attestation sign-off (and its UI). |
| 5 | Conformance & Drift Assurance | `packages/conformance-drift-assurance` | **build**, wraps OPA (ADR-0019, Proposed) | Old 4 + old 5: release-gate control enforcement (CPS 230 / 234), BAU effectiveness monitoring, drift detection, Break-Glass, remediation tickets. |
| 6 | Modelling & Specification | `packages/modelling-specification` | **build** | ArchiMate / C4 / UML modelling and executable-spec generation from the knowledge graph. |
| — | Schema Visualiser API (today's `visualizer/`) | `packages/schema-visualizer-api` | **build** | Extracted after the knowledge-graph scaffold (§8.2, ADR-0005). Its UI composes into `role-ea`'s journey, not a standalone dashboard (ADR-0005/0020, #55). |
<!-- pyml enable md013 -->

**Not packages** — parts of the old grouping that ADR-0011 dropped or dissolved:

- **Specify lifecycle CLI** (old 1.1) — this repo's development tooling (`.specify/`), not a
  platform component. Distinct from subsystem 6's executable-spec generation.
- **Security foundations** (old 8) — RBAC and encryption are platform requirements every
  subsystem meets (`specs/001` FR-016 / FR-017, `NONFUNCTIONALS.md`); scanning the platform's
  own as-built state is an operational NFR (`NONFUNCTIONALS.md` "Security Assessments",
  formerly FR-018); threat modelling as an output is subsystem 2. The concrete authn/authz/
  tenancy approach is [ADR-0054](docs/adr/0054-authn-authz-and-tenancy-approach.md): OIDC
  token-based authentication (`fn-authn-oidc`, carried by the Portal host package); RBAC
  authorization evaluated as OPA/Rego policy (`fn-authz-policy`, owned by Conformance &
  Drift Assurance, ADR-0019); Workspace as the tenancy boundary scoping the Architecture
  Knowledge Graph (`store-akg`), one owning workspace per model.
- **Dashboard** (old 7) — replaced by per-subsystem UIs (ADR-0020).

**Shared packages (not subsystems)** — a capability needed by more than one subsystem
package, built and gated the same way but carrying no subsystem UI obligation
([ADR-0034](docs/adr/0034-shared-packages-and-llm-provider-config.md)):

- **LLM Provider Configuration** (`packages/llm-provider-config`) — resolves which LLM
  provider/model/params and credential a call uses: a global default plus an optional
  per-component override, covering OpenAI, Google Gemini, Anthropic Claude, Ollama and GitHub Copilot via
  `litellm`. Credentials are never written to a repo file or `.env` — they live in the
  OS's native credential store via `keyring` (macOS Keychain / Windows Credential
  Manager / Linux Secret Service), falling back to the provider's environment variable
  (with a logged warning) where there is no keychain, e.g. CI or headless hosts;
  consistent with the single-user local MVP scope (ADR-0024). Exposes a mountable settings page/router, not a
  standalone dashboard; `packages/portal` mounts it once for every package (ADR-0020). First consumer: `controls-compliance-catalog`'s
  `llm_client.py`.

**`third_party/` submodules today** fall into two patterns, decided per submodule rather
than generalised across all of `third_party/` (ADR-0052):

- **Merged into this repo's own model** — `it4it` (ADR-0029): `build.py` loads it alongside
  the first-party YAML, filtered or whole, into one `det_id()`/`NS` pass. A touchpoint model,
  not a demo.
- **Standalone reference/demo models, excluded from the merge sweep by name** —
  `sample-azure` and `sample-gcp` (ADR-0052): each carries its own `elements.yaml` for the
  multi-tenant `FRICTIONLESS_MODEL_DIR` use case (ADR-0045) — "a different repo's own model,"
  not content meant to merge into this one. `model_io.py`'s `_STANDALONE_THIRD_PARTY_MODELS`
  excludes them by name so a generic `third_party/*/elements.yaml` glob doesn't pull them in
  silently.
- **Neither merged nor a standalone ArchiMate model** — `sample-oscal` (ADR-0030, extended by
  ADR-0052): real OSCAL catalog/profile/SSP/POA&M reference content plus Rego policies and
  recorded OPA evidence, consumed by `controls-compliance-catalog` as golden-test fixtures and
  reference material. It has no `elements.yaml`, so the merge-sweep question doesn't arise for
  it today; it would if one were ever added.

A fourth candidate, not yet created: an ArchiMate Exchange Format / `.archimate` parser fork
(consumed by `digital-twin-knowledge-graph`) — confirm the exact upstream before vendoring it,
and decide then which of the above patterns it follows.

**OSCAL reference content** (distinct from the `sample-oscal` submodule above) is also
resolved (see [ADR-0030](docs/adr/0030-vendor-oscal-reference-content.md)): NIST/FedRAMP
reference content (`usnistgov/OSCAL`, `usnistgov/oscal-content`, `GSA/fedramp-automation`) is
vendored as plain tracked files under `third_party/`, consumed by `controls-compliance-catalog`
when it's built; `compliance-trestle` (the catalog/profile authoring and round-trip tool) is an
ordinary Poetry dependency, not a submodule.

`sample-data/` (root) holds first-party fixtures that are **not** vendored forks: generic
ArchiMate/C4 teaching models (`sample-00`–`sample-02`, kept as committed `.puml`/`.svg` per
ADR-0007) and the ArchiMate XSDs (`schema/`). These are deliberately distinct from the
`third_party/sample-*` submodules above — first-party and merged-by-convention rather than
vendored and excluded — not a naming accident (GH #223).

---

## 5. Monorepo tooling

**Poetry** for the first-party Python packages — the tool the repo already uses.
`uv` was evaluated and is **not adopted**: `uv sync` failed repeatedly in this
environment, and there is no benefit large enough to justify migrating a working
build off Poetry. Revisit only if Poetry's monorepo story becomes a real drag.

<!-- pyml disable md013 -->
| Option | Verdict | Why |
|---|---|---|
| **Poetry monorepo** | **Chosen** | Already in use (`poetry-dynamic-versioning`, commitizen, `poetry.lock`). Root `pyproject.toml` aggregates `packages/*` as path dependencies; each package keeps its own `pyproject.toml` and build backend; one shared `poetry.lock`. No migration cost. |
| `uv` workspace | On hold | Faster resolver and a native workspace model, but `uv sync` broke repeatedly here and migrating every `pyproject.toml` + the versioning setup buys little today. Re-evaluate if that changes. |
| `pnpm` + `turborepo` | Later, if JS grows | Right tool once the per-subsystem `ui/` trees + shared UI libs justify a task graph. Nest a pnpm workspace under `packages/*/ui` now; promote only when needed. |
| Meta-repo tool (`meta`, `mu-repo`, `git-subrepo`) | No | Solves polyrepo coordination we are deliberately avoiding for first-party code. |
| Submodules for everything | No | Pointer-commit churn makes day-to-day multi-package dev miserable. Forks only. |
| Nx | No | JS-first; heavier than the Python weight warrants. |
<!-- pyml enable md013 -->

**Multi-package layout under Poetry:** `platform/pyproject.toml` is the root project;
each `packages/<name>/` is a Poetry project depending on its siblings via path
dependencies (`{ path = "../digital-twin-knowledge-graph", develop = true }`). Dynamic versioning
and the commitizen config move to the root and target the whole tree. No build-backend
churn — packages keep the current setup.

---

## 6. Spec numbering (two-tier)

Implemented (ADR-0004, migration step 6, GH #107). Was: flat `specs/NNN-*` across the
whole platform — `001-governance-platform`, `002-neo4j-schema-ui`,
`003-gh-roadmap-archimate`, `004-conversational-model-authoring` (already a `002`
collision with the never-fleshed-out `002-arch-kg-semantics` stub, which was deleted
before it gained any content).

Now:

- **Root `specs/`** holds only **epic / cross-cutting** specs, prefixed `EPIC-`:
  `specs/EPIC-001-governance-platform/` (the business specification),
  `specs/EPIC-002-gh-roadmap-archimate/`, `specs/EPIC-003-conversational-model-authoring/`.
- **Each `packages/<name>/specs/`** restarts its own `NNN-` sequence, scoped to that
  component: e.g. `packages/digital-twin-knowledge-graph/specs/001-knowledge-graph-read-path/`,
  `packages/schema-visualizer-api/specs/001-neo4j-schema-ui/`.
- **Existing specs re-homed:**
  - `001-governance-platform` → `EPIC-001` (it is the platform's business specification
    since `PROJECT_SPECIFICATION.md` was retired — §10 Q6).
  - `002-neo4j-schema-ui` → `packages/schema-visualizer-api/specs/001-*`. That package
    itself hasn't extracted yet (§8 step 7) — the directory holds only `specs/` and a
    `.specify` symlink (below) until then.
  - `003-gh-roadmap-archimate`, `004-conversational-model-authoring` → `EPIC-002`,
    `EPIC-003` respectively: both drive root-level `architecture/model/` tooling, not any
    one package.
- **`.specify/scripts/bash/`** is git-ignored and regenerated wholesale by
  `specify integration upgrade` against whatever `specify-cli` release is current (see
  `.claude/skills/README.md`) — it is never hand-patched, since any edit is both
  uncommittable and gets overwritten on the next regeneration. Instead, each package that
  wants its own `NNN-` sequence carries a tracked `.specify` symlink back to the root
  install (one source of truth, not a per-package copy), and the tracked
  `scripts/speckit-package.sh` wrapper sets `SPECIFY_INIT_DIR` — an override `common.sh`
  already documents — to point a vendored script's repo-root resolution at that package
  directory: `scripts/speckit-package.sh --package <name> <script> [args...]`.
- Root keeps `.specify/memory/constitution.md` as the **platform** constitution;
  per-component constitutions are optional lighter addenda (§10).

---

## 7. `prototype-neo4j` disposition

Branch has: KG model, UNWIND bulk seeding, ArchiMate business/motivation layers,
layer-scoped visualisers, forensic ledger / KG planes. Diverged early → more rewrite than
cherry-pick.

Treat it as a **reference, not a merge source**. When `packages/digital-twin-knowledge-graph` is
scaffolded, port the model + seeding ideas deliberately into the new structure. Tag the
branch `archive/prototype-neo4j` before it rots. Do not block the restructure on it.

---

## 8. Migration sequence

1. Create `platform/` Poetry monorepo skeleton (empty, CI green).
2. **First extraction:** `packages/controls-compliance-catalog`, home of the policy-to-OSCAL
   pipeline (#44) (§8.1).
3. Prove pattern: root CI fans out, workspace lock resolves, tests pass.
4. Scaffold `digital-twin-knowledge-graph`; port `prototype-neo4j` ideas (§7).
5. Vendor confirmed forks into `third_party/` (submodules) + wire `fork-sync`.
6. Re-home specs to the two-tier scheme; patch `.specify` scripts (§6).
7. Extract remaining components as work reaches them — including the visualiser API/UI
   split (§8.2), now that step 4 has delivered the read path it consumes.

The steps are modelled in `architecture/model/` section E as Work Packages, with the
packages each delivers, the Baseline / Transition / Target Plateaus, and the Gaps
between them (GH #65):

[![Migration sequence](architecture/model/diagrams/migration/sequence.svg)](architecture/model/diagrams/migration/sequence.svg)

The order puts each package after the packages it consumes — see the
[packaging view](architecture/model/diagrams/implementation/packaging.svg) (ADR-0005, #60).

**Status:** steps 1–3 and 6 done (#71, #107). `platform/` has its own `pyproject.toml` and
`poetry.lock`; `packages/controls-compliance-catalog` holds the OSCAL playground (two
`/catalog` conversion routes and a page), while the pipeline itself (#44) is unbuilt.
`scripts/platform_checks.sh` gates every package under `platform/packages/` (lock check,
pyright, mypy, pytest at 90% coverage). The pre-commit and pre-merge scripts, the
pre-push hook and CI all call it, and Sonar and Codecov pick up its coverage. The repo
root keeps its own project and lock for the flat `src/` until step 7 empties it.

### 8.1 First extraction — controls-compliance-catalog

The policy-to-OSCAL pipeline (#44) is new code, so it is written straight into
`packages/controls-compliance-catalog` instead of into today's flat `src/` and moved later.
It reads only the vendored framework packs — no dependency on
`digital-twin-knowledge-graph` — so it proves the pattern (step 3) without waiting on
step 4. It needs the `platform/` skeleton (step 1) first.

Checklist:

- [x] Create `packages/controls-compliance-catalog/` with its own `pyproject.toml`, `src/`,
  `tests/`, `README.md`, and `specs/` (§3.2, §6); add it to the `platform/` workspace (#71).
- [x] Re-target `specs/003-oscal-ai-conversion` at this package, re-homed as
  `specs/001-oscal-ai-conversion` (it planned an `/oscal` router in the flat `src/`,
  ADR-0005 → Implementation status 2026-09-24 and 2026-09-28).
- [ ] Build #44 outside-in inside the package: UI with stubs → stubbed API → backend.
- [x] Create `packages/llm-provider-config/` (ADR-0034) and refactor `llm_client.py`'s
  single-provider stub to depend on it for provider/model/credential resolution (#76).
  The mountable settings UI router is built (`create_settings_router`) and mounted by
  `controls-compliance-catalog` at `/settings/llm`; `packages/portal` will mount it once
  for every package (#120).

### 8.2 Visualiser API/UI split (step 7)

Today the visualiser's data API serves `/schema-payload*` from the shared FastAPI app in
`frictionless_architect/app.py`. A separate `placeholder_page.py` router serves a minimal
HTML smoke-test page at `GET /` (ADR-0053); it is not the subsystem UI, and there are no
static files or templates. The planned extraction below keeps the API JSON-only and does not
carry the temporary placeholder forward (ADR-0005).

```plantuml
@startuml
title Visualiser split
skinparam componentStyle rectangle

package "BEFORE  src/frictionless_architect/visualizer/" {
  [api.py  router — JSON only:\n/schema-payload (+/refresh /status)] as before_api
  [placeholder_page.py\nGET / — temporary HTML smoke-test page\n(ADR-0053)] as before_placeholder
  [data_loader.py sample_parser.py\nnamespaces.py (+ schema/manager.py)] as before_kg
  [sample_validator.py\nXSD check — destination undecided] as before_val
  before_api --> before_kg
  before_api --> before_val
  before_placeholder --> before_api : reads payload
}

package "AFTER" {
  package "packages/schema-visualizer-api" {
    [api.py — JSON only:\n/schema-payload /refresh /status] as after_api
    [cache.py config.py\npayload + coverage-merge logic] as after_lib
    after_api --> after_lib
  }
  package "packages/schema-visualizer-ui  (composes into role-ea's journey — #55)" {
    [Vite app\nfetches /schema-payload] as after_ui
  }
  after_ui ..> after_api : HTTP (CORS / dev proxy)
}
@enduml
```

Checklist:

- Move `visualizer/{api,cache,config}.py` + the visualiser's own payload /
  coverage-merge logic + the FastAPI router into
  `packages/schema-visualizer-api/src/`.
- Do not carry `placeholder_page.py` into the API package: it is a temporary smoke-test
  surface, superseded by the real UI when that ships (ADR-0053).
- `data_loader.py` (Neo4j read), `sample_parser.py`, and `schema/manager.py` are
  **not** part of this step — they move to `packages/digital-twin-knowledge-graph`, which
  `schema-visualizer-api` consumes as a path-dependency library, not over HTTP (ADR-0005,
  §4). `namespaces.py` is shared by the parser and the validator and moves with
  `sample_parser.py` (the package already carries its own copy).
- `sample_validator.py` (XSD validation of the sample, ADR-0022) is not placed by
  this plan: it needs a decision on whether it moves with the parser or stays with the
  payload service before the extraction starts.
- Build the UI as a Vite app that calls `fetch('/schema-payload')`, with a dev proxy.
- Add CORS config to the API (same-origin today, so none).
- `tests/api/*` and the visualiser-owned `tests/unit/visualizer/*` move with the
  package; `test_data_loader.py` / `test_sample_parser.py` follow their code to
  `digital-twin-knowledge-graph`.
- Keep the `FRICTIONLESS_ARCHITECT_` env prefix as-is for this extraction; rename is its
  own epic (§9).
- Entry point `uvicorn frictionless_architect.app:app` →
  `uvicorn schema_visualizer_api:app`; update `README.md`.

---

### 8.3 GitHub roadmap layer

The Implementation & Migration layer follows the GitHub roadmap
([ADR-0035](docs/adr/0035-github-roadmap-as-implementation-migration-layer.md)).
`architecture/model/import_gh_roadmap.py` turns milestones into Plateaus, milestone issues
into Work Packages and published releases into Deliverables, writing the committed, generated
`architecture/model/gh-roadmap/`; `build.py` merges it with the hand-authored model. Gaps, the
baseline Plateau and the Triggering between Plateaus stay hand-authored. Run it on demand with
`poetry run python architecture/model/import_gh_roadmap.py` (`--check` reports drift).

## 9. Cross-cutting migration risks

- **`FRICTIONLESS_ARCHITECT_` env prefix + `frictionless_architect` package name** —
  referenced across `config.py`, docs, `.env*`. Any rename is its own epic; do not fold it
  into a component extraction.
- **Splitting the single `pyproject.toml` into per-package projects** (§5) touches the
  commitizen / dynamic-versioning setup and every package's path dependencies.
- **`.specify/` bash scripts** need the `--package` arg before per-component specs work.
- **SonarQube / SonarCloud / Snyk** config (`sonar-project.properties`, `.sonar/`,
  `.sonarlint/`) is single-project — needs per-package `sonar.projectKey`s or a monorepo
  Sonar setup.
- **`tests/features/` (behave)** + `[tool.behave]` + `[tool.pytest.ini_options]`
  `testpaths` are root-absolute — re-home per package.
- **CI** (`.github/`) assumes one package; needs a matrix/fan-out over workspace members.

---

## 10. Open questions

1. Does anything ever leave the monorepo for its own repo, or is "package forever" the
   rule? (Leaning: package forever; split only if a component is open-sourced standalone.)
2. Root `.specify/` as the platform constitution with lighter per-component constitutions
   beneath, or one constitution only?
3. *Resolved (ADR-0020, 2026-09-27):* per-subsystem UI composition is server-composed
   per role journey, neither Backstage plugins nor a client-side shell app. Build tooling
   for each `ui/` tree remains open (#55).
4. Which upstream gets forked for the ArchiMate Exchange Format parser? (OSCAL tooling
   is resolved — see ADR-0030: vendored reference content + a plain `compliance-trestle`
   dependency, not a fork.)
5. Is collaboration-tool decision capture still in scope? *(The PII gateway half is
   resolved 2026-10-04, #56: it is its own `pii-gateway` package — ADR-0014, narrowed by
   ADR-0031; its subsystem home is set in its spec.)*
6. *Resolved 2026-09-26:* `001-governance-platform` becomes `EPIC-001` (ADR-0004, §6).
   `PROJECT_SPECIFICATION.md` was retired instead, so spec 001 is the platform's business
   specification (constitution v1.3.0).
7. Keep `src/frictionless_architect/` importable as an umbrella namespace package during
   the transition, or hard-cut per extraction?
8. *Resolved (ADR-0005):* `schema-visualizer-api` consumes `digital-twin-knowledge-graph`
   as a path-dependency library, not over HTTP, until a second consumer needs that interface.
9. *Resolved (ADR-0005):* `sample_parser.py` is generic ArchiMate ingestion, so it moves to
   `digital-twin-knowledge-graph` (§4) and the API package stays thin.
10. *Resolved (ADR-0005):* the visualiser split moves after the
    `digital-twin-knowledge-graph` scaffold, and `controls-compliance-catalog` — which has
    no knowledge-graph dependency — becomes the first extraction (§8, #60).

---

## 11. Locked decisions

- Restructuring is aligned with the original vision; proceed. Not a pivot.
- Root repo = governance / orchestration, **zero application code**.
- First-party code → **one Poetry monorepo** (`platform/`). Forks → **git
  submodules under `third_party/` only**.
- **Package manager is Poetry, not `uv`** (`uv sync` broke repeatedly in this env).
- **`controls-compliance-catalog` (policy-to-OSCAL) is the first extraction; the
  visualiser API/UI split follows the knowledge-graph scaffold** (ADR-0005).
