"""Load, merge, validate and write the Frictionless Architecture Platform ArchiMate model.

Ported from `architecture/model/build.py` (ADR-0037, R2) -- this is now the one load/
merge/validate/write path, used by both this package's CLI `build` command and the
chat router's in-memory validate-before-write (R9). Root's `build.py` is now a thin
wrapper shelling into the CLI (`python -m modelling_specification.cli build`).

``architecture/model/elements.yaml`` + ``relationships.yaml`` are the single source of
truth for first-party content; each dir under ``third_party/`` (the IT4IT 3.0
value-stream skeleton, ADR-0029) contributes its own ``elements.yaml`` /
``relationships.yaml`` in the same schema, merged in alongside the first-party ones
before this module projects the combined model into ``frictionless-architect.xml``
(Open Group Exchange Format) via pyArchimate, then validates the result.

Schema (see ``architecture/model/README.md``):

* element:  ``type`` (bare ArchiMate 3.2 concept, case-insensitive) / ``id``
  (stable) / ``name`` / ``desc`` (optional) / ``props`` (optional str->str)
* relationship: ``type`` / ``source`` / ``target`` / ``label`` (optional) /
  ``props`` (optional; ``access_type`` for Access, ``c4-label`` overrides
  ``label`` in the C4 projection only)
* view: ``id`` / ``name`` / ``members`` (element ids) and/or ``include_types``
  (optionally narrowed by ``exclude_elements``) / ``viewpoint`` (optional
  standard-viewpoint slug; see this package's
  ``viewpoints.py``/``reference/archi-viewpoints.xml`` -- a declared viewpoint
  is enforced)

``id`` values are hashed to deterministic UUIDs so regeneration does not churn
identifiers (and therefore diagrams).
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from pyArchimate import ArchiType, Element, Model, check_valid_relationship
from pyArchimate.view.layout import LayoutConfig, apply_format, auto_layout

from modelling_specification.viewpoints import UNRESTRICTED, check_conformance, get_viewpoint, known_slugs


def _source_checkout() -> Path | None:
    """This repo's root when running from its own checkout; None when installed elsewhere."""
    marker = Path("platform") / "packages" / "modelling-specification"
    return next((p for p in Path(__file__).resolve().parents if (p / marker).is_dir()), None)


def env_dir(name: str, default: Path) -> Path:
    """`default` unless env var `name` is set, when it must name an existing directory."""
    value = os.environ.get(name)
    if not value:
        return default
    if "\0" in value or not value.strip():
        raise ValueError(f"{name} must be a directory path without NUL bytes or only whitespace")
    path = Path(os.path.realpath(value))
    if not path.is_dir():
        raise ValueError(f"{name}={value!r} is not an existing directory")
    return path


def _model_name() -> str:
    """The model's name, which is also a file name: it must stay in the model directory."""
    value = os.environ.get("FRICTIONLESS_MODEL_NAME") or "frictionless-architect"
    if value.startswith(".") or not re.fullmatch(r"[\w .-]+", value):
        raise ValueError(f"FRICTIONLESS_MODEL_NAME={value!r} must be a plain file name")
    return value


# Every path below anchors here rather than on the process's current working directory
# (the CLI may run with cwd=platform/), except for an installed copy with no
# FRICTIONLESS_MODEL_DIR, which reads `architecture/model/` under the cwd (ADR-0045).
_CHECKOUT = _source_checkout()
REPO_ROOT = _CHECKOUT or Path.cwd()
_MODEL_DIR_FROM_ENV = bool(os.environ.get("FRICTIONLESS_MODEL_DIR"))
HERE = env_dir("FRICTIONLESS_MODEL_DIR", REPO_ROOT / "architecture" / "model")
# Root that generated files' displayed paths are relative to, and the generators' cwd.
PROJECT_ROOT = HERE.parent if _MODEL_DIR_FROM_ENV else REPO_ROOT
# True only for this repo's own model; settings naming it apply to nothing else.
IS_HOME_MODEL = _CHECKOUT is not None and not _MODEL_DIR_FROM_ENV
MODEL_NAME = _model_name()
OUT = HERE / f"{MODEL_NAME}.xml"
# Vendored reference models (ADR-0029): each is loaded alongside the
# first-party elements.yaml/relationships.yaml and merged into the same
# det_id()/NS pass below -- their own id prefix (e.g. `it4it-`) is what keeps
# the merged id space unique, not any separate reconciliation step.
THIRD_PARTY = env_dir("FRICTIONLESS_THIRD_PARTY_DIR", PROJECT_ROOT / "third_party")
# Ownership scope: every element carries a `context` (a bounded context, in DDD
# terms). First-party elements default to this one; a layer's elements default
# to the layer directory's name (`it4it`, `gh-roadmap`). An explicit `context:`
# on an element wins. Views sweep `include_types` only within their `context:`.
DEFAULT_CONTEXT = "platform"
ELEMENTS_FILENAME = "elements.yaml"
RELATIONSHIPS_FILENAME = "relationships.yaml"
VIEWS_FILENAME = "views.yaml"
# A third_party/ directory can carry its own elements.yaml for a reason other than
# "merge me into this repo's model": ADR-0045 lets a *different* repo install this
# package and point FRICTIONLESS_MODEL_DIR straight at its own model directory --
# third_party/sample-azure, third_party/sample-gcp (standalone demo apps) and
# third_party/sample-oscal (their common-core app shape plus an OSCAL-control
# risk-overlay model, ADR-0052) are exactly that: their elements.yaml describes
# their own infrastructure, meant to be built by pointing FRICTIONLESS_MODEL_DIR
# at it directly, not swept into the root model alongside it4it. Excluded from
# the default sweep for that reason;
# still buildable/renderable on their own by cd-ing into them, or reachable here
# by pointing FRICTIONLESS_THIRD_PARTY_DIR at a directory that includes them
# under another name.
_STANDALONE_THIRD_PARTY_MODELS = {"sample-azure", "sample-gcp", "sample-oscal"}
VENDORED_MODELS = sorted(
    p.parent for p in THIRD_PARTY.glob(f"*/{ELEMENTS_FILENAME}") if p.parent.name not in _STANDALONE_THIRD_PARTY_MODELS
)
# Every optional layer merged into the same pass: the vendored models plus the
# generated GitHub roadmap (GH #95, import_gh_roadmap.py), whose ids are
# prefixed by ArchiMate type (plat-, del-, wp-) rather than by source system.
MODEL_LAYERS = [*VENDORED_MODELS, HERE / "gh-roadmap"]
LAYER_CONTEXTS = {p.name for p in MODEL_LAYERS}

# ArchiMate *architecture* layer per concept name -- unrelated to MODEL_LAYERS
# above (that's model-source layering: vendored repos vs. first-party). Used
# only by `include_neighbours: same_layer` (GH #129 step 4 follow-up) to keep
# a same-layer-only neighbour pull from crossing into another ArchiMate
# layer. Transcribed from this package's `viewpoints.py` COLLECTIONS dict --
# keep in sync when that file re-syncs from Archi's viewpoint XML.
# Composite/always-allowed concepts (Grouping, Junction, Location) are
# deliberately absent: a same-layer check against them would be meaningless,
# so they never block a neighbour pull.
ARCHIMATE_LAYER_OF: dict[str, str] = {
    **dict.fromkeys(["Resource", "Capability", "ValueStream", "CourseOfAction"], "strategy"),
    **dict.fromkeys(
        [
            "BusinessActor",
            "BusinessRole",
            "BusinessCollaboration",
            "BusinessInterface",
            "BusinessProcess",
            "BusinessFunction",
            "BusinessInteraction",
            "BusinessEvent",
            "BusinessService",
            "BusinessObject",
            "Contract",
            "Representation",
            "Product",
        ],
        "business",
    ),
    **dict.fromkeys(
        [
            "ApplicationComponent",
            "ApplicationCollaboration",
            "ApplicationInterface",
            "ApplicationFunction",
            "ApplicationInteraction",
            "ApplicationProcess",
            "ApplicationEvent",
            "ApplicationService",
            "DataObject",
        ],
        "application",
    ),
    **dict.fromkeys(
        [
            "Node",
            "Device",
            "SystemSoftware",
            "TechnologyCollaboration",
            "TechnologyInterface",
            "Path",
            "CommunicationNetwork",
            "TechnologyFunction",
            "TechnologyProcess",
            "TechnologyInteraction",
            "TechnologyEvent",
            "TechnologyService",
            "Artifact",
        ],
        "technology",
    ),
    **dict.fromkeys(["Equipment", "Facility", "DistributionNetwork", "Material"], "physical"),
    **dict.fromkeys(
        [
            "Stakeholder",
            "Driver",
            "Assessment",
            "Goal",
            "Outcome",
            "Principle",
            "Requirement",
            "Constraint",
            "Meaning",
            "Value",
        ],
        "motivation",
    ),
    **dict.fromkeys(
        ["WorkPackage", "Deliverable", "ImplementationEvent", "Plateau", "Gap"],
        "implementation_migration",
    ),
}

# Fixed namespace -- do not change; it anchors every generated identifier.
NS = uuid.UUID("6f4c0d2e-1a3b-5c7d-8e9f-0a1b2c3d4e5f")

_CANON = {name.lower(): name for name in ArchiType.__members__}


def canon(raw: str, errors: list[str], ctx: str) -> str | None:
    """Resolve a bare ArchiMate 3.2 concept name, case- and separator-insensitive.

    On an unknown name: append a contextual message to `errors` and return None,
    so the caller can skip the offending item and the build still reports every
    problem in one pass (rather than aborting on the first).
    """
    key = str(raw).strip().replace("_", "").replace("-", "").lower()
    name = _CANON.get(key)
    if name is None:
        errors.append(f"{ctx}: {raw!r} is not an ArchiMate 3.2 concept name (pyArchimate.ArchiType)")
    return name


def project_relative(path: Path) -> str:
    """`path` relative to `PROJECT_ROOT` for display, or whole if it lies outside it
    (a `FRICTIONLESS_THIRD_PARTY_DIR` may point anywhere).
    """
    return str(path.relative_to(PROJECT_ROOT)) if path.is_relative_to(PROJECT_ROOT) else str(path)


def det_id(*parts: str) -> str:
    """Derive a stable identifier from the given parts, so regeneration never churns ids.

    Args:
        *parts: The strings that identify the object (hashed together).

    Returns:
        ``"id-"`` followed by a deterministic UUID5 hex digest.
    """
    return "id-" + uuid.uuid5(NS, "|".join(parts)).hex


def load_path(path: Path, errors: list[str], optional: bool = False) -> list[dict[str, Any]]:
    """Load a model YAML file that must hold a list.

    Args:
        path: The YAML file.
        errors: Collects problems found; this function reports instead of raising.
        optional: If true, a missing file yields an empty list without an error.

    Returns:
        The list of entries, or ``[]`` when the file is missing or malformed.
    """
    if optional and not path.exists():
        return []
    if not path.exists():
        errors.append(f"{path} is missing")
        return []
    data = yaml.safe_load(path.read_text()) or []
    if not isinstance(data, list):
        errors.append(f"{path} must be a YAML list")
        return []
    _check_null_keys(data, str(path), errors)
    return data


def _null_key_context(node: dict[str, Any], where: str) -> str:
    """`where: id` (or `where: src->tgt`) for an error label, if `node` carries an id
    or both relationship endpoints -- else just `where` unchanged.
    """
    ident = node.get("id") or (f"{node['source']}->{node['target']}" if "source" in node and "target" in node else None)
    return f"{where}: {ident}" if ident else where


def _check_null_keys(node: Any, where: str, errors: list[str]) -> None:
    """Flag any mapping key whose value is null.

    In a flow-style entry (`- {id: x, desc: a, b}`) an unquoted comma ends the
    value, so YAML silently truncates it and turns the tail into a stray key
    with a null value. No model field is legitimately null, so treat every one
    as that truncation and report it rather than build from the cut-short text.
    """
    if isinstance(node, dict):
        ctx = _null_key_context(node, where)
        for key, value in node.items():
            if value is None:
                errors.append(
                    f"{ctx}: key {key!r} has no value — likely an unquoted comma truncating a flow-style value; quote it"
                )
            else:
                _check_null_keys(value, ctx, errors)
    elif isinstance(node, list):
        for item in node:
            _check_null_keys(item, where, errors)


def load(name: str, errors: list[str], optional: bool = False) -> list[dict[str, Any]]:
    """Load a model YAML file from the model directory by name.

    Args:
        name: File name relative to the model directory (for example ``elements.yaml``).
        errors: Collects problems found.
        optional: If true, a missing file is not an error.

    Returns:
        The entries, as for ``load_path``.
    """
    return load_path(HERE / name, errors, optional)


def load_layers(filename: str, errors: list[str]) -> list[dict[str, Any]]:
    """Load `filename` from every optional model layer: the vendored models
    (ADR-0029) and the generated gh-roadmap dir. A missing dir (a submodule never
    initialized, or the importer never run) is silently skipped, same as any
    other optional input -- `git submodule update --init` fixes the former.
    """
    merged: list[dict[str, Any]] = []
    for model_dir in MODEL_LAYERS:
        merged += load_path(model_dir / filename, errors, optional=True)
    return merged


def tag_contexts(elements: list[dict[str, Any]], context: str) -> list[dict[str, Any]]:
    """Give every element without an explicit `context:` the default `context`."""
    for e in elements:
        e.setdefault("context", context)
    return elements


def load_layer_elements(errors: list[str]) -> list[dict[str, Any]]:
    """`elements.yaml` from every optional layer, each tagged with its layer's context."""
    merged: list[dict[str, Any]] = []
    for model_dir in MODEL_LAYERS:
        loaded = load_path(model_dir / ELEMENTS_FILENAME, errors, optional=True)
        merged += tag_contexts(loaded, model_dir.name)
    return merged


def add_elements(
    m: Model, elements: list[dict[str, Any]], errors: list[str]
) -> tuple[dict[str, Element], dict[str, str]]:
    """Add every valid element and return (element-by-yaml-id, canon-type-by-yaml-id).

    The type map is returned so `add_views` can test element types without
    re-running `canon()` for every (view, element) pair.
    """
    by_id: dict[str, Element] = {}
    types: dict[str, str] = {}
    for e in elements:
        yid = e.get("id")
        if not yid or "type" not in e or "name" not in e:
            errors.append(f"element missing id/type/name: {e!r}")
            continue
        if yid in by_id:
            errors.append(f"duplicate element id: {yid}")
            continue
        ct = canon(e["type"], errors, f"element {yid}")
        if ct is None:
            continue
        el = m.add(
            concept_type=ct,
            name=e["name"],
            desc=e.get("desc"),
            uuid=det_id(yid),
        )
        assert isinstance(el, Element)  # ct is never ArchiType.View here
        for k, v in (e.get("props") or {}).items():
            el.prop(str(k), str(v))
        el.prop("context", str(e.get("context", DEFAULT_CONTEXT)))
        by_id[yid] = el
        types[yid] = ct
    return by_id, types


def add_relationships(m: Model, rels: list[dict[str, Any]], by_id: dict[str, Element], errors: list[str]) -> None:
    """Add every valid relationship to the model.

    Args:
        m: The model being built.
        rels: Relationship entries (``type`` / ``source`` / ``target`` / ``label?`` / ``props?``).
        by_id: Elements already added, keyed by YAML id.
        errors: Collects entries that are incomplete, reference unknown ids or have an
            unrecognised type; those are skipped.
    """
    for r in rels:
        if "type" not in r or "source" not in r or "target" not in r:
            errors.append(f"relationship missing type/source/target: {r!r}")
            continue
        s, t = by_id.get(r["source"]), by_id.get(r["target"])
        if s is None or t is None:
            missing = r["source"] if s is None else r["target"]
            errors.append(f"relationship references unknown id {missing!r}: {r!r}")
            continue
        rt = canon(r["type"], errors, f"relationship {r['source']}->{r['target']}")
        if rt is None:
            continue
        props = dict(r.get("props") or {})
        access = props.pop("access_type", None)
        rel = m.add_relationship(
            rel_type=rt,
            source=s,
            target=t,
            name=r.get("label"),
            access_type=access,
            uuid=det_id(r["source"], r["type"], r["target"], r.get("label", "")),
        )
        for k, v in props.items():
            rel.prop(str(k), str(v))


def view_element_ids(v: dict[str, Any], elements: list[dict[str, Any]], types_by_id: dict[str, str]) -> set[str]:
    """Element ids in scope for a view -- same members/include_types/exclude_elements
    rule as `add_views`. Public: `rendering.py`'s `resolve_view_request` (FR-016)
    reuses this to resolve an `object_id` named directly, rather than re-deriving
    "what's on a view" with a narrower members-only rule.
    """
    want = set(v.get("members") or [])
    types = {
        _CANON.get(str(t).strip().replace("_", "").replace("-", "").lower()) for t in (v.get("include_types") or [])
    }
    scope = _view_scope(v, {e.get("context", DEFAULT_CONTEXT) for e in elements}, [])
    exclude_patterns = _compile_exclude_element_patterns(v, [])
    return {
        e["id"]
        for e in elements
        if (
            e["id"] in want
            or (types and types_by_id.get(e["id"]) in types and e.get("context", DEFAULT_CONTEXT) in scope)
        )
        and not _element_excluded(e["id"], exclude_patterns, types_by_id)
    }


def view_split_contexts(v: dict[str, Any], elements: list[dict[str, Any]], types_by_id: dict[str, str]) -> list[str]:
    """The real package contexts actually present among `v`'s own membership
    (via `view_element_ids`), sorted -- `platform` and vendored-layer contexts
    excluded, same convention `generate_context_groupings` uses for which
    contexts are "real" ones. Used by `rendering.py` to fan a `split_by:
    context` view (GH #129 step 4) out into one `.puml` per context, skipping
    any context this particular view has nothing in.
    """
    by_id = {e["id"]: e for e in elements}
    ids = view_element_ids(v, elements, types_by_id)
    contexts = {by_id[eid].get("context", DEFAULT_CONTEXT) for eid in ids if eid in by_id}
    return sorted(contexts - {DEFAULT_CONTEXT} - LAYER_CONTEXTS)


def _check_derived_goal_edges(
    elements: list[dict[str, Any]],
    rels: list[dict[str, Any]],
    views: list[dict[str, Any]],
    types_by_id: dict[str, str],
) -> list[str]:
    """A direct `A -> Goal` relationship that is also reachable as
    `A -> B -> Goal` is a candidate for removal as derived -- *unless* some
    view holds both A and the Goal without B in scope, in which case the
    direct edge is the only way that view can show the connection at all,
    and it stays.

    Overlaps on purpose with the skill's `check_derived.py` (which also
    flags `A -> Goal` as a duplicate of `A -> B -> Goal`, via
    `pyArchimate.derivation`'s formal DR2/DR3/DR5/DR7/DR8 rules across all
    seven "certain" relationship types, not just Goal-targeted ones): that
    script is a whole-model, run-by-hand/CI audit with a static exception
    table (`SERVING_EXCEPTIONS`), while this is in the hot build/validate
    path and already knows the one exemption `check_derived.py` has to
    hand-list per case -- a direct edge a *view* still needs is load-bearing,
    so it is kept automatically here instead of requiring a new
    `SERVING_EXCEPTIONS` entry there. Neither replaces the other: this one
    only covers Goal-targeted edges and only the two kinds (Realization,
    Influence) this layer uses; `check_derived.py` is the generic sweep
    across every relationship type and both Application/Strategy and
    Motivation layers.
    """
    warnings: list[str] = []
    targets_of: dict[str, set[str]] = {}
    for r in rels:
        targets_of.setdefault(r["source"], set()).add(r["target"])

    view_scopes = {v["id"]: view_element_ids(v, elements, types_by_id) for v in views if "id" in v}
    for r in rels:
        a, t = r["source"], r["target"]
        if types_by_id.get(t) != "Goal":
            continue
        for b in targets_of.get(a, ()):
            if b in (a, t) or t not in targets_of.get(b, ()):
                continue
            load_bearing = [vid for vid, ids in view_scopes.items() if a in ids and t in ids and b not in ids]
            if load_bearing:
                warnings.append(
                    f"note: {a!r} -> {t!r} is also reachable via {b!r}, but views "
                    f"{load_bearing} show {a!r}/{t!r} without {b!r} in scope — keeping it"
                )
            else:
                warnings.append(
                    f"warning: {a!r} -> {t!r} ({r['type']}) looks derived — already reachable via "
                    f"{a!r} -> {b!r} -> {t!r}, and no view needs the direct edge; consider removing it"
                )
    return warnings


def check_motivation_conventions(
    elements: list[dict[str, Any]],
    rels: list[dict[str, Any]],
    views: list[dict[str, Any]],
    types_by_id: dict[str, str],
    errors: list[str],
    rules: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Apply configured whole-model relationship conventions, the derived-edge note,
    and the GH #129 tag-coverage warning -- despite the name, not motivation-only.
    """
    from modelling_specification.validation import conventions

    if rules is None:
        try:
            rules = conventions.load_rules()
        except conventions.ConventionRuleError as exc:
            errors.append(str(exc))
            rules = []
    errors.extend(conventions.check_relationships(elements, rels, types_by_id, rules))
    return (
        _check_derived_goal_edges(elements, rels, views, types_by_id)
        + check_context_coverage()
        + check_view_coverage(elements, views, types_by_id)
    )


def check_view_coverage(
    elements: list[dict[str, Any]], views: list[dict[str, Any]], types_by_id: dict[str, str]
) -> list[str]:
    """Warn about a first-party element that `view_element_ids` places on no view at
    all (GH #129 step 7) -- it was authored but never swept into any `members`/
    `include_types` scope, so nothing ever shows it. A vendored layer (`it4it-*`,
    `gh-roadmap`) is excluded: those are bulk imports with their own coverage story,
    not a first-party authoring gap. Generated Groupings/Aggregations are never in
    `elements` here (`_assemble` keeps them out of what this function sees), so they
    need no exemption.
    """
    shown = {eid for v in views if "id" in v for eid in view_element_ids(v, elements, types_by_id)}
    return [
        f"warning: {element['type']} {element['id']!r} is on no view"
        for element in elements
        if element.get("context", DEFAULT_CONTEXT) not in LAYER_CONTEXTS and element["id"] not in shown
    ]


# GH #129 tag-coverage check, scope. Motivation/Strategy layers (Driver,
# Stakeholder, Goal, Outcome, Requirement, Capability's shared cases, etc.),
# BusinessRole and ValueStream are cross-cutting by design and excluded from
# this check entirely -- only the layers #129 calls out (Application,
# Technology, BusinessObject) are checked, since those are where an element
# usually belongs to exactly one package.
_CONTEXT_COVERAGE_TYPES = {
    "ApplicationComponent",
    "ApplicationFunction",
    "ApplicationInterface",
    "DataObject",
    "BusinessObject",
    "Grouping",
    "Node",
    "SystemSoftware",
    "TechnologyProcess",
    "TechnologyFunction",
    "Artifact",
}
# Elements of the types above that are genuinely shared across every package
# (a shared kernel, host/portal, or something entirely outside the platform
# Grouping) rather than owned by one -- reviewed and accepted here, the same
# "never silently" posture as `check_derived.py`'s SERVING_EXCEPTIONS: an
# addition to this set is a conscious decision, not a default.
_SHARED_CONTEXT_EXEMPTIONS = {
    "sys-platform",  # the platform Grouping itself
    "sub-portal",  # host package, not one of the six subsystems (ADR-0020)
    "fn-authn-oidc",  # shared OIDC check every mounted package's routes depend on (ADR-0054)
    "if-portal-ui",  # the portal's own shared entry point
    "art-flat-src",  # legacy pre-migration flat src/, not one package
    "art-pkg-portal",  # host package Artifact, not one of the six subsystems
    # Shared stores -- the "shared kernel" DataObjects multiple subsystems read/write.
    "store-oscal",
    "store-patterns",
    "store-akg",
    "store-frameworks",
    "store-ledger",
    # External systems -- outside the platform Grouping entirely.
    "ext-scm",
    "ext-cicd",
    "ext-cloud",
    "ext-itsm",
    "ext-trestle",
    "ext-llm",
    "ext-rfp",
    "ext-collab",
    "fn-scm-versioning",
    "fn-scm-change-review",
    "fn-cicd-build",
    "fn-cicd-deploy",
    "fn-itsm-backlog",
    "fn-itsm-change",
    # Cross-cutting pipeline artefacts with no single owning subsystem.
    "do-target-architecture",
    "do-release-candidate",
    "do-gate-decision",
    "bo-release-gate-decision",
    "bo-target-state-architecture",
    "bo-transition-state-architecture",
    # Shared infra -- the common deployment target/runtime/CI, not one package's.
    "node-ci-runner",
    "node-app-server",
    "node-hosted-cluster",
    "sw-pytest",
    "sw-uvicorn-fastapi",
    # Cross-subsystem composition, owned by no single subsystem (ADR-0020).
    "techfn-role-journey-composition",
}


def check_context_coverage() -> list[str]:
    """Warn about a first-party Application/Technology/BusinessObject element with
    no explicit `context:` and no recorded exemption (GH #129 tag-coverage check).

    Re-reads `elements.yaml` directly rather than taking `load_all_elements()`'s
    result: that result has already run through `tag_contexts()`, whose
    `setdefault` fills in `context` for every element in place -- by then an
    originally-untagged element is indistinguishable from one explicitly tagged
    `platform`. Only first-party `elements.yaml` is in scope; a vendored layer
    (`it4it-*`, `gh-roadmap`) already carries its own layer-name context from its
    own `tag_contexts()` pass, not a first-party package decision.
    """
    warnings: list[str] = []
    for element in load(ELEMENTS_FILENAME, []):
        element_id = str(element.get("id", ""))
        if element.get("type") not in _CONTEXT_COVERAGE_TYPES:
            continue
        if "context" in element or element_id in _SHARED_CONTEXT_EXEMPTIONS:
            continue
        warnings.append(
            f"warning: {element['type']} {element_id!r} has no explicit context and no "
            f"recorded shared-context exemption — defaults to {DEFAULT_CONTEXT!r}"
        )
    return warnings


def _context_display_name(context: str, elements: list[dict[str, Any]]) -> str:
    """The context's subsystem `ApplicationComponent`'s own `name` (every current
    context has exactly one `sub-*` element carrying it) -- falls back to a
    title-cased slug for a context with no such component.
    """
    for element in elements:
        if element.get("context") == context and str(element.get("id", "")).startswith("sub-"):
            name = element.get("name")
            if name:
                return str(name)
    return context.replace("-", " ").title()


def generate_context_groupings(
    elements: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Derive one ArchiMate `Grouping` per bounded context (`grp-ctx-<context>`,
    GH #129 step 2) plus an Aggregation relationship from it to each of its members.
    Not hand-authored: `context:` tags (already on disk, GH #129 step 1) are the only
    input. `elements` must not already carry generated Groupings -- call this once on
    the raw, pre-generation element list, never on its own output.

    `DEFAULT_CONTEXT` ("platform", the shared-kernel fallback) and `LAYER_CONTEXTS`
    (vendored layers, keyed by directory not by package) get no Grouping, matching
    `_view_scope`'s existing treatment of `platform` as the whole-model default scope
    rather than a real bounded context. A generated Grouping itself carries no
    `context` -- it is a cross-cutting device describing a boundary, not a member
    inside one, and leaving it unset also keeps this function idempotent-safe: were
    its output ever fed back in, an untagged element defaults to `platform` and is
    skipped rather than re-aggregating the Grouping under itself.
    """
    members_by_context: dict[str, list[str]] = {}
    for element in elements:
        element_id = element.get("id")
        context = element.get("context", DEFAULT_CONTEXT)
        if not element_id or context == DEFAULT_CONTEXT or context in LAYER_CONTEXTS:
            continue
        members_by_context.setdefault(context, []).append(element_id)

    groupings: list[dict[str, Any]] = []
    aggregations: list[dict[str, Any]] = []
    for context, member_ids in sorted(members_by_context.items()):
        grouping_id = f"grp-ctx-{context}"
        groupings.append(
            {
                "type": "Grouping",
                "id": grouping_id,
                "name": _context_display_name(context, elements),
                "desc": (
                    f"Generated bounded-context boundary for every element tagged "
                    f"`context: {context}` (GH #129) -- not hand-authored."
                ),
                "props": {"generated": "true"},
            }
        )
        for member_id in member_ids:
            aggregations.append({"type": "Aggregation", "source": grouping_id, "target": member_id})
    return groupings, aggregations


def generate_context_map_relationships(
    elements: list[dict[str, Any]], rels: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Derive one Serving relationship between two bounded-context Groupings for every
    ordered pair of real contexts (GH #129 step 5's context map) that has at least one
    element-level relationship crossing between them. Not hand-authored: only this
    model's own `rels` decide which context serves which; direction follows the
    underlying relationship's own source -> target. Collapsed to one edge per ordered
    (source-context, target-context) pair regardless of how many element-level
    relationships cross it, and regardless of each one's own ArchiMate type -- the
    context map's own story is *that* two contexts are coupled and which way, not the
    relationship kind that happens to carry it.

    `DEFAULT_CONTEXT` ("platform") and `LAYER_CONTEXTS` (vendored layers) are excluded
    on either end, same as `generate_context_groupings` -- an edge touching the shared
    kernel or a vendored import is not a bounded-context coupling. Call on the raw,
    pre-generation `elements`/`rels`, same convention as `generate_context_groupings`.
    """
    context_by_id = {e["id"]: e.get("context", DEFAULT_CONTEXT) for e in elements if e.get("id")}
    pairs: set[tuple[str, str]] = set()
    for r in rels:
        source_ctx = context_by_id.get(r.get("source"))
        target_ctx = context_by_id.get(r.get("target"))
        if source_ctx is None or target_ctx is None or source_ctx == target_ctx:
            continue
        if DEFAULT_CONTEXT in (source_ctx, target_ctx):
            continue
        if source_ctx in LAYER_CONTEXTS or target_ctx in LAYER_CONTEXTS:
            continue
        pairs.add((source_ctx, target_ctx))
    return [{"type": "Serving", "source": f"grp-ctx-{a}", "target": f"grp-ctx-{b}"} for a, b in sorted(pairs)]


def check_view_viewpoint(v: dict[str, Any], el_types: set[str], rel_types: set[str], errors: list[str]) -> None:
    """Hold a view that declares `viewpoint:` to that standard viewpoint's allow lists."""
    slug = v.get("viewpoint")
    if not slug or slug == UNRESTRICTED:
        return
    vp = get_viewpoint(slug)
    if vp is None:
        errors.append(f"view {v['id']}: unknown viewpoint {slug!r} (known: {', '.join(known_slugs())})")
        return
    for msg in check_conformance(vp, el_types, rel_types):
        errors.append(f"view {v['id']} ({slug} viewpoint): {msg}")


def _compile_exclude_patterns(v: dict[str, Any], errors: list[str]) -> list[dict[str, str | None]]:
    """Compile a view's `exclude:` entries (see `add_views`) into matchers."""
    patterns: list[dict[str, str | None]] = []
    for ex in v.get("exclude") or []:
        ctx = f"view {v['id']} exclude"
        patterns.append(
            {
                "type": canon(ex["type"], errors, ctx) if "type" in ex else None,
                "source_type": canon(ex["source_type"], errors, ctx) if "source_type" in ex else None,
                "target_type": canon(ex["target_type"], errors, ctx) if "target_type" in ex else None,
                "source": ex.get("source"),
                "target": ex.get("target"),
            }
        )
    return patterns


def _pattern_matches_relationship(
    p: dict[str, str | None], rel_type: str, stype: str | None, ttype: str | None, sid: str | None, tid: str | None
) -> bool:
    """Whether every key an exclude_elements pattern gives (others are wildcards)
    matches this relationship's type, endpoint types and endpoint ids.
    """
    return (
        (not p["type"] or p["type"] == rel_type)
        and (not p["source_type"] or p["source_type"] == stype)
        and (not p["target_type"] or p["target_type"] == ttype)
        and (not p["source"] or p["source"] == sid)
        and (not p["target"] or p["target"] == tid)
    )


def _relationship_excluded(
    rel: Any,
    patterns: list[dict[str, str | None]],
    uuid_to_id: dict[str, str],
    types_by_id: dict[str, str],
) -> bool:
    sid = uuid_to_id.get(rel.source.uuid)
    tid = uuid_to_id.get(rel.target.uuid)
    stype = types_by_id.get(sid) if sid else None
    ttype = types_by_id.get(tid) if tid else None
    return any(_pattern_matches_relationship(p, rel.type, stype, ttype, sid, tid) for p in patterns)


def _view_scope(v: dict[str, Any], known_contexts: set[str], errors: list[str]) -> set[str]:
    """The contexts a view's `include_types` sweep draws from (default `platform`).

    `platform` stands for the whole first-party family — `platform` itself (the
    shared kernel) plus every package context — i.e. every context that is not
    a layer's.
    """
    raw = v.get("context") or [DEFAULT_CONTEXT]
    scope = {raw} if isinstance(raw, str) else set(raw)
    if unknown := scope - known_contexts:
        errors.append(f"view {v['id']} context names unknown context(s): {sorted(unknown)}")
    if DEFAULT_CONTEXT in scope:
        scope |= known_contexts - LAYER_CONTEXTS
    return scope


def _compile_exclude_element_patterns(v: dict[str, Any], errors: list[str]) -> list[dict[str, str | None]]:
    """Compile a view's `exclude_elements:` entries (see `add_views`) into matchers."""
    patterns: list[dict[str, str | None]] = []
    for ex in v.get("exclude_elements") or []:
        ctx = f"view {v['id']} exclude_elements"
        patterns.append(
            {
                "type": canon(ex["type"], errors, ctx) if "type" in ex else None,
                "id": ex.get("id"),
                "id_prefix": ex.get("id_prefix"),
            }
        )
    return patterns


def _element_excluded(eid: str, patterns: list[dict[str, str | None]], types_by_id: dict[str, str]) -> bool:
    for p in patterns:
        if p["type"] and p["type"] != types_by_id.get(eid):
            continue
        if p["id"] and p["id"] != eid:
            continue
        if p["id_prefix"] and not eid.startswith(p["id_prefix"]):
            continue
        return True
    return False


def add_views(
    m: Model,
    views: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    by_id: dict[str, Element],
    types_by_id: dict[str, str],
    errors: list[str],
) -> None:
    """Minimal view scoping for the diagram-archimate skill: a view lists
    `members` (element ids) and/or `include_types` (every element of those
    ArchiMate types). This adds a node for every matching element and a
    connection for every model relationship whose *both* endpoints are on the
    view -- the same in-scope rule `model_to_puml.py` applies when rendering --
    then runs pyArchimate's grid auto-layout + format so the view is usable
    when opened directly in Archi (the diagram skills re-lay-out via PlantUML
    and ignore these coordinates).

    A view may also declare `viewpoint: <slug>` (see this package's
    `reference/archi-viewpoints.xml`). When it does -- and the slug is
    not `custom` -- every element type placed on the view is held to that
    standard ArchiMate viewpoint's allow-set, and a stray concept fails the
    build. The declaration is not written into the generated XML (pyArchimate
    cannot round-trip view-level properties in the pinned version);
    `views.yaml` stays the source of truth for it.

    A view may also declare `exclude:` -- a list of type+pair patterns for
    relationships that would otherwise render (both endpoints in scope) but
    are incidental to this view's own narrated story rather than core to it
    (GH #20: the same capability-to-capability Serving mesh was leaking
    identically into every view that happens to include ≥2 capabilities,
    even though only the Capability Map view is actually about it). Each
    entry may give any of `type` / `source_type` / `target_type` (ArchiMate
    concept names) and/or `source` / `target` (specific element ids); a
    relationship is suppressed when every key given in an entry matches.
    Omitted keys are wildcards, so `{type: Serving, source_type: Capability,
    target_type: Capability}` drops every capability-to-capability Serving
    edge on that view regardless of which specific capabilities are
    involved.

    A view's `include_types` sweep only picks up elements whose `context` is in
    the view's `context:` (a name or list; default `[platform]`, which covers every
    first-party context). Explicit `members` are
    always honoured regardless of context, so a view that names elements from
    another context needs no scope entry for them.

    A view may also declare `exclude_elements:` -- a list of patterns that
    drop otherwise-selected elements (via `members` or `include_types`)
    before nodes/connections are built. Each entry may give `type`
    (ArchiMate concept name), `id` (a specific element id) and/or
    `id_prefix`; an element is excluded when every key given in an entry
    matches (omitted keys are wildcards). This lets a view use
    `include_types` for a type that is otherwise polluted by a vendored
    layer sharing the same ArchiMate type -- e.g. `third_party/it4it`
    contributes 42 Capability / 35 Outcome / 28 ValueStream elements, all
    `it4it-`-prefixed, so `{id_prefix: "it4it-"}` keeps those out of a
    first-party view without reverting to an explicit `members` allow-list
    that silently drops any new first-party element of that type until
    someone remembers to add it.

    A view may also declare `include_neighbours: true` -- add a node for every
    element exactly one relationship hop from an element already on the view
    (via `members`/`include_types`), regardless of that neighbour's own
    `context`. Without this, a view scoped to one context never shows a
    cross-context edge at all (the far endpoint is simply never placed, so
    `_connect_view_relationships`'s both-endpoints-on-view rule drops it too)
    -- GH #129 step 3, so a per-context split view (step 4) can still show
    what a context actually talks to, with the neighbour visually distinct
    from (not inside) that context's own generated Grouping boundary once the
    diagram-archimate skill renders it. `include_neighbours: same_layer`
    narrows this to only a neighbour in the same ArchiMate layer
    (`ARCHIMATE_LAYER_OF`) as the on-view element it is one hop from -- for a
    single-layer viewpoint like Application Cooperation, pulling in a
    neighbour of *any* layer otherwise erases the one thing that
    distinguishes it from a cross-layer viewpoint like Application Usage.

    The richer view schema (auto-membership rules) is still deferred.
    """
    uuid_to_id = {el.uuid: eid for eid, el in by_id.items()}
    known_contexts = {e.get("context", DEFAULT_CONTEXT) for e in elements}
    for v in views:
        if "id" not in v or "name" not in v:
            errors.append(f"view missing id/name: {v!r}")
            continue
        _build_view(m, v, elements, by_id, types_by_id, known_contexts, uuid_to_id, errors)


def _build_view(
    m: Model,
    v: dict[str, Any],
    elements: list[dict[str, Any]],
    by_id: dict[str, Element],
    types_by_id: dict[str, str],
    known_contexts: set[str],
    uuid_to_id: dict[str, str],
    errors: list[str],
) -> None:
    """Build one view (see `add_views`): nodes, neighbours, connections, viewpoint check, layout."""
    want = set(v.get("members") or [])
    types = {
        c
        for t in (v.get("include_types") or [])
        if (c := canon(t, errors, f"view {v['id']} include_types")) is not None
    }
    # Deterministic view/node/connection uuids (via det_id) so the <views>
    # block of the generated XML does not churn on every build. add() below
    # bypasses get_or_create_view() only because that wrapper has no uuid arg.
    view: Any = m.add(ArchiType.View, name=v["name"], uuid=det_id(v["id"]))
    scope = _view_scope(v, known_contexts, errors)
    exclude_element_patterns = _compile_exclude_element_patterns(v, errors)
    on_view, view_el_types = _select_view_elements(
        view, elements, by_id, types_by_id, want, types, scope, exclude_element_patterns, v["id"]
    )
    if v.get("include_neighbours"):
        # Neighbours are incidental boundary-crossing context, not part of
        # what the view's own `viewpoint:` is declared to be about -- they
        # are deliberately NOT folded into view_el_types, so a neighbour of
        # a type the viewpoint doesn't allow (e.g. a Capability one hop
        # from an Application Usage view) doesn't fail check_view_viewpoint
        # below (GH #129 step 4 fallout). `include_neighbours: same_layer`
        # (as opposed to `true`) additionally restricts the pull to
        # neighbours in the same ArchiMate layer as the on-view element
        # they are one hop from -- for a single-layer viewpoint like
        # Application Cooperation, an unrestricted pull otherwise erases
        # the one thing that distinguishes it from a cross-layer viewpoint
        # like Application Usage.
        _add_neighbour_elements(
            view,
            m,
            on_view,
            uuid_to_id,
            types_by_id,
            exclude_element_patterns,
            v["id"],
            same_layer_only=v.get("include_neighbours") == "same_layer",
        )
    exclude_patterns = _compile_exclude_patterns(v, errors)
    view_rel_types = _connect_view_relationships(view, m, on_view, exclude_patterns, uuid_to_id, types_by_id, v["id"])
    missing = [mid for mid in want if mid not in by_id]
    if missing:
        errors.append(f"view {v['id']} references unknown ids: {missing}")
        return
    check_view_viewpoint(v, view_el_types, view_rel_types, errors)
    _apply_view_layout(view, v, errors)


def _select_view_elements(
    view: Any,
    elements: list[dict[str, Any]],
    by_id: dict[str, Element],
    types_by_id: dict[str, str],
    want: set[str],
    types: set[str],
    scope: set[str],
    exclude_element_patterns: list[dict[str, Any]],
    view_id: str,
) -> tuple[set[str], set[str]]:
    """Add a node to `view` for every element in scope (via `want`/`types`, less
    `exclude_element_patterns`); returns the node uuids and ArchiMate types placed,
    for `add_views`'s relationship/viewpoint passes.
    """
    on_view: set[str] = set()  # element uuids with a node on this view
    view_el_types: set[str] = set()
    for e in elements:
        swept = bool(types) and types_by_id.get(e["id"]) in types and e.get("context", DEFAULT_CONTEXT) in scope
        selected = (e["id"] in want or swept) and not _element_excluded(e["id"], exclude_element_patterns, types_by_id)
        if selected and e["id"] in by_id:
            el = by_id[e["id"]]
            view.add(ref=el, uuid=det_id(view_id, "node", el.uuid))
            on_view.add(el.uuid)
            view_el_types.add(types_by_id[e["id"]])
    return on_view, view_el_types


def _add_neighbour_elements(
    view: Any,
    m: Model,
    on_view: set[str],
    uuid_to_id: dict[str, str],
    types_by_id: dict[str, str],
    exclude_element_patterns: list[dict[str, str | None]],
    view_id: str,
    *,
    same_layer_only: bool = False,
) -> set[str]:
    """`include_neighbours: true` (GH #129 step 3): add a node for every element
    exactly one relationship hop from an element already in `on_view`, whatever
    its `context`. Mutates `on_view` in place so `_connect_view_relationships`
    (run after this) also draws the connecting edge; returns the ArchiMate
    types added (informational only -- the caller does not feed this into
    `check_view_viewpoint`, since a neighbour is incidental boundary context,
    not part of what the view's viewpoint is about). Walks from the view's
    original membership only (`base`), never the set as it grows, so a
    neighbour's own neighbours are not pulled in -- exactly one hop.

    `same_layer_only=True` (`include_neighbours: same_layer`) additionally
    requires the neighbour's ArchiMate layer (`ARCHIMATE_LAYER_OF`) to match
    the on-view element it is one hop from. A neighbour whose own type, or the
    near element's type, is not in `ARCHIMATE_LAYER_OF` (always-allowed
    concepts like Junction/Location) is never filtered by this -- there is no
    layer to compare.

    A neighbour of type Grouping is never pulled in, regardless of
    same_layer_only: a Grouping is a structural container (e.g. sys-platform,
    Composition-parent of nearly every ApplicationComponent), not a thing one
    relationship hop away in the sense GH #129 means -- pulling it in would
    wrap almost every per-context split in the same content-free outer box.
    """
    base = frozenset(on_view)
    added_types: set[str] = set()
    for rel in m.relationships:
        for near, far in ((rel.source, rel.target), (rel.target, rel.source)):
            if near.uuid not in base or far.uuid in on_view:
                continue
            far_id = uuid_to_id.get(far.uuid)
            if far_id is None or not _neighbour_admissible(
                near, far_id, uuid_to_id, types_by_id, exclude_element_patterns, same_layer_only
            ):
                continue
            view.add(ref=far, uuid=det_id(view_id, "node", far.uuid))
            on_view.add(far.uuid)
            added_types.add(types_by_id[far_id])
    return added_types


def _neighbour_admissible(
    near: Any,
    far_id: str,
    uuid_to_id: dict[str, str],
    types_by_id: dict[str, str],
    exclude_element_patterns: list[dict[str, str | None]],
    same_layer_only: bool,
) -> bool:
    """Whether the element `far_id`, one hop from `near`, may be pulled in by
    `_add_neighbour_elements`: not excluded, not a Grouping, and (if
    `same_layer_only`) not in a different known ArchiMate layer from `near`.
    """
    if _element_excluded(far_id, exclude_element_patterns, types_by_id) or types_by_id[far_id] == "Grouping":
        return False
    if not same_layer_only:
        return True
    near_id = uuid_to_id.get(near.uuid)
    near_layer = ARCHIMATE_LAYER_OF.get(types_by_id.get(near_id, "")) if near_id else None
    far_layer = ARCHIMATE_LAYER_OF.get(types_by_id[far_id])
    return near_layer is None or far_layer is None or near_layer == far_layer


def _connect_view_relationships(
    view: Any,
    m: Model,
    on_view: set[str],
    exclude_patterns: list[dict[str, Any]],
    uuid_to_id: dict[str, str],
    types_by_id: dict[str, str],
    view_id: str,
) -> set[str]:
    """Add a connection to `view` for every model relationship whose endpoints are
    both on it (less `exclude_patterns`); returns the ArchiMate relationship types
    connected, for `add_views`'s viewpoint check.
    """
    view_rel_types: set[str] = set()
    for rel in m.relationships:
        if (
            rel.source.uuid in on_view
            and rel.target.uuid in on_view
            and not _relationship_excluded(rel, exclude_patterns, uuid_to_id, types_by_id)
        ):
            view.add_connection(ref=rel, uuid=det_id(view_id, "conn", rel.uuid))
            view_rel_types.add(rel.type)
    return view_rel_types


def _apply_view_layout(view: Any, v: dict[str, Any], errors: list[str]) -> None:
    """Grid layout is deterministic (layer-ordered row-major placement);
    apply_format then applies the ArchiMate per-category node sizes.

    Deliberately `auto_layout` (node placement only), not pyArchimate's
    `apply_layout` wrapper, which also runs `auto_route` -- an A* corridor
    search per connection (pyArchimate/view/layout/routing/obstacle_map.py)
    whose per-connection budget scales with the view's size, so on this
    repo's real merged model (architecture/ + it4it, far bigger than any
    package's own test fixtures) it drove `build`/`render` into a
    multi-hour run. Those routed waypoints are never read back by this
    codebase anyway: add_views's own docstring notes "the diagram skills
    re-lay-out via PlantUML and ignore these coordinates" -- auto_route's
    only effect is cosmetic, visible if someone opens the generated
    .archimate XML directly in Archi: connections draw as straight lines
    instead of routed around obstacles, and nodes stay at auto_layout's
    grid placement instead of auto_route's follow-up routing-driven move
    pass (FR-023) nudging a few to cut crossings.
    """
    cfg = LayoutConfig(alignment="grid", layer_direction="vertical")
    for res in (auto_layout(view, cfg), apply_format(view, cfg)):
        if not res.success:
            errors.append(f"view {v['id']} {res.algorithm_used} failed: {res.error_message}")


def load_all_elements(errors: list[str]) -> list[dict[str, Any]]:
    """First-party `elements.yaml` plus every layer's, each tagged with its context."""
    return tag_contexts(load(ELEMENTS_FILENAME, errors), DEFAULT_CONTEXT) + load_layer_elements(errors)


def load_all_views(errors: list[str]) -> list[dict[str, Any]]:
    """`views.yaml`, the generic `views-viewpoints.yaml`, and every layer's views."""
    return (
        load(VIEWS_FILENAME, errors, optional=True)
        + load("views-viewpoints.yaml", errors, optional=True)
        + load_layers(VIEWS_FILENAME, errors)
    )


def _assemble(
    name: str,
    elements: list[dict[str, Any]],
    rels: list[dict[str, Any]],
    views: list[dict[str, Any]],
    errors: list[str],
) -> tuple[Model | None, list[str], list[str]]:
    """Add `elements`/`rels`/`views` to a fresh `Model` named `name`, running the same
    checks `build_model()` always has. `errors` already carries any YAML-load errors
    the caller collected; this appends to it rather than starting fresh, so a load
    error and a structural one are both reported in one pass.

    Also generates and adds the GH #129 step 2 context Groupings + Aggregations
    (`generate_context_groupings`) and the step 5 context-map Serving edges between
    them (`generate_context_map_relationships`) -- `elements`/`rels` as passed in
    must not already carry them, since that would double-add. The generated content
    is added to the `Model` and made selectable by a view's own `include_types`
    (`add_views` gets `elements + groupings`, so a view like view-context-map can
    sweep `[Grouping]`), but not to what `check_motivation_conventions` below sees:
    those conventions are about first-party content, and a generated
    Grouping/Aggregation/Serving edge has no `desc` worth altitude-checking and no
    motivation-chain role.
    """
    groupings, aggregations = generate_context_groupings(elements)
    context_map_rels = generate_context_map_relationships(elements, rels)
    m = Model(name)
    by_id, types_by_id = add_elements(m, elements + groupings, errors)
    add_relationships(m, rels + aggregations + context_map_rels, by_id, errors)
    seen_views: set[str] = set()
    for v in views:
        if (vid := v.get("id")) is None:
            continue  # add_views reports the missing id
        if vid in seen_views:
            errors.append(f"duplicate view id: {vid}")
        seen_views.add(vid)
    add_views(m, views, elements + groupings, by_id, types_by_id, errors)
    motivation_warnings = check_motivation_conventions(elements, rels, views, types_by_id, errors)
    if errors:
        return None, errors, motivation_warnings
    return m, errors, motivation_warnings


def build_model() -> tuple[Model | None, list[str], list[str]]:
    """Load every YAML layer and assemble the in-memory pyArchimate `Model`.

    Returns `(model, errors, motivation_warnings)`. `model` is `None` when
    `errors` is non-empty -- the caller never writes/validates a model built
    from invalid YAML.
    """
    errors: list[str] = []
    elements = load_all_elements(errors)
    rels = load(RELATIONSHIPS_FILENAME, errors) + load_layers(RELATIONSHIPS_FILENAME, errors)
    views = load_all_views(errors)
    return _assemble(MODEL_NAME, elements, rels, views, errors)


def existing_element_ids() -> set[str]:
    """Every first-party + layer element id currently on disk -- used to de-duplicate
    an id the router synthesizes for a delta element the LLM left blank (data-model.md:
    "id absent until the LLM proposes one or validation assigns one").
    """
    errors: list[str] = []
    elements = load_all_elements(errors)
    return {e["id"] for e in elements if e.get("id")}


def existing_view_ids() -> set[str]:
    """Every view id currently on disk (`views.yaml`, `views-viewpoints.yaml`, and
    every layer's) -- used to de-duplicate an id the router synthesizes for a
    proposed view the LLM left blank, same reason `existing_element_ids()` exists
    for elements.
    """
    errors: list[str] = []
    views = load_all_views(errors)
    return {v["id"] for v in views if v.get("id")}


def existing_elements_and_types() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """`(elements, types_by_id)` loaded once -- `rendering.py`'s `resolve_view_request`
    uses this with `view_element_ids` to resolve an `object_id` against every view in
    one pass, rather than reloading `elements.yaml` per view.
    """
    errors: list[str] = []
    elements = load_all_elements(errors)
    types_by_id: dict[str, str] = {}
    for e in elements:
        eid = e.get("id")
        canon_type = canon(str(e.get("type", "")), [], "existing element") if eid else None
        if eid and canon_type:
            types_by_id[eid] = canon_type
    return elements, types_by_id


def existing_element_types() -> dict[str, str]:
    """Every first-party + layer element id mapped to its canonical ArchiMate type --
    used by `patterns.py` to type-check a proposed relationship's endpoints without
    re-loading/parsing the YAML itself.
    """
    return existing_elements_and_types()[1]


def existing_relationships() -> list[tuple[str, str, str, str]]:
    """Every first-party + layer relationship as ``(type, source, target, label)`` --
    grounds a factual question that needs the connection graph itself (what connects
    to an element, what it realizes, a motivation chain up to a stakeholder), not just
    the element catalogue `propose_delta` was already given.
    """
    errors: list[str] = []
    rels = load(RELATIONSHIPS_FILENAME, errors) + load_layers(RELATIONSHIPS_FILENAME, errors)
    return [
        (str(r.get("type", "")), str(r.get("source", "")), str(r.get("target", "")), str(r.get("label") or ""))
        for r in rels
    ]


_ELEMENT_FIELD_ORDER = ["type", "id", "name", "desc", "props"]
_RELATIONSHIP_FIELD_ORDER = ["type", "source", "target", "label", "props"]
_VIEW_FIELD_ORDER = ["id", "name", "context", "diagram", "viewpoint", "include_types", "members"]


def _append_yaml_flow_entries(path: Path, entries: list[dict[str, Any]], field_order: list[str]) -> None:
    """Append `entries` to `path` as single-line flow-style YAML, under a banner
    comment -- never a full `yaml.safe_dump` rewrite of the file, so none of its
    existing hand-authored comments/grouping/formatting are disturbed (plan.md: an
    applied delta is additive only, FR-001).
    """
    lines = ["\n# --- Conversational authoring: applied via POST /authoring/.../decide (GH #108) ---\n"]
    for entry in entries:
        ordered = {k: entry[k] for k in field_order if entry.get(k) not in (None, {})}
        lines.append(f"- {yaml.safe_dump(ordered, default_flow_style=True, sort_keys=False, width=10**9).strip()}\n")
    with path.open("a") as f:
        f.writelines(lines)


def append_delta(
    elements: list[dict[str, Any]], relationships: list[dict[str, Any]], views: list[dict[str, Any]] | None = None
) -> None:
    """Append an applied Candidate Delta's elements/relationships/views to
    `elements.yaml`/`relationships.yaml`/`views.yaml` (FR-001's apply step, R9) --
    additive only; no existing entry is edited, retired or reordered (plan.md Model
    impact).
    """
    if elements:
        _append_yaml_flow_entries(HERE / ELEMENTS_FILENAME, elements, _ELEMENT_FIELD_ORDER)
    if relationships:
        _append_yaml_flow_entries(HERE / RELATIONSHIPS_FILENAME, relationships, _RELATIONSHIP_FIELD_ORDER)
    if views:
        _append_yaml_flow_entries(HERE / VIEWS_FILENAME, views, _VIEW_FIELD_ORDER)


_VIEW_START_RE = re.compile(r"^- id:\s*(\S+)\s*$")
_MEMBERS_KEY_RE = re.compile(r"^ {2}members:\s*$")
_MEMBERS_ITEM_RE = re.compile(r"^ {4}- (\S+)\s*$")


def _view_block_bounds(lines: list[str], view_id: str) -> tuple[int, int] | None:
    """`[start, end)` line range of the `views.yaml` top-level entry whose first line
    is `- id: <view_id>`, through the line just before the next such line (or EOF) --
    relies on every entry in this file starting with its own `id:` first, which is
    this file's one established convention (no entry starts with another key).
    """
    start = next(
        (i for i, line in enumerate(lines) if (m := _VIEW_START_RE.match(line.rstrip("\n"))) and m.group(1) == view_id),
        None,
    )
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if _VIEW_START_RE.match(lines[i].rstrip("\n"))), len(lines))
    return start, end


def _members_block_bounds(lines: list[str], start: int, end: int) -> tuple[int, int] | None:
    """`[members_key_idx, items_end)` -- the `  members:` key line through its last
    `    - id` item line, within `[start, end)`. `None` if the view has no
    `members:` key at all.
    """
    key_idx = next((i for i in range(start, end) if _MEMBERS_KEY_RE.match(lines[i].rstrip("\n"))), None)
    if key_idx is None:
        return None
    items_end = key_idx + 1
    while items_end < end and _MEMBERS_ITEM_RE.match(lines[items_end].rstrip("\n")):
        items_end += 1
    if items_end < end and lines[items_end].strip().startswith("#"):
        raise ValueError(
            "a comment line immediately follows the members: block this editor just stopped reading -- "
            "refusing to guess whether more members follow it; edit views.yaml by hand for this view instead"
        )
    return key_idx, items_end


def apply_view_membership_edits(edits: list[dict[str, Any]]) -> None:
    """Add/remove existing element ids from an existing view's `members:` list in
    `views.yaml`, in place -- the one existing-view edit this module allows,
    distinct from `append_delta`'s additive-only writes (a view's own curated scope
    is architect-maintained, so changing what it shows isn't the same kind of change
    as adding a wholly new element/relationship/view). Touches only the `members:`
    block of the matching view entry (inserting a new one right after its `- id:`
    line if it has none yet) -- every other line in the file, including that view's
    own other keys, is untouched.

    Raises `ValueError` for a view id not found in `views.yaml` (this editor only
    ever touches the first-party file, never a layer's), or a `members:` layout it
    doesn't recognise -- this file's one established style, a `  members:` key
    followed by `    - id` lines with nothing else interleaved. It never guesses at a
    rewrite it can't do precisely; a Candidate Delta that would hit either case is
    expected to have already been rejected by `merge_candidate`'s own check for the
    first, and this function raising for the second surfaces as the apply-step 500
    FR-002 already treats any other post-write validation failure as.
    """
    path = HERE / VIEWS_FILENAME
    lines = path.read_text().splitlines(keepends=True)
    for edit in edits:
        _apply_membership_edit(lines, edit)
    path.write_text("".join(lines))


def _apply_membership_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Apply one view-membership edit to `lines` (`views.yaml`'s text) in place."""
    view_id = edit["view_id"]
    bounds = _view_block_bounds(lines, view_id)
    if bounds is None:
        raise ValueError(f"no view {view_id!r} in {VIEWS_FILENAME}")
    start, end = bounds
    members_bounds = _members_block_bounds(lines, start, end)
    existing: list[str] = []
    if members_bounds is not None:
        key_idx, items_end = members_bounds
        existing = [
            m.group(1) for line in lines[key_idx + 1 : items_end] if (m := _MEMBERS_ITEM_RE.match(line.rstrip("\n")))
        ]
    remove = set(edit.get("remove", []))
    new_members = [m for m in existing if m not in remove]
    for eid in edit.get("add", []):
        if eid not in new_members:
            new_members.append(eid)
    if members_bounds is None:
        if edit.get("add"):  # else nothing to remove from a view that has no members: key
            lines[start + 1 : start + 1] = ["  members:\n", *(f"    - {m}\n" for m in new_members)]
    else:
        key_idx, items_end = members_bounds
        lines[key_idx:items_end] = [lines[key_idx], *(f"    - {m}\n" for m in new_members)]


# Every top-level entry in elements.yaml/relationships.yaml is either a hand-authored
# block (`- type: X` through its own fields at 2-space indent) or a flow-style one-liner
# appended by `append_delta` (`- {type: X, id: Y, ...}`) -- the only two shapes either
# file uses (ADR-0037 item 8 Consequences).
_TOP_LEVEL_START_RE = re.compile(r"^- (\{|type:\s)")
_BLOCK_FIELD_RE = re.compile(r"^ {2}(\w+):\s*(\S.*+)\s*+$")
# The entry-start line itself (`- type: X`) carries its `type:` field inline after the
# dash, not on its own 2-space-indented line like every other field.
_BLOCK_START_FIELD_RE = re.compile(r"^- (\w+):\s*(\S.*+)\s*+$")


def _strip_inline_comment(raw: str) -> str:
    """`raw` without a trailing whitespace-then-`#` comment, in linear time. Only the
    last line can hold one (a final newline is kept), but the whitespace before the
    `#` may run back across earlier lines. A regex here backtracks on whitespace runs.
    """
    body = raw.removesuffix("\n")
    pos = body.find("#", body.rfind("\n") + 1)
    while pos != -1 and (pos == 0 or not body[pos - 1].isspace()):
        pos = body.find("#", pos + 1)
    return raw if pos == -1 else body[:pos].rstrip() + raw[len(body) :]


def _block_field_value(raw: str) -> str:
    """`raw` with a trailing ` # inline comment` stripped, same convention
    `relationships.yaml` already uses on a `source:`/`target:` line -- left alone for
    a quoted scalar, where a `#` is just a character, not a comment start.
    """
    return raw if raw.startswith(('"', "'")) else _strip_inline_comment(raw)


def _flow_entry_dict(line: str) -> dict[str, Any] | None:
    try:
        parsed = yaml.safe_load(line.rstrip("\n")[2:])
    except yaml.YAMLError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _find_top_level_entry(lines: list[str], matches: Callable[[dict[str, Any]], bool]) -> tuple[int, int, bool] | None:
    """`(start, end, is_flow)` of the first top-level entry for which `matches` its
    fields is true -- a flow one-liner's own parsed dict, or a block entry's fields
    collected from its `  key: value` lines (multi-line values like a folded `desc:`
    are not collected, since nothing here ever needs to match on one).
    """
    i = 0
    while i < len(lines):
        line = lines[i].rstrip("\n")
        if line.startswith("- {"):
            parsed = _flow_entry_dict(line)
            if parsed is not None and matches(parsed):
                return i, i + 1, True
            i += 1
            continue
        if _TOP_LEVEL_START_RE.match(line):
            end = _block_entry_end(lines, i)
            if matches(_block_entry_fields(lines, i, end)):
                return i, end, False
            i = end
            continue
        i += 1
    return None


def _block_entry_end(lines: list[str], start: int) -> int:
    """Index just past the block entry starting at `lines[start]`."""
    end = start + 1
    while end < len(lines) and not _TOP_LEVEL_START_RE.match(lines[end].rstrip("\n")):
        end += 1
    return end


def _block_entry_fields(lines: list[str], start: int, end: int) -> dict[str, Any]:
    """A block entry's `key: value` fields over `lines[start:end]`; the first line
    carries its field inline after the dash.
    """
    return {
        m.group(1): _block_field_value(m.group(2))
        for j in range(start, end)
        if (m := (_BLOCK_START_FIELD_RE if j == start else _BLOCK_FIELD_RE).match(lines[j].rstrip("\n")))
    }


def apply_element_edits(edits: list[dict[str, Any]]) -> None:
    """Rename an existing element in `elements.yaml`, in place (ADR-0037 item 8) --
    `name` only; `desc`/`type` are not editable this way (folded multi-line `desc:`
    values make the same precise, comment-preserving text surgery `apply_view_
    membership_edits` does for `members:` impractical to extend to them safely).

    Raises `ValueError` for an element id not found in `elements.yaml` (merge_candidate
    is expected to have already rejected an unknown id before apply is reached).
    """
    path = HERE / ELEMENTS_FILENAME
    lines = path.read_text().splitlines(keepends=True)
    for edit in edits:
        element_id = edit["id"]

        def _matches_id(f: dict[str, Any], eid: str = element_id) -> bool:
            return f.get("id") == eid

        found = _find_top_level_entry(lines, _matches_id)
        if found is None:
            raise ValueError(f"no element {element_id!r} in {ELEMENTS_FILENAME}")
        start, end, is_flow = found
        if is_flow:
            parsed = _flow_entry_dict(lines[start]) or {}
            parsed["name"] = edit["name"]
            ordered = {k: parsed[k] for k in _ELEMENT_FIELD_ORDER if parsed.get(k) not in (None, {})}
            lines[start] = (
                f"- {yaml.safe_dump(ordered, default_flow_style=True, sort_keys=False, width=10**9).strip()}\n"
            )
        else:
            name_idx = next((i for i in range(start, end) if re.match(r"^ {2}name:", lines[i])), None)
            if name_idx is None:
                raise ValueError(f"element {element_id!r} has no name: line this editor can rewrite")
            dumped = yaml.safe_dump({"name": edit["name"]}, default_flow_style=False, sort_keys=False, width=10**9)
            lines[name_idx] = f"  {dumped.strip()}\n"
    path.write_text("".join(lines))


def apply_element_removals(element_ids: list[str]) -> None:
    """Delete an existing element's whole entry from `elements.yaml`, in place
    (ADR-0037 item 8) -- nothing else in the file is touched. A relationship or view
    still referencing the removed id is not repointed or dropped here; that is caught
    as a `broken_connection`/`orphan_view_node` finding by `merge_candidate`'s
    validation path before apply is ever reached (never silently cascaded).

    Raises `ValueError` for an element id not found in `elements.yaml`.
    """
    path = HERE / ELEMENTS_FILENAME
    lines = path.read_text().splitlines(keepends=True)
    for element_id in element_ids:

        def _matches_id(f: dict[str, Any], eid: str = element_id) -> bool:
            return f.get("id") == eid

        found = _find_top_level_entry(lines, _matches_id)
        if found is None:
            raise ValueError(f"no element {element_id!r} in {ELEMENTS_FILENAME}")
        start, end, _is_flow = found
        del lines[start:end]
    path.write_text("".join(lines))


def apply_relationship_removals(removals: list[dict[str, Any]]) -> None:
    """Delete an existing relationship's whole entry from `relationships.yaml`, in
    place (ADR-0037 item 8), matched by its `(type, source, target)` triple -- a
    relationship has no id of its own. Raises `ValueError` for a removal matching no
    entry in `relationships.yaml`.
    """
    path = HERE / RELATIONSHIPS_FILENAME
    lines = path.read_text().splitlines(keepends=True)
    for removal in removals:
        wanted_type = _type_key(str(removal.get("type", "")))
        source, target = removal.get("source"), removal.get("target")

        def _matches(f: dict[str, Any], wt: str = wanted_type, s: Any = source, t: Any = target) -> bool:
            return _type_key(str(f.get("type", ""))) == wt and f.get("source") == s and f.get("target") == t

        found = _find_top_level_entry(lines, _matches)
        if found is None:
            raise ValueError(f"no relationship {removal.get('type')} {source} -> {target} in {RELATIONSHIPS_FILENAME}")
        start, end, _is_flow = found
        del lines[start:end]
    path.write_text("".join(lines))


def _membership_edited_view(view: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    """`view` with `edit`'s `add`/`remove` element ids applied to its `members:` list
    -- order preserved for survivors, added ids appended, never duplicated.
    """
    members = [m for m in (view.get("members") or []) if m not in edit.get("remove", [])]
    for eid in edit.get("add", []):
        if eid not in members:
            members.append(eid)
    return {**view, "members": members}


def _apply_membership_edits_for_validation(
    views: list[dict[str, Any]], edits: list[dict[str, Any]], errors: list[str]
) -> list[dict[str, Any]]:
    """`views` with each of `edits` applied to the view it names, in order -- used by
    `merge_candidate` so a proposed membership edit is checked (unknown member id,
    etc.) against the *resulting* view, the same way a proposed view itself is
    checked. Two edits naming the same view (e.g. accumulated across separate
    `propose` turns in one session) are both applied, each to the previous edit's
    result, the same cumulative way `apply_view_membership_edits` applies them to
    `views.yaml` -- collapsing them to only the last would validate a different
    membership than the one actually written. An edit naming a view id that doesn't
    exist is reported the same way `add_views` reports any other unknown reference,
    rather than silently ignored.
    """
    named_ids = {e["view_id"] for e in edits}
    edited = []
    for v in views:
        for edit in edits:
            if edit["view_id"] == v.get("id"):
                v = _membership_edited_view(v, edit)
        edited.append(v)
    for view_id in named_ids - {v.get("id") for v in views}:
        errors.append(f"view membership edit references unknown view id: {view_id}")
    return edited


def _apply_element_edits_for_validation(
    elements: list[dict[str, Any]], edits: list[dict[str, Any]], errors: list[str]
) -> list[dict[str, Any]]:
    """`elements` with each of `edits`' `name` applied to the element it names (ADR-0037
    item 8: rename only -- `desc`/`type` are not editable this way). An edit naming an
    element id that doesn't exist is reported the same way any other unknown reference is.
    """
    edits_by_id = {e["id"]: e for e in edits}
    edited = [{**e, "name": edits_by_id[e["id"]]["name"]} if e.get("id") in edits_by_id else e for e in elements]
    for element_id in edits_by_id.keys() - {e.get("id") for e in elements}:
        errors.append(f"element edit references unknown element id: {element_id}")
    return edited


def _apply_element_removals_for_validation(
    elements: list[dict[str, Any]], removals: list[str], errors: list[str]
) -> list[dict[str, Any]]:
    """`elements` with each id in `removals` dropped, one at a time -- a removal
    repeating an id already dropped earlier in the same list (e.g. accumulated
    across separate `propose` turns in one session) is reported as unknown, the
    same way `apply_element_removals` would raise for it at apply time: that writer
    deletes sequentially and has nothing left to find the second time, so validation
    checking the whole list against the original element set (tolerating duplicates
    as a set) would pass a delta that then crashes on apply. A removal naming an
    unknown id is reported; a removal leaving a dangling relationship endpoint
    elsewhere is not caught here -- it surfaces as `validate_model`'s usual
    `broken_connection` finding once the resulting elements/relationships are
    assembled into a `Model` (ADR-0037 item 8: never silently cascaded).
    """
    remaining = list(elements)
    for element_id in removals:
        present_ids = {e.get("id") for e in remaining}
        if element_id not in present_ids:
            errors.append(f"element removal references unknown element id: {element_id}")
            continue
        remaining = [e for e in remaining if e.get("id") != element_id]
    return remaining


def _type_key(raw: str) -> str:
    """Case/separator-insensitive key for an ArchiMate type name, for comparing a
    removal's `type` against a loaded relationship's -- same normalization `canon` uses,
    without `canon`'s side effect of appending to an errors list for an unknown name.
    """
    return str(raw).strip().replace("_", "").replace("-", "").lower()


def _apply_relationship_removals_for_validation(
    relationships: list[dict[str, Any]], removals: list[dict[str, Any]], errors: list[str]
) -> list[dict[str, Any]]:
    """`relationships` with the first relationship matching each of `removals`' (type,
    source, target) triple dropped. A removal matching nothing is reported rather than
    silently ignored.
    """
    remaining = list(relationships)
    for removal in removals:
        wanted_type = _type_key(str(removal.get("type", "")))
        match = next(
            (
                i
                for i, r in enumerate(remaining)
                if _type_key(str(r.get("type", ""))) == wanted_type
                and r.get("source") == removal.get("source")
                and r.get("target") == removal.get("target")
            ),
            None,
        )
        if match is None:
            errors.append(
                "relationship removal references no matching relationship: "
                f"{removal.get('type')} {removal.get('source')} -> {removal.get('target')}"
            )
            continue
        remaining.pop(match)
    return remaining


def _merged_candidate_parts(
    delta_elements: list[dict[str, Any]],
    delta_relationships: list[dict[str, Any]],
    delta_views: list[dict[str, Any]] | None = None,
    delta_view_membership_edits: list[dict[str, Any]] | None = None,
    delta_element_edits: list[dict[str, Any]] | None = None,
    delta_element_removals: list[str] | None = None,
    delta_relationship_removals: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """The on-disk model with every part of a Candidate Delta applied, as
    `(elements, relationships, views, errors)` ready for `_assemble` -- shared by
    `merge_candidate` (validation) and `preview_model` (rendering) so a preview shows
    exactly what validation checked.
    """
    errors: list[str] = []
    elements = load_all_elements(errors) + list(delta_elements)
    if delta_element_edits:
        elements = _apply_element_edits_for_validation(elements, delta_element_edits, errors)
    if delta_element_removals:
        elements = _apply_element_removals_for_validation(elements, delta_element_removals, errors)
    rels = (
        load(RELATIONSHIPS_FILENAME, errors) + load_layers(RELATIONSHIPS_FILENAME, errors) + list(delta_relationships)
    )
    if delta_relationship_removals:
        rels = _apply_relationship_removals_for_validation(rels, delta_relationship_removals, errors)
    views = load_all_views(errors) + list(delta_views or [])
    if delta_view_membership_edits:
        views = _apply_membership_edits_for_validation(views, delta_view_membership_edits, errors)
    return elements, rels, views, errors


def merge_candidate(
    delta_elements: list[dict[str, Any]],
    delta_relationships: list[dict[str, Any]],
    delta_views: list[dict[str, Any]] | None = None,
    delta_view_membership_edits: list[dict[str, Any]] | None = None,
    delta_element_edits: list[dict[str, Any]] | None = None,
    delta_element_removals: list[str] | None = None,
    delta_relationship_removals: list[dict[str, Any]] | None = None,
) -> tuple[Model | None, list[str], list[str]]:
    """Load the current YAML model from disk, merge a Candidate Delta's elements/
    relationships/views on top, and assemble+check the whole resulting in-memory
    model (FR-002, R9) -- never the delta in isolation, so a change that is valid on
    its own but breaks referential integrity elsewhere is also caught (a proposed
    view's `context`/`include_types`/`members` are checked the same way `add_views`
    always checks them -- unknown context, unknown type, unknown member id, a
    colliding view id, viewpoint conformance; same for the resulting `members:` of an
    existing view a `delta_view_membership_edits` entry would add to/remove from, and
    for a renamed/removed existing element or a removed existing relationship,
    ADR-0037 item 8). Nothing is written to disk; the delta is additive-plus-these-
    narrow-edits only, same as `build_model()` otherwise.
    """
    parts = _merged_candidate_parts(
        delta_elements,
        delta_relationships,
        delta_views,
        delta_view_membership_edits,
        delta_element_edits,
        delta_element_removals,
        delta_relationship_removals,
    )
    return _assemble("candidate-delta", *parts)


def preview_model(
    delta_elements: list[dict[str, Any]],
    delta_relationships: list[dict[str, Any]],
    view: dict[str, Any],
    delta_views: list[dict[str, Any]] | None = None,
    delta_view_membership_edits: list[dict[str, Any]] | None = None,
    delta_element_edits: list[dict[str, Any]] | None = None,
    delta_element_removals: list[str] | None = None,
    delta_relationship_removals: list[dict[str, Any]] | None = None,
) -> tuple[Model | None, list[str]]:
    """The model with a whole Candidate Delta merged in, for rendering `view` as it
    *would* look -- nothing is written. New elements are marked "+" and renamed ones
    "~"; both are added to the view's members, with the endpoints of new relationships,
    so a members-listed view shows them. A removed element is dropped from every view's
    members, with any relationship still touching it, so it disappears from the preview
    instead of failing it, and a proposed view is drawn without its `viewpoint` tag, so
    a viewpoint it doesn't conform to doesn't hide it. Whether either may be applied is
    `merge_candidate`'s call, reported as findings.
    """
    marked = [{**e, "name": f"+ {e.get('name', e.get('id', ''))}"} for e in delta_elements]
    marked_edits = [{**e, "name": f"~ {e.get('name', '')}"} for e in delta_element_edits or []]
    elements, rels, views, errors = _merged_candidate_parts(
        marked,
        delta_relationships,
        [{k: v for k, v in view_.items() if k != "viewpoint"} for view_ in delta_views or []],
        delta_view_membership_edits,
        marked_edits,
        delta_element_removals,
        delta_relationship_removals,
    )
    shown = [e["id"] for e in [*delta_elements, *(delta_element_edits or [])] if e.get("id")]
    shown += [end for r in delta_relationships for end in (r.get("source"), r.get("target")) if end]
    removed = set(delta_element_removals or [])
    rels = [r for r in rels if r.get("source") not in removed and r.get("target") not in removed]
    previewed_views = []
    for v in views:
        members = [*(v.get("members") or []), *(shown if v.get("id") == view.get("id") else [])]
        kept = [m for m in members if m not in removed]
        previewed_views.append({**v, "members": kept} if kept or v.get("members") else v)
    model, errors, _warnings = _assemble("candidate-preview", elements, rels, previewed_views, errors)
    return model, errors


def _load_model_for_validation(path_or_model: str | Path | Model) -> tuple[Model, str]:
    """The `Model` to validate plus its display label -- as-is if already loaded,
    else read from disk (see `validate_model`'s docstring for the two contracts).
    """
    if isinstance(path_or_model, Model):
        return path_or_model, "<in-memory>"
    model = Model("validate")
    try:
        # pyArchimate's Model.read() calls sys.exit(1) on an unreadable file
        # instead of raising -- normalise that to a real exception so the
        # CLI's `except Exception` handler can report it cleanly instead of
        # the process crashing with an uncaught SystemExit.
        model.read(str(path_or_model))
    except SystemExit as exc:  # NOSONAR python:S5754 -- converting it IS the point, see above
        raise OSError(f"could not read {path_or_model!s} as an ArchiMate model") from exc
    return model, str(path_or_model)


def _relationship_matrix_findings(model: Model) -> list[dict[str, Any]]:
    """Check #1: relationship-matrix legality, endpoint by endpoint."""
    findings: list[dict[str, Any]] = []
    for rel in model.relationships:
        src = getattr(rel.source, "type", None)
        tgt = getattr(rel.target, "type", None)
        if src is None or tgt is None:
            findings.append(
                {
                    "check": "dangling_relationship",
                    "id": rel.uuid,
                    "detail": f"{rel.type} has a missing endpoint",
                }
            )
        elif not check_valid_relationship(rel.type, src, tgt):
            findings.append(
                {
                    "check": "illegal_relationship",
                    "id": rel.uuid,
                    "detail": f"{rel.type}: {src} -> {tgt} is not permitted by the ArchiMate 3.2 matrix",
                    # Structured fields alongside `detail` -- fixes.py (R14) reads
                    # these to compute the nearest legal relationship type without
                    # parsing the human-readable message back apart.
                    "rel_type": rel.type,
                    "source_type": src,
                    "target_type": tgt,
                }
            )
    return findings


def validate_model(path_or_model: str | Path | Model) -> dict[str, Any]:
    """Run pyArchimate's metamodel + referential-integrity checks.

    Ported from `.claude/skills/model-archimate/scripts/validate.py` -- accepts
    either a path to an Open Group Exchange Format XML file (the skill script's
    original contract, still used by the CLI `validate` subcommand) or an
    already-loaded `Model` (used by the in-memory validate-before-write path,
    R9), so the same checks run identically from a live Model as from disk.
    """
    model, path_label = _load_model_for_validation(path_or_model)
    findings = _relationship_matrix_findings(model)

    # 2. Model-wide re-validation (catches anything the per-rel loop missed).
    for rel_uuid in model.check_invalid_relationships() or []:
        if not any(f["id"] == rel_uuid for f in findings):
            findings.append(
                {"check": "invalid_relationship", "id": rel_uuid, "detail": "fails check_invalid_relationships()"}
            )

    # 3. Referential integrity.
    for cid in model.check_invalid_conn() or []:
        findings.append({"check": "broken_connection", "id": cid, "detail": "connection with a broken reference"})
    for nid in model.check_invalid_nodes() or []:
        findings.append({"check": "orphan_view_node", "id": nid, "detail": "view node references an unknown element"})

    return {
        "path": path_label,
        "elements": len(model.elements),
        "relationships": len(model.relationships),
        "views": len(model.views),
        "findings": findings,
        "clean": not findings,
    }


def write_and_validate() -> tuple[int, list[str], list[str], dict[str, Any] | None]:
    """Build the model from YAML, write `OUT`, then validate it.

    Returns `(exit_code, build_errors, motivation_warnings, validation_result)`.
    `exit_code` is 2 on a build error (nothing written), else the validator's
    own exit convention (0 clean, 1 invalid). Mirrors `build.py`'s previous
    `main()` exactly, just returning data instead of printing/exiting, so the
    CLI `build` subcommand owns all user-facing output.
    """
    model, errors, warnings = build_model()
    if model is None:
        return 2, errors, warnings, None

    model.write(str(OUT))
    result = validate_model(OUT)
    return (0 if result["clean"] else 1), errors, warnings, result
