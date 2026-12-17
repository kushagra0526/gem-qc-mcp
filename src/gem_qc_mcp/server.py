"""MCP server: quality control of genome-scale metabolic models (MEMOTE, refineGEMs)."""

from mcp.server.mcpserver import MCPServer

from . import tools

mcp = MCPServer(
    "gem-qc-mcp",
    instructions=(
        "Quality control for genome-scale metabolic models stored as SBML or COBRA JSON files. "
        "Use memote_score first, then memote_failing_tests; refineGEMs tools write a NEW file and "
        "never change the input. Pair with a simulation server such as cobrapy-mcp."
    ),
)

for _tool in (
    tools.memote_score,
    tools.memote_failing_tests,
    tools.refinegems_fix_reaction_bounds,
    tools.refinegems_prune_mass_unbalanced,
    tools.model_diff,
):
    mcp.add_tool(_tool)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
