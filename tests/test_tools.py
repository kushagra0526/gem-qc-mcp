import hashlib

import pytest

from gem_qc_mcp import tools

SECTIONS = {"consistency", "annotation_met", "annotation_rxn", "annotation_gene", "annotation_sbo"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_error(result, code):
    assert result["status"] == "error"
    assert result["error"] == code
    assert result["message"]


def test_memote_score(models):
    result = tools.memote_score(str(models["textbook"]))
    assert result["status"] == "ok"
    assert result["model_id"] == "e_coli_core"
    assert 0 < result["total_score"] < 1
    assert {s["section"] for s in result["sections"]} == SECTIONS
    assert result["tests_failed"] > 0 and result["tests_passed"] > 0
    assert tools.memote_score(str(models["textbook"]))["cached"] is True


def test_memote_score_bad_paths(models, tmp_path):
    assert_error(tools.memote_score(str(tmp_path / "missing.xml")), "file_not_found")
    assert_error(tools.memote_score(str(models["not_sbml"])), "invalid_model")


def test_memote_failing_tests(models):
    result = tools.memote_failing_tests(str(models["textbook"]), limit=3)
    assert result["status"] == "ok"
    assert result["returned"] == 3 <= result["failing_total"]
    costs = [t["cost"] for t in result["tests"]]
    assert costs == sorted(costs, reverse=True)
    assert all(t["reason"] and t["section"] in SECTIONS for t in result["tests"])


def test_memote_failing_tests_bad_paths(models, tmp_path):
    assert_error(tools.memote_failing_tests(str(tmp_path / "missing.xml")), "file_not_found")
    assert_error(tools.memote_failing_tests(str(models["not_sbml"])), "invalid_model")
    assert_error(tools.memote_failing_tests(str(models["textbook"]), limit=0), "bad_argument")


def test_fix_reaction_bounds(models, tmp_path):
    before = sha(models["textbook"])
    out = tmp_path / "fixed.xml"
    result = tools.refinegems_fix_reaction_bounds(str(models["textbook"]), str(out))
    assert result["status"] == "ok" and out.is_file()
    assert result["changed_bounds"] == [
        {"reaction": "ATPM", "old": [8.39, 1000.0], "new": [0.0, 1000.0]}
    ]
    # refineGEMs resets the ATPM lower bound of 8.39 to 0, which a modeller may not want.
    assert len(result["warnings"]) == 1 and "ATPM" in result["warnings"][0]
    assert sha(models["textbook"]) == before


def test_fix_reaction_bounds_bad_paths(models, tmp_path):
    out = tmp_path / "fixed.xml"
    assert_error(tools.refinegems_fix_reaction_bounds(str(tmp_path / "missing.xml"), str(out)), "file_not_found")
    assert_error(tools.refinegems_fix_reaction_bounds(str(models["not_sbml"]), str(out)), "invalid_model")
    assert_error(
        tools.refinegems_fix_reaction_bounds(str(models["textbook"]), str(models["textbook"])), "output_exists"
    )
    assert_error(
        tools.refinegems_fix_reaction_bounds(str(models["textbook"]), str(tmp_path / "nodir" / "x.xml")),
        "bad_output_path",
    )


def test_prune_mass_unbalanced(models, tmp_path):
    out = tmp_path / "pruned.xml"
    result = tools.refinegems_prune_mass_unbalanced(str(models["unbalanced"]), str(out))
    assert result["status"] == "ok"
    assert result["removed_reactions"] == ["UNBAL"]
    clean = tools.refinegems_prune_mass_unbalanced(str(models["textbook"]), str(tmp_path / "clean.xml"))
    assert clean["removed_reactions"] == [] and clean["count"] == 0


def test_prune_mass_unbalanced_bad_paths(models, tmp_path):
    out = tmp_path / "pruned.xml"
    assert_error(tools.refinegems_prune_mass_unbalanced(str(tmp_path / "missing.xml"), str(out)), "file_not_found")
    assert_error(tools.refinegems_prune_mass_unbalanced(str(models["not_sbml"]), str(out)), "invalid_model")


def test_model_diff(models):
    same = tools.model_diff(str(models["textbook"]), str(models["textbook"]))
    assert same["status"] == "ok" and same["identical"] is True
    diff = tools.model_diff(str(models["textbook"]), str(models["unbalanced"]))
    assert diff["identical"] is False
    assert diff["reactions"]["added"] == ["UNBAL"] and diff["reactions"]["n_removed"] == 0


def test_model_diff_bounds(models, tmp_path):
    out = tmp_path / "fixed.xml"
    tools.refinegems_fix_reaction_bounds(str(models["textbook"]), str(out))
    diff = tools.model_diff(str(models["textbook"]), str(out))
    assert [c["reaction"] for c in diff["changed_reactions"]] == ["ATPM"]
    assert diff["changed_reactions"][0]["bounds"] == {"a": [8.39, 1000.0], "b": [0.0, 1000.0]}


def test_model_diff_bad_paths(models, tmp_path):
    assert_error(tools.model_diff(str(tmp_path / "missing.xml"), str(models["textbook"])), "file_not_found")
    assert_error(tools.model_diff(str(models["textbook"]), str(models["not_sbml"])), "invalid_model")


def test_workspace_env_limits_paths(models, tmp_path, monkeypatch):
    monkeypatch.setenv("GEM_QC_WORKSPACE", str(tmp_path / "elsewhere"))
    assert_error(tools.model_diff(str(models["textbook"]), str(models["textbook"])), "forbidden_path")


def test_default_workspace_is_the_working_directory(models, tmp_path, monkeypatch):
    monkeypatch.delenv("GEM_QC_WORKSPACE")
    inside = tmp_path / "inside"
    inside.mkdir()
    (inside / "m.xml").write_bytes(models["textbook"].read_bytes())
    monkeypatch.chdir(inside)
    assert tools.model_diff("m.xml", "m.xml")["status"] == "ok"
    # Absolute paths and ".." both leave the working directory.
    assert_error(tools.model_diff(str(models["textbook"]), "m.xml"), "forbidden_path")
    assert_error(tools.model_diff("../inside/../../" + models["textbook"].name, "m.xml"), "forbidden_path")
    # Writes are limited too.
    assert_error(
        tools.refinegems_fix_reaction_bounds("m.xml", str(tmp_path / "outside.xml")), "forbidden_path"
    )
    assert not (tmp_path / "outside.xml").exists()
