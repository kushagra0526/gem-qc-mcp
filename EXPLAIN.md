# How each tool works and why it is built this way

This file is written so the author can explain every line of the code. Each tool is a plain Python function in `src/gem_qc_mcp/tools.py`; `server.py` registers them with the MCP SDK and does nothing else.

## Common rules (all tools)

Every tool returns a dictionary that becomes JSON. It always has `"status"`: `"ok"` or `"error"`. On error it also has `"error"` (a short code such as `file_not_found`) and `"message"`. A decorator called `_guard` catches every exception and turns it into that error shape, so a bad file can never crash the server or leave an agent with a stack trace. Models are read from files, never passed inline, so this server can sit next to a simulation server such as cobrapy-mcp and both can point at the same file. Every input and output path must be inside the workspace: the folder in `GEM_QC_WORKSPACE` if it is set, otherwise the directory the server was started in. The check resolves the path first (so `..` and symlinks cannot escape) and returns the error code `forbidden_path` before anything is read or written. This default exists because the tools take file paths from an AI agent; without it an agent could read any file and create files anywhere the user account can.

## memote_score

MEMOTE is the community test suite for metabolic models, and its score is a weighted average over 27 tests in five sections (consistency, and annotation of metabolites, reactions, genes and SBO terms). The tool returns the overall score and the five section scores, plus how many tests passed and failed. It runs MEMOTE in a separate Python process (`memote_worker.py`) for two reasons: MEMOTE runs pytest, which prints to standard output, and an MCP server that talks over standard input and output must keep that stream clean; and a subprocess can be stopped after 15 minutes if it hangs. Only the 27 scored tests run (about one minute on the textbook model); the rest of MEMOTE's suite does not affect the score. The result is cached in memory by the SHA-256 of the file and the solver time limit, so asking again, or calling `memote_failing_tests` next, costs nothing. The solver time limit (`solver_timeout`, 10 s) is passed to MEMOTE for its optimisation-based tests.

## memote_failing_tests

After a low score the next question is "what do I fix first?". This tool takes the same cached MEMOTE result and lists the failing tests ordered by cost: the test's weight (its own weight times its section's weight in the MEMOTE config) times how badly it failed (0 means it passed, 1 means every item failed). The `reason` is the percentage of failing items plus the first sentence of MEMOTE's own description of the test. For tests that check one item per database (for example, whether metabolites are annotated with ChEBI), `failing_items` names the databases that failed. `limit` is capped at 50 so a response stays small.

## refinegems_fix_reaction_bounds

refineGEMs is a toolkit for curating models. Its `fix_reac_bounds` repairs reaction bounds that usually come from a mistake: a lower bound above zero, an upper bound below zero, or both wrong at once (swapped). The tool loads the model, records every reaction's bounds, runs the function, and returns `changed_bounds`: every reaction that changed, with its old and new bounds. It writes the result to a NEW file you name and refuses to overwrite anything, including the input. That design matters because the fix is a heuristic: on the textbook model it changes the lower bound of the maintenance reaction ATPM from 8.39 to 0, which is deliberate in that model. So the tool also returns `warnings`: one for each reaction that looks like maintenance (the id is ATPM or NGAM as a whole word, or the name contains "maintenance") whose non-zero lower bound became 0. The warning text names the old and new bound. The agent has to see the list and decide, which is why the output is a diff and not a silent edit.

## refinegems_prune_mass_unbalanced

refineGEMs' `prune_mass_unbalanced_reacs` removes reactions whose atoms do not balance, judged from the metabolite formulas. The tool has the same safe shape as the bounds tool: new output file, no overwrite, and a list of the removed reaction ids. Removing reactions can break growth, so the agent should run `model_diff` and an optimisation (for example with cobrapy-mcp) afterwards.

## model_diff

Compares two model files and says what changed: reactions, metabolites and genes added or removed, reactions whose bounds, stoichiometry or gene rule differ, and whether the objective changed. It uses COBRApy only. It exists so the "apply a fix, then check what the fix did" step is a tool call instead of a guess. Lists are capped at 50 entries, with counts (`n_added`, `n_removed`, `n_changed_reactions`) so nothing is hidden. `identical` is true only if nothing at all differs.

## What is deliberately not here

No tool changes a file in place, downloads anything, or runs refineGEMs functions that need its local database or network (for example the MIRIAM annotation polisher, which failed on the textbook model with the installed bioregistry version). Simulation (FBA, knockouts) belongs to cobrapy-mcp.
