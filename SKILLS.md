# Skills for agents using gem-qc-mcp

Use these as short recipes. All tools read files; give absolute paths. Pair with a simulation server (cobrapy-mcp) when a step says "simulate".

## Skill 1: quality-check a reconstruction

1. `memote_score(path)`: note `total_score` and the section scores. Below about 0.5 the model is poorly annotated; consistency under 0.9 means a modelling problem, not just annotation.
2. `memote_failing_tests(path, limit=10)`: read `reason` and `failing_items`. Fix the highest `cost` first. Annotation gaps (ChEBI, KEGG, SBO terms) are cheap to fix and move the score; consistency failures (mass or charge imbalance, stoichiometric inconsistency) change the model.
3. If bounds look wrong or reactions are unbalanced, call `refinegems_fix_reaction_bounds` or `refinegems_prune_mass_unbalanced` with a NEW `output_path`.
4. `model_diff(original, fixed)`: show the user every change. Ask before keeping a change to a bound that looks intentional (a maintenance reaction such as ATPM has a positive lower bound on purpose).
5. Simulate both files with cobrapy-mcp (growth rate). If growth dropped, the fix removed something needed.
6. `memote_score(fixed)`: report the score before and after.

## Skill 2: where CarveMe would plug in

CarveMe builds a draft model from a genome. Its output is an SBML file, so it needs no special wiring: a future `carveme_build` tool would write `draft.xml`, and Skill 1 starts at step 1 with that path. Expect a CarveMe draft to score low on annotation (its ids are BiGG ids with few cross-references) and to need gap-filling before it grows; consistency and bounds checks (steps 2 to 4) are the useful part. CarveMe is not implemented in this repository.

## Skill 3: compare two versions of a model

1. `model_diff(old, new)`: if `identical` is true, stop.
2. `memote_score` on both; compare `total_score` and the five sections to see whether the edit helped annotation or consistency.
3. Report added and removed reactions and bound changes in plain words, and flag any change to the objective.
