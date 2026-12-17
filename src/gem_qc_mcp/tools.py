"""The tool functions. Each returns a JSON-ready dict with a "status" field.

"status" is "ok" or "error". Errors carry "error" (a short code) and "message".
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MAX_LISTED = 50  # longest list returned in one response
MEMOTE_TIMEOUT_S = 900
_memote_cache: dict[tuple[str, int], dict] = {}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _error(code: str, message: str) -> dict[str, Any]:
    return {"status": "error", "error": code, "message": message}


def _guard(func):
    """Turn ToolError and unexpected failures into an error dict."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ToolError as exc:
            return _error(exc.code, exc.message)
        except Exception as exc:  # a tool must never crash the server
            return _error("internal_error", f"{type(exc).__name__}: {exc}")

    return wrapper


def _workspace() -> Path:
    """The only folder tools may read from and write to: GEM_QC_WORKSPACE, else the working directory."""
    root = os.environ.get("GEM_QC_WORKSPACE")
    return Path(root).expanduser().resolve() if root else Path.cwd().resolve()


def _check_in_workspace(path: Path) -> None:
    root = _workspace()
    if root not in (path, *path.parents):
        raise ToolError("forbidden_path", f"{path} is outside the workspace {root}")


def _input_path(path: str) -> Path:
    resolved = Path(path).expanduser().resolve()
    _check_in_workspace(resolved)
    if not resolved.is_file():
        raise ToolError("file_not_found", f"no such file: {resolved}")
    return resolved


def _output_path(path: str, source: Path) -> Path:
    resolved = Path(path).expanduser().resolve()
    _check_in_workspace(resolved)
    if resolved == source or resolved.exists():
        raise ToolError("output_exists", f"refusing to overwrite {resolved}")
    if not resolved.parent.is_dir():
        raise ToolError("bad_output_path", f"directory does not exist: {resolved.parent}")
    return resolved


def _load_model(path: Path):
    from cobra.io import load_json_model, read_sbml_model

    try:
        if path.suffix.lower() == ".json":
            return load_json_model(str(path))
        return read_sbml_model(str(path))
    except Exception as exc:
        raise ToolError("invalid_model", f"could not read {path.name}: {exc}") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_memote(path: Path, solver_timeout: int) -> tuple[dict, bool]:
    key = (_sha256(path), solver_timeout)
    if key in _memote_cache:
        return _memote_cache[key], True
    _load_model(path)  # fail fast with a clear message on invalid SBML
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        cmd = [sys.executable, "-m", "gem_qc_mcp.memote_worker", str(path), str(out), str(solver_timeout)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=MEMOTE_TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            raise ToolError("memote_timeout", f"MEMOTE took longer than {MEMOTE_TIMEOUT_S} s") from exc
        if not out.exists():
            tail = (proc.stderr or "").strip().splitlines()[-3:]
            raise ToolError("memote_failed", " | ".join(tail) or "MEMOTE produced no result")
        data = json.loads(out.read_text(encoding="utf-8"))
    _memote_cache[key] = data
    return data, False


def _first_sentence(text: str | None) -> str:
    return " ".join((text or "").split()).split(". ")[0].rstrip(".") + "."


@_guard
def memote_score(path: str, solver_timeout: int = 10) -> dict:
    """Overall MEMOTE score (0 to 1) and the score of each scored section."""
    data, cached = _run_memote(_input_path(path), solver_timeout)
    tests = data["tests"]
    return {
        "status": "ok",
        "model_id": data["model_id"],
        "total_score": round(data["total_score"], 4),
        "sections": [
            {"section": s["section"], "score": round(s["score"], 4)} for s in data["sections"]
        ],
        "tests_failed": sum(t["outcome"] == "failed" for t in tests),
        "tests_passed": sum(t["outcome"] == "passed" for t in tests),
        "cached": cached,
    }


@_guard
def memote_failing_tests(path: str, limit: int = 10, solver_timeout: int = 10) -> dict:
    """The failing MEMOTE tests that cost the most score, each with a plain reason."""
    if not 1 <= limit <= MAX_LISTED:
        raise ToolError("bad_argument", f"limit must be between 1 and {MAX_LISTED}")
    data, cached = _run_memote(_input_path(path), solver_timeout)
    failing = [t for t in data["tests"] if t["outcome"] == "failed"]
    failing.sort(key=lambda t: t["weight"] * (t["badness"] or 0), reverse=True)
    items = []
    for t in failing[:limit]:
        reason = f"{(t['badness'] or 0) * 100:.0f}% of the checked items fail. " + _first_sentence(
            t["summary"]
        )
        item = {
            "test": t["name"],
            "section": t["section"],
            "title": t["title"],
            "reason": reason,
            "cost": round(t["weight"] * (t["badness"] or 0), 3),
        }
        if t["failing_items"]:
            item["failing_items"] = t["failing_items"][:MAX_LISTED]
        items.append(item)
    return {
        "status": "ok",
        "model_id": data["model_id"],
        "failing_total": len(failing),
        "returned": len(items),
        "tests": items,
        "cached": cached,
    }


_MAINTENANCE = re.compile(r"(?<![A-Za-z])(atpm|ngam)(?![A-Za-z])|maintenance", re.IGNORECASE)


def _is_maintenance(reaction) -> bool:
    """ATPM or NGAM (non-growth-associated maintenance), matched by id or name."""
    return bool(_MAINTENANCE.search(f"{reaction.id} {reaction.name or ''}"))


def _refine_curate(path: str, output_path: str, action: str) -> dict:
    source = _input_path(path)
    target = _output_path(output_path, source)
    model = _load_model(source)
    from cobra.io import write_sbml_model

    reactions_before = {r.id: (r.lower_bound, r.upper_bound) for r in model.reactions}
    # refineGEMs is slow to import, so it is imported only when a tool needs it.
    from refinegems.curation import curate

    extra: dict[str, Any] = {}
    if action == "bounds":
        curate.fix_reac_bounds(model)
        changed = [
            {"reaction": r.id, "old": list(reactions_before[r.id]), "new": [r.lower_bound, r.upper_bound]}
            for r in model.reactions
            if reactions_before[r.id] != (r.lower_bound, r.upper_bound)
        ]
        key = "changed_bounds"
        extra["warnings"] = [
            f"{r.id} ({r.name}) looks like a maintenance reaction. Its lower bound went from "
            f"{reactions_before[r.id][0]:g} to {r.lower_bound:g}, so the model no longer has to "
            "spend energy on maintenance. Check this before keeping the file."
            for r in model.reactions
            if _is_maintenance(r) and reactions_before[r.id][0] != 0 and r.lower_bound == 0
        ]
    else:
        curate.prune_mass_unbalanced_reacs(model)
        changed = sorted(set(reactions_before) - {r.id for r in model.reactions})
        key = "removed_reactions"
    write_sbml_model(model, str(target))
    return {
        "status": "ok",
        "model_id": model.id,
        "output_path": str(target),
        key: changed[:MAX_LISTED],
        "count": len(changed),
        "truncated": len(changed) > MAX_LISTED,
        **extra,
    }


@_guard
def refinegems_fix_reaction_bounds(path: str, output_path: str) -> dict:
    """Run refineGEMs fix_reac_bounds; write the fixed model to a new file."""
    return _refine_curate(path, output_path, "bounds")


@_guard
def refinegems_prune_mass_unbalanced(path: str, output_path: str) -> dict:
    """Run refineGEMs prune_mass_unbalanced_reacs; write the pruned model to a new file."""
    return _refine_curate(path, output_path, "prune")


def _stoich(rxn) -> dict[str, float]:
    return {m.id: c for m, c in rxn.metabolites.items()}


@_guard
def model_diff(path_a: str, path_b: str) -> dict:
    """What changed between model A and model B (ids, bounds, stoichiometry, GPR, objective)."""
    model_a, model_b = (_load_model(_input_path(p)) for p in (path_a, path_b))
    out: dict[str, Any] = {"status": "ok", "model_a": model_a.id, "model_b": model_b.id}
    for kind in ("reactions", "metabolites", "genes"):
        ids_a, ids_b = ({x.id for x in getattr(m, kind)} for m in (model_a, model_b))
        out[kind] = {
            "added": sorted(ids_b - ids_a)[:MAX_LISTED],
            "removed": sorted(ids_a - ids_b)[:MAX_LISTED],
            "n_added": len(ids_b - ids_a),
            "n_removed": len(ids_a - ids_b),
        }
    changed = []
    for rxn_a in model_a.reactions:
        if rxn_a.id not in model_b.reactions:
            continue
        rxn_b = model_b.reactions.get_by_id(rxn_a.id)
        what = {}
        if (rxn_a.lower_bound, rxn_a.upper_bound) != (rxn_b.lower_bound, rxn_b.upper_bound):
            what["bounds"] = {"a": [rxn_a.lower_bound, rxn_a.upper_bound],
                              "b": [rxn_b.lower_bound, rxn_b.upper_bound]}
        if _stoich(rxn_a) != _stoich(rxn_b):
            what["stoichiometry"] = {"a": rxn_a.reaction, "b": rxn_b.reaction}
        if rxn_a.gene_reaction_rule != rxn_b.gene_reaction_rule:
            what["gpr"] = {"a": rxn_a.gene_reaction_rule, "b": rxn_b.gene_reaction_rule}
        if what:
            changed.append({"reaction": rxn_a.id, **what})
    out["changed_reactions"] = changed[:MAX_LISTED]
    out["n_changed_reactions"] = len(changed)
    objective = [str(m.objective.expression) for m in (model_a, model_b)]
    out["objective"] = {"a": objective[0], "b": objective[1], "changed": objective[0] != objective[1]}
    out["identical"] = (
        not changed
        and not out["objective"]["changed"]
        and all(out[k]["n_added"] == out[k]["n_removed"] == 0 for k in ("reactions", "metabolites", "genes"))
    )
    return out
