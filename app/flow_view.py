"""What the page "Ablauf" (flow/index.html) works out for its markup: sizes, choices and lists. Plain functions on
what the page shows, without the request or the database; the template writes the results into the markup."""
from app import flow


def _of(thing, key):
    """thing.key as a template reads it: an attribute, else an entry."""
    if isinstance(thing, dict):
        return thing.get(key)
    return getattr(thing, key, None)


def block_size(block):
    """(pages, elements) of a block; a page break is no element."""
    return len(block.pages()), len([i for i in block.items if i.type != "page_break"])


def quota_of(quotas, quota_id):
    """The quota with this id, or None."""
    return next((q for q in quotas if _of(q, "id") == quota_id), None) if quota_id else None


def quotas_named(quotas, ids):
    """The quotas with these ids, in the order of the page."""
    return [q for q in quotas if _of(q, "id") in (ids or [])]


def condition_lines(cond):
    """The single conditions of an element "Bedingung" as the lines of its form: one empty line without any."""
    parts = flow.parts(cond)
    return parts if parts and _of(parts[0], "item") is not None else [None]


def moves(first, last, at_root, previous):
    """Where a node of the flow can go from its place: up, down, out of its group, into the group before it."""
    return {"up": not first, "down": not last, "out": not at_root,
            "in": (not first) and _of(previous, "t") in ("rand", "loop", "branch")}


def link_hosts(cases, host_of):
    """The hosts of the completion links of these ends, each once, in their order."""
    hosts = []
    for case in cases:
        link = _of(case, "link")
        if link and host_of(link) not in hosts:
            hosts.append(host_of(link))
    return hosts
