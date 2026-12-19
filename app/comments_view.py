"""Where a comment from a test run belongs now (homes, place), and what the comments page shows (view;
templates/editor/comments.html): all comments of a survey, or only those on one element or one block, and the chips
that lead from a block to its elements. Below app/comments.py and without a request or a query: the page passes the
comments and what its address names."""
from app.lang import de_en

PAGE, GONE = "page", "gone"  # places in a block that are no element of it: a whole page, an element since deleted


def homes(survey):
    """{item id: id of the block it stands in now}."""
    return {i.id: b.id for b in survey.blocks for i in b.items}


def place(comment, home):
    """(block id, item id | PAGE | GONE) a comment belongs to now; home: homes(survey). One on an element goes with it
    into another block; once the element is deleted it stays with the block it was written in."""
    if comment.item_id in home:
        return home[comment.item_id], comment.item_id
    return comment.block_id, GONE if comment.item_id else PAGE


def view(survey, rows, show="open", item_id=None, block_id=None, part=None):
    """The rows and the filter of the page. rows: all comments of the survey (comments.all_for); item_id, block_id,
    part (PAGE or GONE, only with a block): what to narrow to. An element or block the survey no longer has narrows
    nothing, so that an old link still shows the comments. Returns a dict:

    rows (as `show` says), n_open and n_all (of what is narrowed to), keep (the filter for the address, {} without
    one), label (what it is narrowed to), code (that is an element's name), block (its id), chips (the block with its
    parts: label, code, n, keep, current)."""
    home = homes(survey)
    blocks = {b.id: b for b in survey.blocks}
    if item_id in home:
        block, spot = blocks[home[item_id]], item_id
    elif block_id in blocks:
        block, spot = blocks[block_id], part if part in (PAGE, GONE) else None
    else:
        return {**_counted(rows, show), "keep": {}, "label": "", "code": False, "block": None, "chips": []}
    placed = [(c, place(c, home)) for c in rows]
    in_block = [(c, at) for c, (where, at) in placed if where == block.id]
    here = [c for c, at in in_block if spot is None or at == spot]
    chips = _chips(block, in_block, spot, show)
    current = next(chip for chip in chips if chip["current"])
    return {**_counted(here, show), "keep": current["keep"], "code": current["code"], "block": block.id, "chips": chips,
            "label": " · ".join(_where(survey, block, current))}


def block_name(survey, block):
    """The name of a block as the editor shows it: its title, else "Block" with its number."""
    return block.title(survey.default_language) or f"Block {survey.blocks.index(block) + survey.block_start}"


def _where(survey, block, chip):
    """What the list is narrowed to, in words: an element by its name, all else with the block."""
    if chip["code"]:
        return [chip["label"]]
    return [block_name(survey, block)] + ([chip["label"]] if "part" in chip["keep"] else [])


def _wanted(comment, show):
    return show == "all" or comment.status == comment.OPEN


def _counted(rows, show):
    return {"rows": [c for c in rows if _wanted(c, show)], "n_open": sum(1 for c in rows if c.status == c.OPEN),
            "n_all": len(rows)}


def _chips(block, in_block, spot, show):
    """The whole block, then each of its elements in their order, its pages and what was deleted: those with comments
    in this list, and always the current one. Their numbers add up to the block's."""
    counts = {}
    for c, at in in_block:
        if _wanted(c, show):
            counts[at] = counts.get(at, 0) + 1
    spots = [(i.id, i.code, True, {"item": i.id}) for i in block.items]
    spots += [(PAGE, de_en("ganze Seite", "whole page"), False, {"block": block.id, "part": PAGE}),
              (GONE, de_en("gelöschte Elemente", "deleted elements"), False,
               {"block": block.id, "part": GONE})]
    chips = [{"label": de_en("ganzer Block", "whole block"), "code": False, "n": sum(counts.values()),
              "keep": {"block": block.id}, "current": spot is None}]
    return chips + [{"label": label, "code": code, "n": counts.get(at, 0), "keep": keep, "current": at == spot}
                    for at, label, code, keep in spots if counts.get(at) or at == spot]
