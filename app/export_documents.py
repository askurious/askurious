"""The texts that go with the data (app/export.py): questionnaire.md with every confirmation and consent wording, and
the README of the data folder."""
from types import SimpleNamespace

from app import constructs, export, export_long, item_condition, item_jump, item_source, theme
from app import rows as row_logic
from app.extensions import db
from app.items.base import DONT_KNOW_CODE, legal_flat
from app.models import Response


def _consent_history(item, kind, lang):
    """For questionnaire.md: which confirmations each questionnaire version asked and every wording of the consent
    someone could agree to, with the time it began (Ralf, 2026-11-27: it must always be possible to tell which
    declaration each participant agreed to). Nothing for a consent with one version and one wording."""
    out, versions, kept = [], kind.shown_by_version(item), kind.wordings(item)
    if len({tuple(keys) for keys in versions.values()}) > 1:
        out += ["", "  Confirmations asked per questionnaire version (column qversion; a column of a confirmation "
                "is empty for participations whose version did not ask it):", ""]
        out += [f"  - Version {v}: " + (", ".join(f"`{item.code}_{k}`" for k in keys) or "none")
                for v, keys in sorted(versions.items(), key=lambda row: int(row[0]))]
    if len(kept) > 1:
        out += ["", f"  Wordings of the consent (column `{item.code}_text`: the number of the wording the page showed when "
                "the person agreed; for agreements before 2026-11-27 the one in force when the participation began):"]
        for w in kept:
            since = (f"from {w['from'].replace('T', ' ')} UTC" if w.get("from") else
                     f"as found on {(w.get('noted') or '')[:10]}, when wordings began to be kept; earlier corrections are not known")
            t = (w.get("texts") or {}).get(lang) or {}
            out += ["", f"  Wording {w['n']} (questionnaire version {w.get('qversion') or 1}, {since}):", ""]
            if t.get("question"):
                out += ["  > **" + t["question"] + "**", "  >"]
            out += ["  > " + legal_flat(t.get("body") or "").replace("\n", "\n  > ")]
            if t.get("pool"):
                out += ["  >", "  > " + t["pool"].replace("\n", "\n  > ")]
            out += ["  >"] + [f"  > - [{k}] {text}" for k, text in t.get("confirmations") or []]
            out += ["  >", f"  > {t.get('note') or ''} [{t.get('agree') or ''}] [{t.get('disagree') or ''}]".rstrip()]
    return out


def questionnaire_md(survey, public=False):
    """The questionnaire as Markdown (default language): flow, loops, pages, items with codes. public: for a deposit
    (app/zenodo.package), without the wording of constructs in constructs.NOT_SHARED (withheld())."""
    from app import flow, loops

    kept_back = export.withheld(survey) if public else set()
    lang = survey.default_language
    badges = flow.badges(survey, "en")  # the Markdown is written in English
    out = [f"# {survey.title}", "", f"Language: {lang}. Variable names in `code` font.", "",
           f"Look of the pages (questionnaire version {survey.qversion or 1}): {_look(survey)}.", ""]
    for n, block in enumerate(survey.blocks, start=survey.block_start):  # the consent block is block 0
        out += [f"## Block {n}: {block.title() or 'untitled'}", ""]
        for b in badges.get(block.id, []):
            out.append(f"*Flow:* {b}  ")
        if block.randomize_items:
            out.append("*Items shown in random order within each page.*  ")
        loop = loops.config(block)
        first_in_loop = loops.active(block) and loops.blocks_in(survey, loops.node_of(block))[0].id == block.id
        if loops.active(block) and not first_in_loop:
            out += ["", f"*Part of the loop* `{loop['code']}` (table above).  "]
        if first_in_loop:
            out += ["", f"**Loop** `{loop['code']}` over "
                    + ", ".join(b.title() or "untitled" for b in loops.blocks_in(survey, loops.node_of(block))) + ": "
                    + loops.selection_text(survey, loop, en=True)
                    + (", random order" if loop["order"] == "random" else ""), "",
                    "| # | " + " | ".join(c["name"] for c in loop["columns"]) + " |",
                    "|---|" + "---|" * len(loop["columns"])]
            for r_no, row in enumerate(loop["rows"], start=1):
                out.append(f"| {r_no} | " + " | ".join(loops.value(loop, row, c, lang, lang) for c in loop["columns"]) + " |")
        out.append("")
        for p_no, page in enumerate(block.pages(), start=1):
            out += [f"### Page {p_no}", ""]
            for item in page:
                kind, t = item.kind, item.t(lang)
                head = f"- `{item.code}` ({kind.label}, {item.answer_mode}{', drop-down list' if kind.dropdown(item) else ', search field' if kind.search(item) else ''})"
                if item.id in kept_back:
                    out.append(f"{head}: {export.WITHHELD}")
                    out += [f"  - `{col}`" for col, _ in export._plain_columns(item)]
                    continue
                question = (t.get("question") or "").replace("\n", " ")
                out.append(head + (f": {question}" if question else ""))
                if item_condition.of(item):  # as the conditions of the flow above ("*Flow:*")
                    out.append(f"  - *Shown only if:* {item_condition.text(item, lang, 'en')}")
                if item_jump.over(item):  # left out by the jump of a filter question (app/item_jump.py)
                    out.append(f"  - *Skipped if:* {item_jump.skip_text(item, lang, 'en')}")
                out += [f"  - *Jump:* {rule}" for rule in item_jump.rule_texts(item, lang, "en")]
                if item.type in ("single_choice", "multiple_choice"):
                    out += [f"  - `{o['code']}` {o['label']}"
                            + (f" (with a text field: `{kind.text_column(item, o)}`)" if o.get("text") else "")
                            for o in kind.options(item, lang)]
                elif item.type == "likert":
                    labels = kind.labels(item, lang)
                    out.append(f"  - Scale 1–{item.config['points']}: " + " / ".join(l for l in labels if l))
                    out += [f"  - `{s['export_code']}` {s['text']}" + (" (reverse coded)" if s.get("reverse") else "")
                            + (f" (shown only if {row_logic.text(item, s, lang, 'en')})" if s.get("when") else "")
                            for s in kind.statements(item, lang)]
                    if item.config.get("dont_know"):
                        out.append(f"  - Plus \"don't know\" (exported as {DONT_KNOW_CODE}, counts as missing)")
                elif item.type == "semantic":
                    out.append(f"  - Scale 1–{item.config['points']}")
                    out += [f"  - `{p['export_code']}` {p['left']} – {p['right']}" + (" (reverse coded)" if p.get("reverse") else "")
                            + (f" (shown only if {row_logic.text(item, p, lang, 'en')})" if p.get("when") else "")
                            for p in kind.pairs(item, lang)]
                elif item.type == "rating":
                    lo, hi = kind.bounds(item)
                    out.append(f"  - {item.config['style']}, {lo:g}–{hi:g}")
                    if item.config.get("dont_know"):
                        out.append(f"  - Plus \"don't know\" (exported as {DONT_KNOW_CODE}, counts as missing)")
                elif item.type == "text_input" and item.config.get("validation", "none") != "none":
                    out.append(f"  - Validation: {item.config['validation']}")
                elif kind.questionnaire_lines(item, lang):
                    out += kind.questionnaire_lines(item, lang)
                elif item.type == "psm":
                    if t.get("product"):
                        out += ["", "  > " + t["product"].replace("\n", "\n  > "), ""]
                    out += [f"  - `{item.code}_{k}` {t.get('q_' + k, '')}" for k in kind.sequence(item)]
                    if kind.nms(item):
                        out += [f"  - `{item.code}_nms_{k}` {t.get('nms_' + k, '')} (1–5: "
                                + " / ".join(kind.nms_labels(item, lang)) + ")" for k in ("c", "e")]
                    out.append(f"  - Unit: {kind.unit_label(item, lang) or '-'}, consistency: {item.config.get('consistency', 'required')}")
                elif item.type == "consent":
                    out += ["", "  > " + legal_flat(t.get("body") or "").replace("\n", "\n  > ")]
                    pool = kind.pool_notice(item, lang)
                    if pool:
                        out += ["  >", "  > " + pool.replace("\n", "\n  > ")]
                    out += _consent_history(item, kind, lang)
            out.append("")
    return "\n".join(out) + "\n"


def _look(survey, responses=None):
    """The theme of the survey pages in words (app/theme.py); with the counts of the shown look if it followed
    the device."""
    look = theme.of(survey)
    shown = None
    if theme.is_auto(look) and responses is not None:
        shown = {}
        for r in responses:
            key = (r.paradata or {}).get("_scheme")
            if key:
                shown[key] = shown.get(key, 0) + 1
    return theme.describe(look, "en", shown)


def _identifiers_sentence(survey, open_answers):
    """What of a person the platform stored, from the columns there are (audit 2026-10-10, E-6): no IP address ever;
    identifiers from the link only where the survey stores URL parameters; a personal code where it asks one."""
    from app.panel import entry as panel

    out = "no IP addresses were stored."
    stored = panel.stored_names(survey)
    if stored:
        out += (" Identifiers from the link were stored with the participations on the platform (URL parameter"
                + ("s " if len(stored) > 1 else " ") + ", ".join(f"`{n}`" for n in stored)
                + ", e.g. ids of a panel; pseudonymous); they are not in this dataset.")
    else:
        out += " No identifiers from the link were stored."
    codes = [i.code for b in survey.blocks for i in b.items if i.type == "personal_code"]
    if codes:
        out += (" A self-generated personal code to link waves was asked (" + ", ".join(f"`{c}`" for c in codes) + "); "
                + ("it is included." if open_answers else "it is not included."))
    return out


def readme_md(survey, open_answers=False, include_incomplete=False):
    """include_incomplete: data.csv and the long formats hold the unfinished participations too (Coscine)."""
    from app import pagetime, paradata, tempo, vignettes
    from app.timeutil import fmt

    # the two small columns it needs, not every participation with all its answers (audit 2026-10-06, P11)
    completed = [SimpleNamespace(params=params, paradata=data) for params, data in db.session.execute(
        db.select(Response.params, Response.paradata).filter(
            Response.survey_id == survey.id, Response.source == "real", Response.status == Response.COMPLETED))]
    # a live vote: a further word of a device is a row, not a person (T-19)
    extra_words = sum(1 for r in completed if (r.params or {}).get("live_extra")) if survey.live is not None else 0
    completed = [r for r in completed if not (survey.live is not None and (r.params or {}).get("live_extra"))]
    lines = [
        f"# Data and materials: {survey.title}", "",
        (survey.description or "").strip(), "",
        "## Files", "",
        ("- `data.csv`: one row per participation, unfinished ones included (column `status`; UTF-8, comma separated). "
         if include_incomplete else "- `data.csv`: one row per completed participation (UTF-8, comma separated). ")
        + "Reverse-coded items are already recoded; randomized orders are in `*_order` columns. A typed text that "
        "starts with =, +, - or @ (also after spaces) has an apostrophe in front, as protection against formulas in "
        "spreadsheets; remove it when reading the file into R or Python if needed.",
        "- `codebook.csv`: variables, labels, value labels, and notes.",
        "- `questionnaire.md`: the questionnaire with flow, randomization, and loops.",
        "- `survey.json`: the questionnaire with all its settings as a survey file of Askurious (format "
        "`askurious-survey`); it can be read in again as a new survey. Images are not in it (see `images.zip`); the "
        "wording of instruments without a general publication permission is left out, as in `questionnaire.md`.",
        "- `survey-material.pdf`: the questionnaire as participants saw it (part 1) and with notes beside each element "
        "on display logic, conditions, randomisation, required answers and checks (part 2).",
        "- `ddi-lifecycle.xml`: study, questionnaire with flow, questions, answer codes and every column of `data.csv` "
        "after the standard of the Data Documentation Initiative (DDI Lifecycle 4.0, public review draft), with the "
        "DDI controlled vocabularies for mode of collection, time method and sampling procedure; for data archives.",
        "- `ddi-codebook.xml`: the study description and every column of `data.csv` as DDI Codebook 2.5, the version "
        "the CESSDA Data Catalogue and the European Question Bank read.",
        "- `cdif.jsonld`: the data set and its columns as schema.org JSON-LD after the Cross-Domain Interoperability "
        "Framework (CDIF 1.1: Core, Discovery, Data Description), for catalogues across disciplines.",
    ]
    for note in dict.fromkeys(i.kind.long_export_note for b in survey.blocks for i in b.items
                              if i.kind.long_export and (open_answers or not i.kind.long_private)):
        lines.append(note)
    from app import coding

    coded = bool(coding.guide_md(survey, examples=False))  # zenodo.package adds kodierleitfaden.md then
    if coded:
        lines.append("- `kodierleitfaden.md`: the coding guide of the open answers: per coded answer column its "
                     "categories with definitions and how far it is coded" + ("" if open_answers else
                     " (without anchor examples, which may quote answers)") + ".")
    if export_long.loop_tables(survey):
        lines.append("- `*_table.csv`: the table of a loop, one row per pass: `zeile` (the number in the suffix `_n` of "
                     "the answers and in `<loop>_order`), then every column of the table in the default language, "
                     "translations as `<column>_<language>`; with a design also `deck`.")
    if vignettes.nodes(survey):
        lines.append("- `vignettes_*_long.csv`: long format of a vignette loop (participant × vignette shown): deck, "
                     "position, the level of every factor, then the answers to the questions of the loop, what its "
                     "external sections handed back and what its web services gave.")
    if export_long.loop_long_nodes(survey):
        lines.append("- `loop_*_long.csv`: long format of a loop (participant × pass): `position` (order of the "
                     "pass), `zeile` (the table row, as in the suffix `_n` of `data.csv`), the values of that row, then "
                     "the answers given in that pass.")
    if include_incomplete and (lines[-1].startswith(("- `vignettes_", "- `loop_")) or any(
            i.kind.long_export and (open_answers or not i.kind.long_private) for b in survey.blocks for i in b.items)):
        lines.append("- The long formats hold the same participations as `data.csv`; `resp_id` joins them.")
    from app.models import Asset

    if any(a.status == Asset.APPROVED for b in survey.blocks for i in b.items if i.type != "media" for a in i.assets):
        lines.append("- `images.zip`: the images shown in the questionnaire (`image_<variable>_<n>.*`) and `images.csv`, "
                     "which names each image's variable, variant, source (upload or AI) and, for generated images, "
                     "model, style and prompt. Its rights_* columns record image-specific attribution, terms and "
                     "any researcher's declaration allowing public archiving. These declarations are not a new licence "
                     "grant or legal verification. The data-set licence does not replace the stated image terms.")
    if extra_words:
        lines.append(f"- Live vote with several answers per device: {extra_words} rows of `data.csv` are further words "
                     "of a device (`weiteres_wort` = 1), not further people; count people, missing shares and "
                     "relations between questions on the rows with `weiteres_wort` = 0.")
    lines += ["", "## Collection", "",
              f"- Completed participations: {len(completed)}",
              f"- Field period: {fmt(survey.opened_at, False) or '–'} to {fmt(survey.closed_at, False) or 'ongoing'}",
              f"- Declined consents (not stored): {survey.declined_count or 0}",
              "- Identifiers: " + _identifiers_sentence(survey, open_answers)
              + " This dataset leaves out participation ids and URL parameters; start and end are given as month only."
              + (" Coarse technical information was recorded (" + ", ".join(c for c, _ in paradata.COLUMNS)
                 + ") but is not included here." if survey.paradata else "")
              + (" Free-text answers, exact map positions, postal codes and exact dates are not included." if not open_answers
                 and export.open_columns(survey) else "")
              + (" The categories the researchers assigned to free-text answers are included (columns `<column>_k<n>`, "
                 "one 0/1 column per category, or `<column>_kat`, one category per answer; see `kodierleitfaden.md`)."
                 if coded else "")
              + (" The time spent on each page was recorded (columns t_…, seconds)."
                 if getattr(survey, "page_timing", False) else "")
              + (" It was counted how often a participant left the window or tab and how often text was pasted into "
                 "a text field (columns focus_lost, focus_pages, pasted; counts only)."
                 if getattr(survey, "focus_paste", False) else "")
              + (" Also counted were the characters pasted and the input steps in text fields (columns pasted_chars, "
                 "text_inputs; counts only)." if getattr(survey, "focus_paste", False) and getattr(survey, "focus_inputs", False) else "")
              + (" The country and, within Germany, the federal state were estimated once from the IP address with a "
                 "table on the server (columns geo_country, geo_state; the address itself was never stored; the state "
                 "is an estimate)." if getattr(survey, "geo_ip", False) else "")
              + (f" Pages sent faster than {tempo.MS_PER_WORD} ms per word of their question texts were shown once "
                 f"more with a note asking to check the answers ({'once per participation' if tempo.dose(survey) == 'once' else 'every time'}; "
                 "Conrad et al., 2017; columns tempo_…)." if tempo.active(survey) else "")
              + (" The pages of some blocks had a minimum viewing time before “Next” worked, or a time limit after "
                 "which the page went on automatically with the answers given by then (see the codebook, column time_up)."
                 if pagetime.any_time(survey) else ""),
              "- Look of the survey pages: " + _look(survey, completed) + ".",
              ""]
    consent = survey.consent_item
    if consent is not None and consent.config.get("ethics"):
        ref = consent.config.get("ethics_ref")
        lines[-1:-1] = ["- Ethics: approved by an ethics committee" + (f" ({ref})" if ref else "") + "."]
    used = {}
    for b in survey.blocks:
        for i in b.items:
            c = constructs.info(i)
            if c:
                # a construct without a source (the standard question on age) by its name (audit 2026-10-10, E-7)
                cite = (c["citation"] or "").strip() or f"{c['label']} (no published source)."
                used.setdefault(cite, []).append(f"`{i.code}`" + (" (modified)" if c["modifications"] else ""))
            elif item_source.text(i):  # a scale of its own with the source given at it (app/item_source.py)
                adapted = item_source.note(i)  # how the items were adapted (gekürzt, übersetzt …)
                used.setdefault(item_source.text(i), []).append(f"`{i.code}`" + (f" ({adapted})" if adapted else ""))
    if used:
        lines += ["## Instruments", "", "Details, wording, and references: `constructs.md`. The wording of these "
                  "instruments is not covered by the licence of this deposit: it stays with its authors and publishers "
                  "and follows the terms of use given in `constructs.md`.", ""]
        lines += [f"- {cite} Variables: {', '.join(codes)}" for cite, codes in used.items()] + [""]
    methods = {}
    for b in survey.blocks:
        for i in b.items:
            for cite in i.kind.references(i):
                methods.setdefault(cite, []).append(f"`{i.code}`")
    if methods:
        lines += ["## Methods", ""]
        lines += [f"- {cite} Variables: {', '.join(codes)}" for cite, codes in methods.items()] + [""]
    lines += ["## Authors", ""]
    lines += [f"- {m.display_name}" + (f", {m.affiliation}" if m.affiliation else "")
              + (f" (https://orcid.org/{m.orcid_id})" if m.orcid_id else "") for m in survey.members]
    return "\n".join(lines) + "\n"
