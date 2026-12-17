"""Drive the real server over stdio the way an MCP client does, and print the transcript.

Usage: python examples/demo.py WORKDIR
"""

import asyncio
import json
import sys
from pathlib import Path

from cobra import Reaction
from cobra.io import load_model, write_sbml_model
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(session, name, **args):
    print(f"\n>>> {name}({json.dumps(args)})")
    result = await session.call_tool(name, args)
    payload = result.structured_content or json.loads(result.content[0].text)
    print(json.dumps(payload, indent=1)[:2200])
    return payload


async def main(work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    model = load_model("textbook")
    bad = Reaction("UNBAL")  # ATP -> NAD: atoms do not balance
    bad.add_metabolites({model.metabolites.atp_c: -1, model.metabolites.nad_c: 1})
    model.add_reactions([bad])
    draft = work / "draft.xml"
    write_sbml_model(model, str(draft))

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "gem_qc_mcp.server"], env={"GEM_QC_WORKSPACE": str(work)}
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            await call(session, "memote_score", path=str(draft))
            await call(session, "memote_failing_tests", path=str(draft), limit=3)
            fixed = work / "draft_pruned.xml"
            await call(session, "refinegems_prune_mass_unbalanced", path=str(draft), output_path=str(fixed))
            await call(session, "model_diff", path_a=str(draft), path_b=str(fixed))
            await call(session, "memote_score", path=str(fixed))


asyncio.run(main(Path(sys.argv[1])))
