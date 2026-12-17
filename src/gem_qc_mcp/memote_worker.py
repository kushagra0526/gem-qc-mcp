"""Run MEMOTE in its own process and write the result as JSON.

MEMOTE runs pytest, which prints to stdout. An MCP server that talks over stdio
must keep stdout clean, so the server starts this module as a subprocess
instead of calling MEMOTE in-process.

Usage: python -m gem_qc_mcp.memote_worker MODEL OUT_JSON SOLVER_TIMEOUT
Only the 27 tests that make up the memote score are run.
"""

import contextlib
import json
import sys
import warnings


def run(model_path: str, solver_timeout: int) -> dict:
    warnings.simplefilter("ignore")
    from cobra.io import load_json_model, read_sbml_model
    from memote.suite import api
    from memote.suite.reporting import ReportConfiguration, SnapshotReport

    if model_path.endswith(".json"):
        model = load_json_model(model_path)
    else:
        model = read_sbml_model(model_path)
    config = ReportConfiguration.load()
    sections = config["cards"]["scored"]["sections"]
    scored_cases = [case for card in sections.values() for case in card.get("cases", [])]

    _, result = api.test_model(
        model,
        results=True,
        pytest_args=["-q", "-p", "no:cacheprovider"],
        exclusive=scored_cases,
        solver_timeout=solver_timeout,
    )
    report = SnapshotReport(result=result, configuration=config)
    score = report.result["score"]
    case_to_section = {c: s for s, card in sections.items() for c in card.get("cases", [])}
    weights = config.get("weights", {})
    tests = []
    for name, case in result.cases.items():
        section = case_to_section.get(name)
        if section is None:  # only the scored tests are reported
            continue
        # Parametrized tests report one outcome and one metric per item.
        outcome, metric = case.get("result"), case.get("metric")
        failing_items = []
        if isinstance(outcome, dict):
            failing_items = sorted(k for k, v in outcome.items() if v == "failed")
            outcome = "failed" if failing_items else "passed"
        if isinstance(metric, dict):
            metric = sum(metric.values()) / len(metric) if metric else 0.0
        tests.append(
            {
                "name": name,
                "section": section,
                "outcome": outcome,
                "title": case.get("title"),
                "summary": case.get("summary"),
                "badness": metric,  # 0 = fully passed, 1 = fully failed
                "weight": weights.get(name, 1.0) * sections[section].get("weight", 1.0),
                "failing_items": failing_items,
            }
        )
    return {
        "model_id": model.id,
        "total_score": score["total_score"],
        "sections": score["sections"],
        "tests": tests,
    }


def main() -> None:
    model_path, out_json, solver_timeout = sys.argv[1:4]
    # pytest and memote print to stdout; send that to stderr.
    with contextlib.redirect_stdout(sys.stderr):
        data = run(model_path, int(solver_timeout))
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


if __name__ == "__main__":
    main()
