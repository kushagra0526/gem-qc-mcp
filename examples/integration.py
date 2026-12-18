"""Drive gem-qc-mcp and cobra-mcp (Alwinj03/cobrapy-mcp) from one client config.

Flow: MEMOTE score (gem-qc) -> prune a mass-unbalanced reaction (gem-qc) -> load the
fixed file and run FBA (cobra-mcp). Usage: python integration.py WORKDIR
`gem-qc-mcp` and `cobra-mcp` must be installed in the environment that runs this
(they may be separate venvs: put both on PATH and use the config's commands).
"""
import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from cobra import Metabolite, Reaction
from cobra.io import load_model, write_sbml_model
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CONFIG = Path(__file__).with_name("mcp-config.json")


def payload(result):
    return result.structured_content or json.loads(result.content[0].text)


def show(label, data, keys):
    print(f"\n> {label}")
    print(json.dumps({k: data.get(k) for k in keys if k in data}, indent=1)[:1500])


async def main(work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    model = load_model("textbook")
    bad = Reaction("UNBAL")
    bad.add_metabolites({model.metabolites.atp_c: -1, model.metabolites.nad_c: 1})
    model.add_reactions([bad])
    write_sbml_model(model, str(work / "draft.xml"))

    cfg = json.loads(CONFIG.read_text().replace("WORKDIR", str(work).replace("\\", "/")))["mcpServers"]
    async with AsyncExitStack() as stack:
        sessions = {}
        for name, s in cfg.items():
            params = StdioServerParameters(command=s["command"], args=s["args"], env=s.get("env"), cwd=str(work))
            read, write = await stack.enter_async_context(stdio_client(params))
            sessions[name] = await stack.enter_async_context(ClientSession(read, write))
            await sessions[name].initialize()
            print(f"connected: {name} ({len((await sessions[name].list_tools()).tools)} tools)")
        qc, cobra = sessions["gem-qc"], sessions["cobra"]

        score = payload(await qc.call_tool("memote_score", {"path": "draft.xml"}))
        show("gem-qc memote_score draft.xml", score, ["status", "total_score"])
        fix = payload(await qc.call_tool("refinegems_prune_mass_unbalanced", {"path": "draft.xml", "output_path": "fixed.xml"}))
        show("gem-qc refinegems_prune_mass_unbalanced", fix, ["status", "output_path", "count", "removed_reactions"])
        loaded = payload(await cobra.call_tool("load_model_from_file", {"path": str(work / "fixed.xml")}))
        show("cobra load_model_from_file fixed.xml", loaded, ["status", "ok", "revision_id", "error", "message"])
        rev = loaded.get("revision_id") or (loaded.get("data") or {}).get("revision_id")
        fba = payload(await cobra.call_tool("run_fba", {"revision_id": rev}))
        show("cobra run_fba", fba, ["status", "ok", "objective_value", "error", "message"])
        print("\nfull FBA payload keys:", list(fba)[:12])


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve()))
