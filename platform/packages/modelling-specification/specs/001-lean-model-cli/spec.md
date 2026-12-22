# Feature Specification: Lean Model Tooling Dependency & End-to-End CLI

**Feature Branch**: `wip/lean-model-cli`

**Created**: 2026-12-20

**Status**: Draft

**Input**: User description: "Combine GitHub issues #237 (Ship model tooling as a lean, single
downstream dependency) and #238 (Add repo-local configuration and an end-to-end model CLI) into
one feature. Split the model build/render/validate/viewpoints/C4 dependency surface from the
conversational-authoring web/LLM stack so a downstream consumer installs one lean dependency; add
a project-local config file (CLI flag > env var > config file > default) extending ADR-0045; add
an end-to-end pipeline subcommand and expose viewpoint and derived-relationship checks as CLI
subcommands. Issue #145 (move model-archimate scripts into modelling-specification) is closed as
superseded by ADR-0045 for the scope it listed (validate/viewpoints/PlantUML); moving
check-derived's logic is new work tracked under this feature instead. Issue #192 (web UI to
load/save an arbitrary model directory) is explicitly out of scope — different layer, its own
unresolved design question and security-boundary decision."

## Clarifications

### Session 2026-12-20

- Q: Which settings must the project-local configuration file be able to set — all five of
  ADR-0045's existing environment variables, or only the subset User Story 2 names explicitly
  (model directory, model name, C4 system)? → A: Only that subset (model directory, model name,
  C4 system). The third-party vendor directory and the ADR-override directory remain
  environment-variable-only; this feature does not add file-based configuration for them.
- Q: Should the end-to-end pipeline subcommand support the existing render-staleness-check mode,
  or does staleness checking remain reachable only via the separate render subcommand? → A: The
  pipeline subcommand accepts the same staleness-check option; passing it makes the pipeline's
  render step check instead of regenerate, matching the standalone render subcommand's behavior.
- Q: What compatibility policy should govern the lean dependency's versions? → A: Defer to the
  repository's existing release/versioning process (RELEASE.md, commitizen/SemVer via SCM tags,
  ADR-0002); this feature does not add a separate or stronger version-compatibility guarantee of
  its own, and documents the existing process by reference rather than restating it.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install only the model tooling, not the authoring service (Priority: P1)

An engineering team outside this repository wants to validate, build and render their own
ArchiMate model using the same tooling this repository uses, without pulling in the
conversational-authoring web service, its LLM provider integration, or its PII-handling
dependencies — none of which their use case touches.

**Why this priority**: This is the blocking problem. Today a downstream consumer must either take
on dependencies and services it will never run, or hand-wire around them. Nothing else in this
feature is useful to an external consumer until this is solved.

**Independent Test**: From a clean external project, declare the published model-tooling
capability as a single dependency, install it, and run the build/validate/render pipeline against
a minimal example model — with no conversational-authoring packages present in the resulting
dependency set and no sibling packages declared individually.

```plantuml
@startuml
left to right direction
actor "Downstream Engineer" as Engineer
rectangle "Lean Model-Tooling Install" {
  usecase "Install Model-Tooling Dependency" as UC1
  usecase "Confirm No Authoring Dependencies Installed" as UC2
  usecase "Use Command-Line Entry Point" as UC3
  usecase "Run Build/Validate/Render" as UC4
}
Engineer --> UC1
UC1 .> UC2 : <<include>>
Engineer --> UC3
UC3 .> UC4 : <<include>>
@enduml
```

**Acceptance Scenarios**:

1. **Given** a clean downstream project with no prior setup, **When** the team installs the
   model-tooling capability as one declared dependency, **Then** the install succeeds without
   requiring the team to separately declare the conversational-authoring packages or any of their
   service dependencies.
2. **Given** the lean install, **When** the team runs build, validate and render against a
   minimal example model, **Then** each step completes and produces the expected output, using
   only what was installed.
3. **Given** the lean install, **When** the team inspects what was installed, **Then** none of
   the conversational-authoring-only packages are present.
4. **Given** the lean install, **When** the team runs the documented command-line entry point,
   **Then** it is available on the shell path without needing to invoke an internal module path,
   and an invalid model produces an actionable error rather than a stack trace.

---

### User Story 2 - Configure the model location once, in a project file (Priority: P2)

An engineer working in a downstream project wants to set where their model lives and its name
once, in a committed project file, instead of exporting environment variables every session or
writing a shell wrapper that sets them.

**Why this priority**: Builds directly on Story 1 — once the lean tooling is installable, the
next friction is day-to-day configuration. This is not blocking (the existing environment
variables still work), but it is the main remaining point of friction for routine use.

**Independent Test**: Create a project-local configuration file naming the model directory (and
optionally model name / C4 system), with no environment variables exported, and confirm the CLI
picks up those settings on every subcommand. Then confirm a command-line override and an
environment variable both take precedence over the file in the documented order, and that an
invalid configuration file produces a clear, actionable error rather than a confusing failure
deep in the pipeline.

```plantuml
@startuml
left to right direction
actor Engineer
rectangle "Project-Local Configuration" {
  usecase "Configure via Project File" as UC1
  usecase "Resolve Effective Setting (Flag > Env > File > Default)" as UC2
  usecase "Provide Malformed Configuration" as UC3
  usecase "Report Invalid Configuration" as UC4
}
Engineer --> UC1
UC1 .> UC2 : <<include>>
Engineer --> UC3
UC3 .> UC4 : <<include>>
@enduml
```

**Acceptance Scenarios**:

1. **Given** a project-local configuration file that sets the model directory, **When** the
   engineer runs any subcommand with no environment variables set and no overriding flag,
   **Then** the subcommand operates against the configured model directory.
2. **Given** the same configuration file, **When** the engineer also sets the equivalent
   environment variable, **Then** the environment variable's value is used instead of the file's.
3. **Given** both a configuration file and an environment variable set, **When** the engineer
   also passes the equivalent command-line option, **Then** the command-line option's value is
   used instead of either.
4. **Given** no configuration file, no environment variable and no command-line option,
   **When** the engineer runs a subcommand from a checkout of this repository, **Then** the
   existing default behavior is unchanged.
5. **Given** a configuration file that is present but malformed or names a nonexistent
   directory, **When** the engineer runs any subcommand, **Then** the tool reports which setting
   is invalid and why, rather than failing later with an unrelated error.

---

### User Story 3 - Run the full pipeline, and every check, through one installed tool (Priority: P3)

An engineer wants to run build, validate and render in one step for routine use, and wants the
viewpoint-conformance and derived-relationship checks available as ordinary subcommands of the
same tool they already use for build/validate/render, instead of as separate scripts with their
own invocation conventions.

**Why this priority**: A convenience and consistency improvement over Stories 1 and 2 — valuable
for day-to-day use and for CI, but every capability it exposes already exists individually once
Stories 1 and 2 are done.

**Independent Test**: Run the single end-to-end subcommand against a valid model and confirm
build, validate and render all run in sequence; run it against an invalid model and confirm it
stops at the failing step with an actionable error and a non-zero exit code. Separately, run the
viewpoint-listing, viewpoint-conformance and derived-relationship subcommands and confirm each
produces the same result the equivalent standalone script previously produced.

```plantuml
@startuml
left to right direction
actor Engineer
rectangle "End-to-End Pipeline & Checks" {
  usecase "Run End-to-End Pipeline" as UC1
  usecase "Stop at First Failing Step" as UC2
  usecase "Run Viewpoint or Derived-Relationship Check" as UC3
  usecase "Produce Result Equivalent to Standalone Script" as UC4
}
Engineer --> UC1
UC1 .> UC2 : <<include>>
Engineer --> UC3
UC3 .> UC4 : <<include>>
@enduml
```

**Acceptance Scenarios**:

1. **Given** a valid model, **When** the engineer runs the end-to-end pipeline subcommand,
   **Then** build, validate and render all complete and the command reports success.
2. **Given** a model that fails validation, **When** the engineer runs the end-to-end pipeline
   subcommand, **Then** it stops after reporting the validation failures, does not proceed to
   render, and exits with a non-zero code.
3. **Given** the individual build, validate, render and render-stale-check subcommands,
   **When** the engineer runs any of them on their own, **Then** each still behaves exactly as it
   did before this feature, unchanged.
4. **Given** a built model with stale diagrams, **When** the engineer runs the end-to-end
   pipeline subcommand with the staleness-check option, **Then** the pipeline's render step
   checks for staleness instead of regenerating, and the command reports the stale/orphaned
   files and exits with a non-zero code instead of silently regenerating them.
5. **Given** a built model, **When** the engineer runs the viewpoint-listing, viewpoint-check and
   derived-relationship-check subcommands, **Then** each produces output equivalent to its
   previous standalone script, including machine-readable output where that was previously
   offered.

### Edge Cases

- A downstream consumer pins an old version of the lean dependency and later upgrades it
  (resolved in Clarifications, Session 2026-12-20): this feature defers to the repository's
  existing release/versioning process rather than adding a separate compatibility guarantee.
- The project-local configuration file sets a model directory that exists but is empty or is not
  actually a model (missing the expected files).
- An engineer sets the same setting in more than one place in a way that is self-contradictory
  (e.g., two different config keys that are supposed to agree) — the precedence order must still
  give one unambiguous answer.
- The end-to-end pipeline subcommand is run with the staleness-check option (resolved in
  Clarifications, Session 2026-12-20): the pipeline's render step checks instead of regenerating,
  and the pipeline still stops and reports a non-zero exit if diagrams are stale.
- The derived-relationship check is run against a model with no accepted-exception entries at
  all, versus one where every finding is an accepted exception — the exit behavior and reported
  counts must stay correct at both extremes.
- The lean dependency is installed into a project that also happens to separately install one of
  the conversational-authoring-only packages for an unrelated reason — the lean install itself
  must not have required that, even though the combination is not prevented.

## UML Diagram Coverage

Checked against Principle XI's diagram taxonomy (constitution.md §XI), which assigns each of the
14 standard UML 2.x diagram types to the one artefact that owns its subject. `spec.md` owns only
the use-case diagram; the rest belong to `data-model.md`, `contracts/` or `plan.md` and are not
duplicated here.

| UML Diagram Type | In this `spec.md`? | Why / why not |
|---|---|---|
| Use Case | **Yes** — one per User Story (3 total) | Principle XI assigns this diagram to `spec.md`, alongside — never instead of — the given/when/then prose. |
| Class | No | Principle XI assigns class diagrams to `data-model.md`. This feature's entities (Model-Tooling Capability, Project-Local Configuration File, etc.) are defined there once planning produces `data-model.md`. |
| Object | No | Optional catch-all type (Principle XI's "any other standard UML diagram"). No single-instant snapshot of entity state is needed to understand this feature's requirements. |
| State Machine | No | Principle XI assigns state diagrams to `data-model.md`. None of this feature's entities has a multi-state lifecycle — configuration resolution is a one-pass precedence lookup, not a stateful entity, and the pipeline command's steps are sequencing, not entity state. |
| Activity | No | Principle XI assigns activity diagrams to `plan.md` (the pipeline's build→validate→render control flow belongs there, once a plan exists). |
| Sequence | No | Principle XI assigns sequence diagrams to `contracts/`. This feature adds no new API/contract surface — it is a CLI and packaging change — so no `contracts/` directory is expected. |
| Communication | No | Optional catch-all type. The use-case diagrams' `<<include>>` edges already convey the relevant actor/step relationships; a separate communication diagram would duplicate that. |
| Deployment | No | Principle XI assigns deployment diagrams to `plan.md`. This feature changes dependency packaging and CLI surface, not deployment topology. |
| Component | No | Principle XI assigns component diagrams to `plan.md`'s Project Structure section (in place of a plain-text directory tree). |
| Package | No | Same as Component above — assigned to `plan.md`, not `spec.md`. |
| Composite Structure | No | Optional catch-all type. Nothing in this feature needs to show the internal parts/connectors of a single element. |
| Interaction Overview | No | Optional catch-all type. The three per-story use-case diagrams already give the needed overview; an interaction-overview diagram orchestrating multiple interaction diagrams would be redundant at this stage. |
| Timing | No | Optional catch-all type. This feature has no real-time or timing constraints to visualize. |
| Profile | No | Not named anywhere in Principle XI's taxonomy. This repository defines no custom UML profiles or stereotypes. |

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The model-tooling capability (build, validate, render, viewpoint checks,
  derived-relationship checks, and C4/ArchiMate diagram generation) MUST be installable as a
  single declared dependency, without the installing project separately declaring any other
  package that exists only to support conversational authoring.
- **FR-002**: Installing only the model-tooling capability MUST NOT install the
  conversational-authoring web service, its LLM-provider integration, or its PII-handling
  dependency.
- **FR-003**: The full model-tooling capability (installed either on its own or alongside
  conversational authoring) MUST continue to work exactly as it does today; this feature changes
  how the dependency is organized and consumed, not its behavior.
- **FR-004**: A documented, stable command-line entry point for the model tooling MUST be
  available immediately after installation, without the user needing to know or invoke an
  internal module path.
- **FR-005**: Documentation MUST describe, for a project outside this repository, how to declare
  the lean dependency, pin a version, and upgrade it, with a minimal worked example, linking to
  the repository's existing release/versioning process rather than stating a separate
  compatibility guarantee. Documentation MUST describe the same for a downstream project
  adopting the project-local configuration file and the end-to-end pipeline command, with no
  repository-specific shell wrapper required.
- **FR-006**: Automated tests MUST confirm that installing only the model-tooling capability does
  not pull in the conversational-authoring-only packages.
- **FR-007**: Engineers MUST be able to set the model directory, the model name, and the C4
  system in focus in a project-local configuration file, as an alternative to the equivalent
  environment variables. The third-party vendor directory and the ADR-override directory remain
  environment-variable-only; this feature does not add file-based configuration for them.
- **FR-008**: When the same setting is given in more than one of: a command-line option, an
  environment variable, a project-local configuration file, and the built-in default, the
  command-line option MUST take precedence, then the environment variable, then the
  configuration file, then the default. This order MUST be deterministic and documented.
- **FR-009**: Existing environment-variable configuration MUST continue to work unchanged,
  including for a checkout of this repository where no configuration file, environment variable
  or command-line option is set.
- **FR-010**: An invalid or malformed project-local configuration file, or one naming a setting
  that does not resolve to a usable location, MUST produce a specific, actionable error
  identifying which setting is at fault, rather than a failure elsewhere in the pipeline.
- **FR-011**: A single subcommand MUST run build, validate and render in sequence, stopping and
  reporting clearly at the first step that fails, without silently continuing to a later step.
  This subcommand MUST also accept the existing render-staleness-check option; when given, its
  render step checks for staleness instead of regenerating, and a stale or orphaned diagram still
  produces a non-zero exit.
- **FR-012**: The existing individual build, validate, render and render-staleness-check
  subcommands MUST remain available and MUST behave exactly as they did before this feature.
- **FR-013**: The capability to list available viewpoints, show a specific viewpoint's
  definition, and check a model's conformance to a viewpoint MUST be available as subcommands of
  the same tool used for build/validate/render, producing results equivalent to the previous
  standalone script, including any machine-readable output mode it offered.
- **FR-014**: The capability to check a model for explicit relationships that duplicate a
  derivable relationship MUST be available as a subcommand of the same tool used for
  build/validate/render, including its existing accepted-exceptions handling and its
  machine-readable output mode, producing results equivalent to the previous standalone script.
- **FR-015**: Automated tests MUST cover configuration-file discovery, the precedence order
  between configuration sources, behavior on an invalid configuration file, and the end-to-end
  pipeline subcommand's success and failure paths.
- **FR-016**: The underlying relationship-derivation logic the derived-relationship check relies
  on MUST live alongside the rest of the model-tooling capability, not only in a location
  reachable solely from within this repository's own developer tooling, so that installing the
  lean dependency elsewhere also makes this check available there.

### Key Entities

- **Model-Tooling Capability**: The build/validate/render/viewpoint/derived-relationship/diagram
  functionality, considered as the one thing a downstream consumer installs and depends on,
  distinct from the conversational-authoring service that currently ships alongside it.
- **Project-Local Configuration File**: A committed, per-project file naming the model directory,
  model name and C4 system in focus, read by every subcommand, and overridable by an environment
  variable or a command-line option in that order. Does not cover the third-party vendor
  directory or the ADR-override directory, which stay environment-variable-only.
- **End-to-End Pipeline Command**: The single subcommand that runs build, validate and render in
  sequence and reports where in that sequence a failure occurred; also accepts the
  staleness-check option, which makes its render step check rather than regenerate.
- **Viewpoint Check**: The existing capability to list viewpoints, show one, and check a model
  view's conformance to it.
- **Derived-Relationship Check**: The existing advisory capability to flag explicit relationships
  that duplicate what a chain of other relationships already implies, including its accepted-
  exceptions list.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A team starting from a clean project outside this repository can install the
  model-tooling capability and successfully build, validate and render a minimal example model
  using only documentation, with no undocumented step and no dependency the documentation did not
  mention.
- **SC-002**: Installing the model-tooling capability on its own never results in the
  conversational-authoring-only dependencies being present, verified automatically on every
  change.
- **SC-003**: An engineer can go from "no configuration" to "model directory and settings fixed
  in one committed file" without exporting any environment variable, and every existing
  environment-variable-based setup keeps working exactly as before.
- **SC-004**: Routine model work that previously required three separate commands (build,
  validate, render) can be done with one command, with a failure at any step stopping the
  sequence and clearly identifying which step failed.
- **SC-005**: Every check previously available only as a separate script with its own invocation
  convention (viewpoint listing, viewpoint conformance, derived-relationship duplication) is
  reachable through the same installed tool used for the rest of the pipeline, with no
  behavioral difference from before.

## Assumptions

- The published, versioned form of the lean dependency (how it is distributed and versioned) is a
  planning-phase decision; this spec only requires that one such dependency exists and is
  installable without the sibling conversational-authoring packages.
- The project-local configuration file's exact format and filename are a planning-phase decision;
  this spec only requires that it exist, be documented, and participate in the stated precedence
  order.
- The packaging and configuration decisions made here extend ADR-0045's existing configuration
  table and are recorded as an amendment to that ADR, not a new one, since they are a direct
  continuation of the boundary ADR-0045 already established.
- GitHub issue #145's listed scope (moving `validate.py`, `viewpoints.py` and PlantUML generation
  into this package) is already complete, delivered by ADR-0045 and the existing build/render/
  validate subcommands; this feature closes that issue as superseded rather than re-implementing
  it. Moving the derived-relationship check's logic (not part of issue #145's listed scope) is new
  work carried out under this feature (FR-014, FR-016).
- GitHub issue #192 (a web UI for loading or saving an arbitrary model directory) is a separate
  layer with its own unresolved design question and security-boundary decision, and is explicitly
  out of scope for this feature.
- A downstream consumer is assumed to be another engineering team with its own repository and its
  own ArchiMate model, running this tooling non-interactively (CLI or CI), not through this
  repository's conversational-authoring web service.
