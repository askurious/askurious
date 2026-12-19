"""What the page "Ablauf" works out for its markup is plain Python (app/flow_view.py), tested without a page."""
from types import SimpleNamespace as N

from app import flow_view
from app.items import get


def test_moves_of_a_node():
    assert flow_view.moves(True, False, True, None) == {"up": False, "down": True, "out": False, "in": False}
    assert flow_view.moves(False, True, False, {"t": "rand"}) == {"up": True, "down": False, "out": True, "in": True}
    assert flow_view.moves(False, False, True, {"t": "block"})["in"] is False


def test_quotas_by_id_and_hosts_of_links():
    quotas = [N(id=1, name="a"), N(id=2, name="b"), N(id=3, name="c")]
    assert flow_view.quota_of(quotas, 2).name == "b" and flow_view.quota_of(quotas, 9) is None
    assert flow_view.quota_of(quotas, None) is None
    assert [q.name for q in flow_view.quotas_named(quotas, [3, 1])] == ["a", "c"]
    assert flow_view.quotas_named(quotas, None) == []
    cases = [{"link": "https://a.example/x"}, {"link": ""}, {"link": "https://b.example/y"}, {"link": "https://a.example/z"}]
    assert flow_view.link_hosts(cases, lambda url: url.split("/")[2]) == ["a.example", "b.example"]


def test_size_of_a_block_and_lines_of_a_condition():
    items = [N(type=t, kind=get(t)) for t in ("text_input", "page_break", "likert")]
    block = N(items=items, pages=lambda: [[1], [2]])
    assert flow_view.block_size(block) == (2, 2)
    assert flow_view.condition_lines(None) == [None]
