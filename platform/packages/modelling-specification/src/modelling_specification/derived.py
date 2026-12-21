#!/usr/bin/env python3
"""Flag explicit relationships that look like ArchiMate *derived* relationships.

ArchiMate 3.2 §3.5 defines a derivation rule: given A --r1--> B --r2--> C, a
relationship A --r3--> C may be *derived* (not modelled) where r3 is implied
by the pair (r1, r2) per Appendix B.2's derivation rules (DR2, DR3, DR5, DR7,
DR8). Nothing stops a model from carrying both the two-hop chain *and* an
explicit direct relationship that duplicates what the chain already implies.
This module looks for that duplication so it can be flagged instead of
silently kept.

Ported from `.claude/skills/model-archimate/scripts/check_derived.py` (ADR-0045
amendment, GH #238) -- that script now shells into this package's CLI
`check-derived` subcommand, matching `validate.py`'s existing wrapper pattern.
ADR-0045's original Consequences section left this logic out of the package as
"advisory-only, no automated pipeline caller"; the `check-derived` subcommand
is that caller now, so it has moved in alongside `validate.py`/`viewpoints.py`.

Computation is delegated to ``pyArchimate.derivation``, which implements
DR2/DR3/DR5/DR7/DR8 for the seven "certain" relationship types (Composition,
Aggregation, Assignment, Realization, Serving, Triggering, Flow) chained
through a single intermediate element.

Extended scope (``include_dependency=True``) is enabled by default here:
Access, Influence, and Association also become eligible to
participate in chains, plus one additional best-effort rule from Appendix
B.3 (Influence-then-structural, forward, in-line, derives Influence). Access
and Association remain chainable but yield no derivation of their own --
see ``pyArchimate.derivation``'s module docstring for the full rationale.
Pass ``--strict`` to fall back to the narrower default (dependency types
excluded) if the extended scope turns out to be too noisy for a given model.

Specialization is out of scope for both modes: its derivation rule carries
generalisation semantics that chain discovery does not model.

Advisory only: exit 0 always. This is a warn-don't-block check, run
alongside `validate.py`, not a metamodel legality check.

Accepted exceptions (GH #99): a finding that is a deliberate, reviewed
duplication rather than an authoring mistake can be recorded in
`SERVING_EXCEPTIONS` / `_accepted_reason` below with a one-line reason,
instead of being removed from the source model. Accepted findings still
print (so the full picture stays visible) but are labelled `[accepted]` and
excluded from the "unexplained" count the exit summary is based on.

    poetry run python -m modelling_specification.derived MODEL[.archimate|.xml] [--json] [--strict]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pyArchimate import Model
from pyArchimate.derivation import find_duplicate_relationships

# --- Accepted exceptions (GH #99) ----------------------------------------
#
# Exact (type, source name, target name) duplicates that were reviewed and
# kept deliberately, each with a one-line reason. These are first-party,
# hand-authored relationships where the direct edge carries presentational
# weight the chain alone doesn't: the C4 projection (`diagram-c4`) only
# promotes ApplicationComponent elements to containers, so a chain that
# routes through an ApplicationInterface (e.g. `if-catalog-ui`,
# `if-twin-read-path`) disappears at the container level unless the direct
# Serving edge is also modelled. See `architecture/model/relationships.yaml`
# for the matching inline comments.
SERVING_EXCEPTIONS: dict[tuple[str, str, str], str] = {
    (
        "Serving",
        "Controls & Compliance Catalog",
        "Compliance Officer / Auditor",
    ): "kept for the C4 container view: if-catalog-ui (an ApplicationInterface) is dropped from the C4 projection, so this direct edge is the only one left there.",
    (
        "Serving",
        "Digital Twin & Knowledge Graph",
        "Schema Visualiser API",
    ): "kept for the C4 container view: if-twin-read-path (an ApplicationInterface) is dropped from the C4 projection, so this direct edge is the only one left there.",
    (
        "Serving",
        "Portal",
        "Compliance Officer / Auditor",
    ): "kept for the C4 container view: if-portal-ui (an ApplicationInterface) is dropped from the C4 projection, so this direct edge is the only one left there.",
}

# Any Flow duplicate between two IT4IT value-stream elements (names
# "IT4IT: ..."): the vendored third_party/it4it relationships.yaml (ADR-0029)
# carries the IT4IT standard's own dense, multi-directional value-stream Flow
# diagram verbatim rather than a simple chain -- several stream pairs flow
# both ways in the source standard itself. That is reference-model content
# this repo does not hand-edit; see third_party/it4it/relationships.yaml's
# "Stream-to-stream network" comment and ADR-0029 ("no touchpoint-filtering
# -- build.py imports the whole vendored file").
IT4IT_FLOW_EXCEPTION_REASON = (
    "vendored verbatim from the IT4IT standard's own dense, multi-directional "
    "value-stream Flow diagram (ADR-0029, third_party/it4it); not a local "
    "modelling duplication to prune."
)


def _accepted_reason(finding: dict[str, Any]) -> str | None:
    """Return the one-line reason a finding is an accepted exception, else None."""
    if (
        finding["type"] == "Flow"
        and finding["source"].startswith("IT4IT: ")
        and finding["target"].startswith("IT4IT: ")
    ):
        return IT4IT_FLOW_EXCEPTION_REASON
    return SERVING_EXCEPTIONS.get((finding["type"], finding["source"], finding["target"]))


def check(path: str, include_dependency: bool = True) -> dict[str, Any]:
    """Flag explicit relationships in `path` that duplicate an ArchiMate-derived one.

    Args:
        path: An ArchiMate model file (`.archimate` or `.xml`).
        include_dependency: Extended scope -- also chain Access/Influence/Association
            (see module docstring); `--strict` passes `False` for the narrower default.

    Returns:
        A dict with `path`, `checked_relationships`, `extended_scope`, `findings`
        (each with an `accepted_reason`, or `None`), `unexplained_count` and `clean`.
    """
    model = Model("check_derived")
    model.read(path)

    findings = []
    for duplicate in find_duplicate_relationships(model, include_dependency=include_dependency):
        rel = duplicate.relationship
        for chain in duplicate.implying_chains:
            via = chain.intermediate
            # Invariants guaranteed by find_duplicate_relationships(): a chain's first/
            # last leg always resolves to a real source/target Element, and this call's
            # default max_chain_length=2 means `intermediate` is always one Element, never
            # a list (see RelationshipChain.intermediate's own docstring).
            source = chain.leg1.source
            target = chain.leg2.target
            assert source is not None, "chain invariant violated: leg1 has no resolvable source"
            assert target is not None, "chain invariant violated: leg2 has no resolvable target"
            assert not isinstance(via, list), "two-leg chain invariant violated: intermediate is a list"
            finding = {
                "relationship": rel.uuid,
                "type": rel.type,
                "source": source.name,
                "target": target.name,
                "via": via.name,
                "chain": f"{chain.leg1.type} then {chain.leg2.type}",
                "detail": (
                    f"{rel.type} {source.name!r} -> "
                    f"{target.name!r} duplicates the derived relationship "
                    f"already implied by {chain.leg1.type} -> {via.name!r} -> {chain.leg2.type}"
                ),
            }
            finding["accepted_reason"] = _accepted_reason(finding)
            findings.append(finding)

    unexplained = [f for f in findings if not f["accepted_reason"]]

    return {
        "path": path,
        "checked_relationships": len(model.rels_dict),
        "extended_scope": include_dependency,
        "findings": findings,
        "unexplained_count": len(unexplained),
        "clean": not unexplained,
    }


def _cmd_check(model: str, *, json_output: bool, strict: bool) -> int:
    """Run the check and print its result; shared by ``main()`` and the package CLI.

    Returns:
        Process exit code: 0 on success (advisory only), 2 on a loader/parse error.
    """
    try:
        result = check(model, include_dependency=not strict)
    except Exception as exc:  # noqa: BLE001 - surface any loader/parse error
        if json_output:
            print(json.dumps({"path": model, "error": str(exc), "clean": False}))
        else:
            sys.stderr.write(f"could not load {model}: {exc}\n")
        return 2

    if json_output:
        print(json.dumps(result, indent=2))
    else:
        scope = "extended" if result["extended_scope"] else "strict"
        print(f"{result['path']}: {result['checked_relationships']} relationships checked ({scope} scope)")
        if not result["findings"]:
            print("no likely-derived relationships found")
        else:
            accepted = [f for f in result["findings"] if f["accepted_reason"]]
            unexplained = [f for f in result["findings"] if not f["accepted_reason"]]
            print(
                f"{len(result['findings'])} possible derived relationship(s) found "
                f"({len(accepted)} accepted exception(s), {len(unexplained)} unexplained):"
            )
            for f in unexplained:
                print(f"  [{f['type']}] {f['detail']}")
            for f in accepted:
                print(f"  [{f['type']}] [accepted] {f['detail']} — {f['accepted_reason']}")

    return 0  # advisory only -- never fails the build


def main() -> int:
    """Run the ``MODEL [--json] [--strict]`` command-line entry point.

    Returns:
        Process exit code: 0 always (advisory only).
    """
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="use the narrower Appendix B.2 scope only (exclude Access/Influence/Association chaining)",
    )
    args = ap.parse_args()

    return _cmd_check(args.model, json_output=args.json, strict=args.strict)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
