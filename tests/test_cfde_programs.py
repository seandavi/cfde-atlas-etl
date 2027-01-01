"""CFDE program registry (#130): the YAML loads and the cfde.cloud drift check parses links."""

from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.flows.cfde_programs import drift, page_links


def test_registry() -> None:
    reg = load_registry()
    assert len(reg.programs) == 19 and len(reg.centers) == 5
    ids = reg.resource_ids()
    # resource:<id> nodes already in the graph keep their ids
    assert {"komp2", "kidsfirst", "cm4ai", "b2ai_voice", "a2cps", "nph", "smaht"} <= ids
    reuse = reg.reuse_programs()
    assert reuse["Bridge2AI-CM4AI"][0] == "cm4ai" and reuse["KOMP2"][0] is None
    assert "Bridge2AI" not in reuse
    last_fy = {p.id: p.last_cf_support_fy for p in reg.programs}
    assert last_fy["gtex"] == 2017 and last_fy["smaht"] is None
    # an archived program's support has ended
    assert all(p.last_cf_support_fy for p in reg.programs if p.archived)


def test_page_links_and_drift() -> None:
    html = (
        '<a href="/info/dcc/Kids%20First">x</a><a href="/info/dcc/Kids First#C2M2">'
        '<a href="https://cfde.cloud/info/dcc/UDN"><a href="/info/dcc_other/X">'
    )
    links = page_links(html, "info/dcc")
    assert links == {"Kids First", "UDN"}
    assert drift(links, {"Kids First", "GTEx"}) == {
        "not_in_registry": ["UDN"],
        "not_listed": ["GTEx"],
    }
