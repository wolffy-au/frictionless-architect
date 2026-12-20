"""CLI entry point for the modelling-specification package.

Root's `architecture/model/build.py`, `architecture/model/render_diagrams.py` and the
`model-archimate` skill's `validate.py` are now thin wrappers shelling into this CLI
(ADR-0037, R2) -- `poetry run --directory platform python -m modelling_specification.cli
build|render|validate`. This is the one place the three entry points' behaviour lives.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from pathlib import Path


def _load_config_table(explicit_path: str | None) -> tuple[dict[str, str], Path | None]:
    """The `[tool.modelling_specification]` table from `explicit_path`, or the nearest
    `pyproject.toml` found by walking up from the current directory, paired with the
    path it came from; `({}, None)` if neither exists or the table is absent. Only
    `model_dir`/`model_name`/`c4_system` matter to callers — any other key present in
    the table is ignored.
    """
    if explicit_path is not None:
        candidates = [Path(explicit_path)]
    else:
        candidates = [d / "pyproject.toml" for d in [Path.cwd(), *Path.cwd().parents]]

    for candidate in candidates:
        if not candidate.is_file():
            continue
        with candidate.open("rb") as f:
            data = tomllib.load(f)
        return data.get("tool", {}).get("modelling_specification", {}), candidate
    return {}, None


def _resolve_settings(args: argparse.Namespace) -> dict[str, str]:
    """Resolve model_dir/model_name/c4_system in CLI-flag > env-var > config-file >
    default order, setting the matching `FRICTIONLESS_*` environment variable for a
    value that came from the CLI flag or the config file (never for one already set in
    the environment). Must run before `modelling_specification.model_io` is first
    imported, since that module resolves its own constants from the environment at
    import time.

    Returns a map of `FRICTIONLESS_*` env var name -> human-readable source
    description, for any setting this call touched or found already set, so a later
    `ValueError` from `model_io`'s own validation can name which source produced the
    offending value (FR-010).
    """
    config, config_path = _load_config_table(args.config)
    settings = {
        "model_dir": ("FRICTIONLESS_MODEL_DIR", "--model-dir", args.model_dir),
        "model_name": ("FRICTIONLESS_MODEL_NAME", "--model-name", args.model_name),
        "c4_system": ("FRICTIONLESS_C4_SYSTEM", "--c4-system", args.c4_system),
    }
    sources: dict[str, str] = {}
    for key, (env_name, flag_name, flag_value) in settings.items():
        if flag_value is not None:
            os.environ[env_name] = flag_value
            sources[env_name] = f"the {flag_name} flag"
        elif os.environ.get(env_name):
            sources[env_name] = f"the {env_name} environment variable"
        elif key in config:
            os.environ[env_name] = str(config[key])
            sources[env_name] = f"the config file ({config_path})"
    return sources


def _describe_error(exc: ValueError, sources: dict[str, str]) -> str:
    """Augment `exc`'s message with which source produced the offending setting
    (FR-010), when the message names one of our `FRICTIONLESS_*` env vars.
    """
    message = str(exc)
    for env_name, source in sources.items():
        if message.startswith(f"{env_name}="):
            return f"{message} (set via {source})"
    return message


def _build(_args: argparse.Namespace) -> int:
    from modelling_specification import model_io

    code, errors, warnings, result = model_io.write_and_validate()
    for msg in errors:
        sys.stderr.write(f"error: {msg}\n")
    if not errors:
        for msg in warnings:
            print(msg)
        assert result is not None
        print(
            f"wrote {model_io.project_relative(model_io.OUT)}  "
            f"({result['elements']} elements, {result['relationships']} relationships)"
        )
        if result["clean"]:
            print("VALID — no metamodel or referential-integrity violations")
        else:
            print(f"INVALID — {len(result['findings'])} finding(s):")
            for f in result["findings"]:
                print(f"  [{f['check']}] {f['id']}: {f['detail']}")
    return code


def _report_render_result(code: int, stale: list[str], orphan: list[str], check: bool) -> int:
    """Print `render_diagrams()`'s result in `render`/`pipeline`'s shared reporting shape."""
    if check:
        for f in stale:
            print(f"STALE   {f}")
        for f in orphan:
            print(f"ORPHAN  {f}")
        if stale or orphan:
            print("\nrun: poetry run python -m modelling_specification.cli render")
        else:
            print("diagrams up to date")
        return code
    for f in stale:
        print(f"regenerated {f}")
    for f in orphan:
        print(f"removed {f}")
    if not (stale or orphan):
        print("diagrams already up to date, nothing regenerated")
    return code


def _render(args: argparse.Namespace) -> int:
    from modelling_specification import rendering

    code, stale, orphan = rendering.render_diagrams(check=args.check, svg=not args.no_svg)
    if code == 2:
        sys.stderr.write(f"{rendering.MODEL_REL} missing — run `build` first\n")
        return 2
    return _report_render_result(code, stale, orphan, args.check)


def _validate(args: argparse.Namespace) -> int:
    from modelling_specification import model_io

    try:
        result = model_io.validate_model(args.model)
    except Exception as exc:  # noqa: BLE001 - surface any loader/parse error
        if args.json:
            print(json.dumps({"path": args.model, "error": str(exc), "clean": False}))
        else:
            sys.stderr.write(f"could not load {args.model}: {exc}\n")
        return 2

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"{result['path']}: {result['elements']} elements, "
            f"{result['relationships']} relationships, {result['views']} views"
        )
        if result["clean"]:
            print("VALID — no metamodel or referential-integrity violations")
        else:
            print(f"INVALID — {len(result['findings'])} finding(s):")
            for f in result["findings"]:
                print(f"  [{f['check']}] {f['id']}: {f['detail']}")
    return 0 if result["clean"] else 1


def _pipeline(args: argparse.Namespace) -> int:
    from modelling_specification import model_io, rendering

    code, errors, _warnings, result = model_io.write_and_validate()
    if errors:
        for msg in errors:
            sys.stderr.write(f"error: {msg}\n")
        return code
    assert result is not None
    print(
        f"wrote {model_io.project_relative(model_io.OUT)}  "
        f"({result['elements']} elements, {result['relationships']} relationships)"
    )
    if not result["clean"]:
        print(f"INVALID — {len(result['findings'])} finding(s):")
        for f in result["findings"]:
            print(f"  [{f['check']}] {f['id']}: {f['detail']}")
        return 1

    render_code, stale, orphan = rendering.render_diagrams(check=args.check, svg=not args.no_svg)
    return _report_render_result(render_code, stale, orphan, args.check)


def _viewpoint_list(_args: argparse.Namespace) -> int:
    from modelling_specification.viewpoints import _cmd_list

    return _cmd_list()


def _viewpoint_show(args: argparse.Namespace) -> int:
    from modelling_specification.viewpoints import _cmd_show

    return _cmd_show(args.slug)


def _viewpoint_check(args: argparse.Namespace) -> int:
    from modelling_specification.viewpoints import _cmd_check

    return _cmd_check(args.model, args.view, args.viewpoint)


def _check_derived(args: argparse.Namespace) -> int:
    from modelling_specification import derived

    try:
        result = derived.check(args.model, include_dependency=not args.strict)
    except Exception as exc:  # noqa: BLE001 - surface any loader/parse error
        if args.json:
            print(json.dumps({"path": args.model, "error": str(exc), "clean": False}))
        else:
            sys.stderr.write(f"could not load {args.model}: {exc}\n")
        return 2

    if args.json:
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
    return 0  # advisory only — never fails the build


def main(argv: list[str] | None = None) -> int:
    """Run the ``build``, ``render``, ``validate``, ``pipeline``, ``viewpoint-list``,
    ``viewpoint-show``, ``viewpoint-check`` or ``check-derived`` subcommand.

    Args:
        argv: Command-line arguments; defaults to ``sys.argv[1:]``.

    Returns:
        The process exit code: 0 on success, 1 when the model is invalid or diagrams
        are stale (``render --check``/``pipeline --check``), 2 on an error.
    """
    ap = argparse.ArgumentParser(prog="modelling_specification", description=__doc__)
    ap.add_argument("--model-dir", help="override FRICTIONLESS_MODEL_DIR / the config file's model_dir")
    ap.add_argument("--model-name", help="override FRICTIONLESS_MODEL_NAME / the config file's model_name")
    ap.add_argument("--c4-system", help="override FRICTIONLESS_C4_SYSTEM / the config file's c4_system")
    ap.add_argument("--config", help="path to a TOML file to read [tool.modelling_specification] from")
    sub = ap.add_subparsers(dest="command", required=True)

    sub.add_parser("build", help="load elements.yaml/relationships.yaml/views.yaml, write and validate the XML")

    render_ap = sub.add_parser("render", help="regenerate diagrams from the built XML")
    render_ap.add_argument("--check", action="store_true", help="fail if committed diagrams are stale")
    render_ap.add_argument("--no-svg", action="store_true", help="write .puml only")

    validate_ap = sub.add_parser("validate", help="run pyArchimate's metamodel checks against a model file")
    validate_ap.add_argument("model")
    validate_ap.add_argument("--json", action="store_true", help="machine-readable output")

    pipeline_ap = sub.add_parser("pipeline", help="run build, validate and render in sequence")
    pipeline_ap.add_argument("--check", action="store_true", help="fail if committed diagrams are stale")
    pipeline_ap.add_argument("--no-svg", action="store_true", help="write .puml only")

    sub.add_parser("viewpoint-list", help="list every known ArchiMate viewpoint slug")

    viewpoint_show_ap = sub.add_parser("viewpoint-show", help="print one viewpoint definition")
    viewpoint_show_ap.add_argument("slug")

    viewpoint_check_ap = sub.add_parser("viewpoint-check", help="check a view in a model against a viewpoint")
    viewpoint_check_ap.add_argument("model")
    viewpoint_check_ap.add_argument("--view", required=True)
    viewpoint_check_ap.add_argument("--viewpoint", required=True)

    check_derived_ap = sub.add_parser(
        "check-derived", help="flag explicit relationships duplicating an implied derived relationship"
    )
    check_derived_ap.add_argument("model")
    check_derived_ap.add_argument("--json", action="store_true", help="machine-readable output")
    check_derived_ap.add_argument(
        "--strict", action="store_true", help="narrower Appendix B.2 scope only (exclude dependency-type chaining)"
    )

    args = ap.parse_args(argv)
    sources = _resolve_settings(args)

    handler = {
        "build": _build,
        "render": _render,
        "validate": _validate,
        "pipeline": _pipeline,
        "viewpoint-list": _viewpoint_list,
        "viewpoint-show": _viewpoint_show,
        "viewpoint-check": _viewpoint_check,
        "check-derived": _check_derived,
    }[args.command]
    try:
        return handler(args)
    except ValueError as exc:
        # model_io.env_dir()/_model_name() raise this at import time, from whichever
        # handler first imports model_io — report which source set the bad value.
        sys.stderr.write(f"error: {_describe_error(exc, sources)}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
