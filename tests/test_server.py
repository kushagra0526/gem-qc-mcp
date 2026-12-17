import asyncio
import json

from gem_qc_mcp.server import mcp

TOOLS = {
    "memote_score",
    "memote_failing_tests",
    "refinegems_fix_reaction_bounds",
    "refinegems_prune_mass_unbalanced",
    "model_diff",
}


def test_server_lists_all_tools():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == TOOLS


def test_server_calls_a_tool(models):
    args = {"path_a": str(models["textbook"]), "path_b": str(models["textbook"])}
    result = asyncio.run(mcp.call_tool("model_diff", args))
    payload = result.structured_content or json.loads(result.content[0].text)
    assert payload["status"] == "ok" and payload["identical"] is True


def test_server_works_over_stdio(models):
    """A real client over stdio: the JSON-RPC stream must stay clean."""
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "gem_qc_mcp.server"], cwd=str(models["folder"])
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                args = {"path_a": str(models["textbook"]), "path_b": str(models["textbook"])}
                return await session.call_tool("model_diff", args)

    result = asyncio.run(run())
    payload = result.structured_content or json.loads(result.content[0].text)
    assert payload["status"] == "ok" and payload["identical"] is True
