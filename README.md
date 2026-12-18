# gem-qc-mcp

[![CI](https://github.com/kushagra0526/gem-qc-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/kushagra0526/gem-qc-mcp/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server that lets an AI agent check the **quality** of a genome-scale metabolic model with [MEMOTE](https://github.com/opencobra/memote) and [refineGEMs](https://github.com/draeger-lab/refinegems). It is a prototype for the NRNB Google Summer of Code idea [nrnb/GoogleSummerOfCode#280](https://github.com/nrnb/GoogleSummerOfCode/issues/280) (MCP tools for systems-biology software).

It does not simulate. Simulation (FBA, knockouts, FVA) is the job of [cobrapy-mcp](https://github.com/Alwinj03/cobrapy-mcp) (PyPI: `cobra-mcp`), a separate server. This one works on files, so both can point at the same models.

## Tools

Each tool returns JSON with `"status"`: `"ok"` or `"error"` (errors add `"error"` and `"message"`).

| tool | what it does |
|---|---|
| `memote_score(path)` | MEMOTE score (0 to 1), the five section scores, passed/failed counts |
| `memote_failing_tests(path, limit=10)` | failing MEMOTE tests, ordered by how much score they cost, with a plain reason |
| `refinegems_fix_reaction_bounds(path, output_path)` | refineGEMs `fix_reac_bounds`; returns the changed reactions; writes a new file |
| `refinegems_prune_mass_unbalanced(path, output_path)` | refineGEMs `prune_mass_unbalanced_reacs`; returns the removed reactions; writes a new file |
| `model_diff(path_a, path_b)` | what changed between two model files |

Nothing is changed in place: the two refineGEMs tools refuse to overwrite a file. `refinegems_fix_reaction_bounds` returns `changed_bounds` (reaction, old and new bounds) and `warnings`, for example when a maintenance reaction (ATPM or NGAM) loses its non-zero lower bound. `EXPLAIN.md` explains every tool and why it is built the way it is; `SKILLS.md` has the agent workflows.

## Install

Python 3.10 to 3.12 (refineGEMs does not support 3.13 or newer; installing it on 3.14 failed while building a dependency).

```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -e ".[test]"
```

Importing refineGEMs takes several seconds.

## Connect from an MCP client

The server speaks MCP over stdio. For Claude Desktop (`claude_desktop_config.json`) or any client with the same format:

```json
{
  "mcpServers": {
    "gem-qc": {
      "command": "/path/to/venv/bin/python",
      "args": ["-m", "gem_qc_mcp.server"],
      "env": { "GEM_QC_WORKSPACE": "/path/to/your/models" }
    }
  }
}
```

`GEM_QC_WORKSPACE` is optional. Every input and output path must be inside the workspace: that folder if the variable is set, otherwise the server's working directory. Other paths (absolute, `..`, or through symlinks) are refused with `"error": "forbidden_path"`. Set the variable in your client config so the workspace does not depend on where the client starts the server.

## Use it next to cobrapy-mcp

Run both servers with the same models folder, for example `uvx cobra-mcp --workspace-root /path/to/your/models` for cobrapy-mcp (see its README). An agent then uses this server to score and repair a model file and cobrapy-mcp to simulate the original and the repaired file. The hand-over is only a file path. [`examples/integration.py`](examples/integration.py) starts both servers from one client config ([`examples/mcp-config.json`](examples/mcp-config.json)) and runs MEMOTE score, prune a mass-unbalanced reaction, then load the fixed file and run FBA in cobra-mcp 0.1.1 (objective 0.8739 on the textbook model). The transcript is in [`examples/integration_transcript.txt`](examples/integration_transcript.txt). cobra-mcp has its own `run_model_qc` for mass/charge balance and blocked reactions; it does not run MEMOTE or refineGEMs.

## Run with Docker

**Built in CI, never run.** The `docker-build` CI job builds both images, but I have not started a container or connected a client to one (the Docker daemon was not running on my machine). Treat the run steps below as untested; if something fails, open an issue.

`Dockerfile` has two targets: `gem-qc` (this server, MEMOTE 0.17.0, refineGEMs 2.0.0, cobra 0.32.1, mcp 2.3.0 on Python 3.12) and `cobra` (cobra-mcp 0.1.1). `docker-compose.yml` defines one service for each and mounts `./workspace` into both at `/workspace` (`GEM_QC_WORKSPACE` and `COBRA_MCP_WORKSPACE_ROOT` point there).

```bash
docker compose build
cp my_model.xml workspace/
```

Both servers use stdio, so a client starts them with `docker compose run --rm -i -T <service>`; `docker compose up` would exit at once. Client config: [`examples/mcp-config-docker.json`](examples/mcp-config-docker.json). Start the client from the repository folder, and give it model paths inside `/workspace` (for example `/workspace/my_model.xml` for cobra-mcp; this server also takes relative paths).

## Demo

`examples/demo.py` starts the real server over stdio, builds a copy of cobra's `textbook` model (E. coli core) with one extra reaction that does not balance (`UNBAL`: ATP to NAD), and runs: score, failing tests, prune, diff, rescore. Output, shortened (the full run is in `examples/demo_transcript.txt`):

```
>>> memote_score(draft.xml)
 total_score 0.5766; consistency 0.9933, annotation_met 0.7936, annotation_rxn 0.5527,
 annotation_gene 0.1511, annotation_sbo 0.2017; tests_failed 12, tests_passed 13
>>> memote_failing_tests(draft.xml, limit=3)
 1. test_reaction_sbo_presence (annotation_sbo): 78% of the checked items fail
 2. test_gene_product_annotation_overview (annotation_gene): 97% fail; failing_items: asap, ccds, ecogene, ...
 3. test_gene_product_annotation_wrong_ids (annotation_gene): 90% fail
>>> refinegems_prune_mass_unbalanced(draft.xml, draft_pruned.xml)
 removed_reactions ["UNBAL"]
>>> model_diff(draft.xml, draft_pruned.xml)
 reactions removed ["UNBAL"]; objective unchanged; identical false
>>> memote_score(draft_pruned.xml)
 total_score 0.5783; consistency 0.9971
```

The repair raises the consistency section from 0.9933 to 0.9971 and the total from 0.5766 to 0.5783. Almost all of the remaining score loss is missing annotation, which none of these tools adds.

## Limits

- A MEMOTE run (the 27 scored tests) takes about a minute on the textbook model (95 reactions) and 74 s on iML1515 (below). Results are cached in memory by file hash and solver time limit.
- Only two refineGEMs functions are exposed. refineGEMs' MIRIAM annotation polishing (`polish_annotations`) crashes with a `TypeError` on identifiers.org URIs of the form `https://identifiers.org/chebi/CHEBI:10270`, which COBRApy writes (reproduced with bioregistry 0.13.67, inside refineGEMs' pin), so it is not included.
- `refinegems_fix_reaction_bounds` is a heuristic, and refineGEMs documents it that way: a lower bound above zero is set to zero. On the textbook model that changes the lower bound of the maintenance reaction ATPM from 8.39 to 0; the tool adds a warning for that. Always read the returned list.
- Tested on cobra 0.32.1, memote 0.17.0, refineGEMs 2.0.0, mcp 2.3.0, Windows, Python 3.12.

## Large model: iML1515

Model from BiGG (`iML1515.xml`, 2,712 reactions, 1,877 metabolites, 1,516 genes), Windows 11, Python 3.12, one run each, MEMOTE solver time limit 30 s. Every tool returned `"status": "ok"`.

| tool | seconds |
|---|---|
| `model_diff` (same file twice) | 17.3 |
| `refinegems_fix_reaction_bounds` | 18.0 (1 reaction changed: ATPM, with warning) |
| `refinegems_prune_mass_unbalanced` | 23.8 (1 reaction removed) |
| `memote_score` (total 0.907) | 74.4 |
| `memote_failing_tests` | 0.0 after `memote_score` (cached); a cold call costs the same as `memote_score` |

`model_diff` loads the file twice, so a load is about 8 s; the refineGEMs tools also pay for importing refineGEMs (about 9 s).

## Tests

```bash
pytest
```

16 tests, about one minute (one MEMOTE run, cached). Every tool has a test on the `textbook` model and one or more bad-path tests (missing file, invalid SBML, refusing to overwrite).

## AI assistance

This repository was written with the help of an AI assistant (Claude, through Claude Code). The code, tests and docs were drafted with it. `EXPLAIN.md` describes each tool in plain words so the author can explain all of it.

## License

MIT, see `LICENSE`.
