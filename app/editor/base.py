"""Shared parts of the questionnaire editor: the blueprint, template helpers, lookups and the palette."""
from flask import Blueprint, abort, flash, jsonify, redirect, request, url_for
from flask_login import current_user

from app import access, autosave, experimental, items
from app.digits import is_whole
from app.extensions import db
from app.items.base import FormRefused
from app.lang import de_en
from app.models import Block, Item

# the names its templates use live in app/page_helpers.py since E8; these stay reachable here
from app.page_helpers import column_head, new_id, preview_answer, soft_hyphens  # noqa: F401

bp = Blueprint("editor", __name__, url_prefix="/surveys/<sid:survey_id>/editor")


def _malformed(e):
    """A form field that should hold a number and does not ("²", "inf", far too many digits) where a form did not
    check it itself (base.whole): a message instead of a server error, and nothing of the request is kept."""
    db.session.rollback()
    if isinstance(e, FormRefused):  # an element's form said why (items.base.FormRefused)
        message = de_en("Nicht gespeichert: {why}", "Not saved: {why}", why=str(e))
    else:
        message = de_en("Nicht gespeichert: Eine Zahl im Formular ist ungültig.", "Not saved: a number in the form is invalid.")
    if autosave.wanted():
        return jsonify(status="invalid", message=message)
    from app.links_web import same_site_path

    if request.method == "POST" and same_site_path(request.referrer):
        flash(message, "error")
        return redirect(same_site_path(request.referrer))
    return message, 400


bp.register_error_handler(ValueError, _malformed)
bp.register_error_handler(OverflowError, _malformed)  # int(float("inf"))




def _lang(survey):
    lang = request.values.get("lang", survey.default_language)
    return lang if lang in survey.languages else survey.default_language


def _is_consent_block(block):
    """The block that holds the survey's consent and nothing else."""
    consent = block.survey.consent_item
    return consent is not None and len(block.items) == 1 and block.items[0] is consent


def _consent_to_flow_start(survey):
    """A consent block that was just created (new or from the trash) goes to the start of the flow."""
    import copy

    from app import flow

    db.session.flush()
    root = copy.deepcopy(flow.tree(survey))
    root.setdefault("children", []).insert(0, {"t": "block", "block": survey.consent_item.block_id})
    survey.flow = root
    flow.normalize(survey)


def _refuse_consent(survey):
    flash(de_en("Die Einwilligung steht allein in ihrem Block: Der Block kann verschoben werden, nimmt aber keine "
                "weiteren Elemente auf. Entfernen lässt sie sich über den Papierkorb am Einwilligungsblock.",
                "The consent is alone in its block: the block can be moved but takes no further elements. It can "
                "be removed with the bin icon on the consent block."), "error")
    return False


def _consent_admin(survey):
    """Removing, adding and restoring the consent sets its key facts (minimum age, open data, licence, contact,
    researchers), which only admins choose: they need the role "Admin" (security audit 2026-10-06, S10)."""
    if survey.can(current_user, "admin"):
        return True
    flash(de_en("Dafür fehlen die Rechte: Die Einwilligung entfernen, neu anlegen oder wiederherstellen kann nur die Rolle "
                "„Admin“, weil das ihre Eckdaten setzt.",
                "You lack the rights for this: only the role “Admin” can remove, add or restore the consent, because "
                "that sets its key facts."), "error")
    return False


def _admin_step(step):
    """A step only admins may take back or redo (undo.need)."""
    if step is not None:
        step.need = "admin"


def not_draft_message():
    """Why a change of the structure is refused outside a draft (_require_draft; the agent tools, app/agent_tools.py)."""
    return de_en("Die Befragung läuft oder ist geschlossen: Nur Textkorrekturen sind möglich.",
                 "The survey is running or closed: only text corrections are possible.")


def _require_draft(survey):
    if not survey.is_editable:
        flash(not_draft_message(), "error")
        return False
    return True


def _CANNOT_PLACE():
    """The refusal of a drop the flow does not allow (place_block, flow_node)."""
    return de_en("Diese Verschiebung ist nicht möglich: Die Einwilligung bleibt außerhalb von Randomisierung, Bedingung "
                 "und Schleife, und ein Block kann nicht in sich selbst stehen. Die Einwilligung lässt sich nur davor oder "
                 "dahinter setzen.",
                 "This move is not possible: the consent stays outside randomisation, condition and loop, and a block "
                 "cannot be inside itself. The consent can only be put before or after.")


def _CONSENT_BLOCK_ONLY():
    return de_en("Der Einwilligungsblock enthält nur die Einwilligung. Bitte einen anderen Block wählen.",
                 "The consent block holds only the consent. Please choose another block.")


def _get_block(survey, block_id):
    block = db.session.get(Block, block_id)
    if block is None or block.survey_id != survey.id:
        abort(404)
    return block


def _hold(survey):
    """Hold the survey's row until commit and read the questionnaire anew under it, before a change of its blocks
    or flow (add, move, place, delete a block): such changes, renamings and undo/redo then run one after the other,
    and none of them works on a list of blocks loaded before another one's commit."""
    from app import edit_guard

    edit_guard.lock(survey)
    db.session.expire_all()
    return survey


def merge_config(item, parts):
    """Merges parts into the settings of an element. The caller commits."""
    item.config = {**item.config, **parts}


def _get_item(survey, item_id):
    item = db.session.get(Item, item_id)
    if item is None or item.block.survey_id != survey.id:
        abort(404)
    return item


def _block_name(block, lang=None):
    return block.title(lang) or "Block"


def _ensure_content_block(survey):
    """A draft whose only blocks hold the consent gets an empty content block: something to drop question
    types into. Returns True if one was added."""
    if not survey.is_editable or not all(_is_consent_block(b) for b in survey.blocks):
        return False
    survey.blocks.append(Block(position=len(survey.blocks),
                               titles={l: survey.next_block_title() for l in survey.languages}))
    db.session.flush()
    return True


def _embed():
    """The item editor inside the page of a live vote (?embed=1): it stays embedded after saving."""
    return {"embed": "1"} if request.args.get("embed") == "1" else {}


def _back(survey, lang, anchor=""):
    if survey.interview is not None:  # an interview guide: its own page (app/interview/base.py), the element opened again
        item = anchor[len("#item-"):] if anchor.startswith("#item-") else ""
        return redirect(url_for("interview.guide", code=survey.code, item=int(item) if is_whole(item) else None) + anchor)
    if survey.live is not None:  # a live vote: its questions are managed on its own page (app/live/)
        return redirect(url_for("live.manage", code=survey.code) + (anchor if anchor.startswith("#item-") else ""))
    return redirect(url_for("editor.index", survey_id=survey.id, lang=lang) + anchor)


def _renumber(rows):
    for i, r in enumerate(rows):
        r.position = i


def store_flow(survey, root):
    """The changed flow of a survey. The caller commits."""
    survey.flow = root


def set_items(block, rows):
    """The elements of a block in this order, numbered anew. The caller commits."""
    block.items = rows
    _renumber(rows)


def copy_block_look(block, source, titles):
    """A copied block takes the titles (or keeps its own), the display settings and the settings of its source,
    except the demographics. The caller commits."""
    import copy

    block.titles = titles or block.titles
    block.show_title, block.randomize_items = source.show_title, source.randomize_items
    block.settings = {k: v for k, v in copy.deepcopy(source.settings or {}).items() if k != "demographics"}


def _place(item, target, pos=None):
    """Put `item` into block `target` at index `pos` (end if None), renumbering both blocks.

    Both lists are loaded before anything changes: an autoflush in between would treat
    the item as an orphan (cascade delete-orphan) and delete it.
    """
    source = item.block
    target_rows = [i for i in target.items if i.id != item.id]
    if source is not target:
        src_rows = [i for i in source.items if i.id != item.id]
        source.items = src_rows
        _renumber(src_rows)
    pos = len(target_rows) if pos is None else max(0, min(pos, len(target_rows)))
    target_rows.insert(pos, item)
    target.items = target_rows
    _renumber(target_rows)


def _drop_nid(root, block):
    """The flow node a drop next to `block` refers to: a block alone in its loop stands for the loop
    (it moves with it, and nothing joins it by a drop)."""
    from app import flow

    _, parent = flow.find(root, f"k{block.id}")
    alone = parent is not root and parent["t"] == "loop" and len(parent["children"]) == 1
    return parent["id"] if alone else f"k{block.id}"


def _block_beside(survey, neighbour, side, lang):
    """Drop between two blocks: a new, empty block right before/after `neighbour`. Like a block dropped there
    it joins the neighbour's group (randomizer, condition, loop with several blocks), and says so."""
    from sqlalchemy.orm.attributes import flag_modified

    from app import flow

    block = Block(position=len(survey.blocks), titles={lang: survey.next_block_title()})
    survey.blocks.append(block)
    db.session.flush()
    root = flow.normalize(survey)
    flow.place(survey, f"k{block.id}", _drop_nid(root, neighbour), "before" if side == "before" else "after")
    flag_modified(survey, "flow")
    labels = flow.badges(survey).get(block.id)
    if labels:
        flash(de_en("Der neue Block gehört zu: {groups}. Das lässt sich im Reiter „Ablauf“ ändern.",
                    "The new block belongs to: {groups}. You can change this in the tab “Flow”.",
                    groups=" · ".join(labels)), "warning")
    return block


def _unique_code(survey, base):
    """The first free name base1, base2 …, read under the survey's row (edit_guard.taken_codes): two questions added
    at the same time by two members do not get the same name."""
    from app import edit_guard

    used = edit_guard.taken_codes(survey)
    n = 1
    while f"{base}{n}" in used:
        n += 1
    return f"{base}{n}"


def type_counts(user):
    """How often each element type occurs in the surveys this researcher can open: their own and those shared
    with their groups, archived ones included. One grouped query; questions in the trash are not counted."""
    rows = db.session.execute(
        db.select(Item.type, db.func.count()).join(Block, Item.block_id == Block.id)
        .filter(Block.survey_id.in_(access.survey_ids(user))).group_by(Item.type))
    return {kind: n for kind, n in rows}


PALETTE_KEY = "palette_counts"


def palette_counts(user):
    """type_counts as at the first look at the palette in this login session (kept in the session, per person):
    the order by usage changes at most once per session, with the next sign-in."""
    from flask import session

    held = session.get(PALETTE_KEY)
    if isinstance(held, dict) and held.get("u") == user.id and isinstance(held.get("c"), dict):
        return held["c"]
    counts = type_counts(user)
    session[PALETTE_KEY] = {"u": user.id, "c": counts}
    return counts


class _Preset:
    """An entry of the palette that is a set-up type, not a type of its own: "Bildauswahl" is a single choice
    whose options show as images (items/choice.py); a tick in the editor makes it a multiple choice's too.
    label and description: (German, English), read in the language of the page."""

    def __init__(self, key, base, config, label, description, live_only=False, short=None):
        self.key, self.base, self.config, self._label, self._description = key, base, config, label, description
        self._short = short  # the palette's few words (UI audit 2026-10-12, U20)
        self.category = "items"
        self.live_only = live_only  # offered in live votes only (live/manage.html), not in the palette

    @property
    def label(self):
        return de_en(*self._label)

    @property
    def description(self):
        return de_en(*self._description)

    @property
    def short(self):
        return de_en(*self._short) if self._short else ""


PRESETS = {"image_choice": _Preset("image_choice", "single_choice", {"images": True}, ("Bildauswahl", "Image choice"),
                                   ("Antworten als Bilder zum Antippen, hochgeladen oder mit KI erzeugt",
                                    "Answers as images to tap, uploaded or generated with AI"),
                                   short=("Antworten als Bilder", "Answers as images")),
           # live votes: longer texts, on the screen as a list of boxes instead of a word cloud (app/live/, as_wall;
           # Philipp, 2026-10-07)
           "free_text": _Preset("free_text", "text_input", {"multiline": True, "max_length": 1000}, ("Freitext", "Free text"),
                                ("Längere Antworten, auf der Leinwand als Liste", "Longer answers, on the screen as a list"),
                                live_only=True)}


@bp.app_template_global()
def item_preset(item):
    """The palette entry an element was made as, when it is a set-up type (PRESETS): a single choice with images is
    shown as "Bildauswahl" with its icon in the editor's list and on its page, not as "Einfachauswahl" (pre-test
    2026-10-20: a click on "Bildauswahl" seemed to land on a single choice). None for every other element."""
    config = item.config or {}
    return next((p for p in PRESETS.values() if not p.live_only and p.base == item.type
                 and all(config.get(k) == v for k, v in p.config.items())), None)


def palette_types(survey, user):
    """The element types for the palette, the most used first (type_counts); equally often and never used
    ones keep the fixed order. A missing consent stays on top: it is offered only while the survey has none. A type
    that `requires` another (the IAT-Ergebnis an IAT) is offered only when the survey has one; the palette marks it
    "neu" until it is used once (editor/index.html, app.js).
    A preset follows its base type; it is not counted (its items are items of the base type). The counts are taken
    once per login session (palette_counts): one element added does not move the entries under the hand (UI/UX
    audit 2026-10-05, V102)."""
    counts = palette_counts(user)
    kinds = []
    for t in items.all_types():
        if getattr(t, "interview_only", False):  # the Leitfrage: interview guides only (app/interview/base.py)
            continue
        if getattr(t, "experimental", None) and not experimental.enabled(t.experimental):  # app/experimental.py
            continue
        if not getattr(t, "in_diary", True) and getattr(survey, "sampling", None) is not None:
            continue  # asked again and again in a diary study, the sensitive question would lose its protection
        requires = getattr(t, "requires", None)  # a feedback that belongs to an element (IAT-Ergebnis): only with it
        if requires and not any(i.type == requires for b in survey.blocks for i in b.items):
            continue
        if t.key != "consent" or survey.consent_item is None:
            kinds.append(t)
        kinds += [p for p in PRESETS.values() if p.base == t.key and not p.live_only]
    return sorted(kinds, key=lambda t: (t.key != "consent", -counts.get(t.key, 0)))  # stable: ties as before


# What the editor's pages change in blocks and elements (tests/platform/test_route_content.py: a route changes no row
# itself). The caller holds the undo step and commits.

def insert_item(block, item, position):
    """`item` into `block` at `position`, the elements numbered anew."""
    rows = list(block.items)
    rows.insert(position, item)
    block.items = rows
    _renumber(rows)


def set_answer_mode(item, mode):
    """Optional, required …; a consent is always required."""
    item.answer_mode = "required" if item.type == "consent" else (mode if mode in Item.ANSWER_MODES else "optional")


def try_meta(item, code, mode):
    """The code and answer mode of the editor's unsaved form, for the preview (the caller rolls back)."""
    if code is not None:
        item.code = code
    if mode is not None:
        item.answer_mode = mode


def replace_with_construct(item, kind_key, config, texts, code):
    """The element becomes the construct: type, settings, wordings and code."""
    item.type, item.config, item.texts, item.code = kind_key, config, texts, code


def append_construct(item, config, texts, citation):
    """The statements of a construct (settings `config`, wordings `texts`) after the element's own, as a scale of its
    own; its citation becomes the source of the items, after any given."""
    import copy

    own = copy.deepcopy(item.config)
    own_texts = copy.deepcopy(item.texts or {})
    taken = {s.get("code") for s in own.get("statements", []) if s.get("code")}
    for s in config.get("statements", []):
        if s.get("check"):
            continue
        new = {"id": new_id(), "code": "" if s.get("code") in taken else s.get("code", ""),
               "reverse": bool(s.get("reverse"))}
        own.setdefault("statements", []).append(new)
        for code_lang, words in texts.items():
            text = ((words or {}).get("statements") or {}).get(s["id"])
            if text:
                own_texts.setdefault(code_lang, {}).setdefault("statements", {})[new["id"]] = text
    cited = (citation or "").strip()
    before = (own.get("source") or {}).get("text") or ""
    if cited and cited not in before:
        own["source"] = {**(own.get("source") or {}), "text": f"{before}; {cited}" if before else cited}  # keeps own, note
    item.config, item.texts = own, own_texts


def unlock(item):
    """Structural changes to a validated construct allowed; it is then reported as adapted. Returns whether it was
    one."""
    import copy

    config = copy.deepcopy(item.config)
    if "construct" not in config:
        return False
    config["construct"]["unlocked"] = True
    item.config = config
    return True


def set_level_of(item, level):
    """The measurement level of an element (the one-click fix of the pre-launch check)."""
    from sqlalchemy.orm.attributes import flag_modified

    item.config = {**(item.config or {}), "level": level}
    flag_modified(item, "config")


def new_block(survey, titles, part=None):
    """A block at the end; in a diary study, `part` puts it into the section of that part."""
    block = Block(position=len(survey.blocks), titles=titles)
    if part:
        block.settings = {"part": part}
    survey.blocks.append(block)
    return block


def set_block(block, title=None, lang=None, show_title=None, randomize_items=None):
    """The name of a block in one language and its two ticks; None leaves a field as it is."""
    if title is not None:
        block.titles = {**(block.titles or {}), lang: title.strip()[:300]}
    if show_title is not None:
        block.show_title = show_title
    if randomize_items is not None:
        block.randomize_items = randomize_items


def set_block_settings(block, settings):
    """The settings of a block (tempo hint, page times, …) as a whole."""
    block.settings = settings


def set_content(item, config, texts):
    """Settings and wordings of an element as a whole (an AI suggestion taken, or the state before put back)."""
    item.config, item.texts = config, texts
