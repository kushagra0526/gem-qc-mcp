import pytest
from cobra import Reaction
from cobra.io import load_model, write_sbml_model


@pytest.fixture(autouse=True)
def workspace(tmp_path_factory, monkeypatch):
    """Allow the whole pytest temp folder; individual tests change this."""
    monkeypatch.setenv("GEM_QC_WORKSPACE", str(tmp_path_factory.getbasetemp()))


@pytest.fixture(scope="session")
def models(tmp_path_factory):
    """SBML files made from cobra's "textbook" model (E. coli core)."""
    folder = tmp_path_factory.mktemp("models")
    paths = {"folder": folder}

    model = load_model("textbook")
    paths["textbook"] = folder / "textbook.xml"
    write_sbml_model(model, str(paths["textbook"]))

    # A reaction that turns ATP into NAD: its atoms do not balance.
    unbalanced = load_model("textbook")
    bad = Reaction("UNBAL")
    bad.add_metabolites({unbalanced.metabolites.atp_c: -1, unbalanced.metabolites.nad_c: 1})
    unbalanced.add_reactions([bad])
    paths["unbalanced"] = folder / "unbalanced.xml"
    write_sbml_model(unbalanced, str(paths["unbalanced"]))

    paths["not_sbml"] = folder / "broken.xml"
    paths["not_sbml"].write_text("this is not SBML", encoding="utf-8")
    return paths
