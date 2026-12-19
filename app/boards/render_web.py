"""The request's side of the dashboards' rendering: the board the request names, its language and the page around the tiles."""
from flask import abort, current_app, jsonify, render_template, request, url_for
from markupsafe import Markup

from app.boards import render
from app.boards.base import expiry
from app.models import Survey
from app.panel import entry as panel
from app.panel import link_groups


def _live(board, state, public=False):
    """What the open page asks for now and then: the version, and the tiles if the page has another one."""
    version = render._version(state)
    if request.args.get("v") == version:
        return jsonify(v=version)
    html = render._public_tiles(board, state) if public else render.render_tiles(board, state)
    return jsonify(v=version, html=html, stand=render._stand(state), n=state.get("n"))


def _language_links(survey, current):
    """[(language, its name, address, shown now?)] for the switch on the page; nothing for one language."""
    from app.surveys import LANGUAGE_NAMES

    if len(survey.languages or []) < 2:
        return []
    args = {k: v for k, v in request.args.items() if k in ("hoersaal", "beispiel")}
    return [(code, LANGUAGE_NAMES.get(code, code).split(" (")[0], url_for(request.endpoint, **request.view_args, **args, lang=code), code == current)
            for code in survey.languages]


def _person_parts(survey, share, participant_url):
    """(participation link of the person, its QR code, the person's status, the status of everyone) for the link of a
    person, a group or "Stand für alle" of the links per person; None where it does not apply. participant_url:
    links.participant_url, passed by _page."""
    if not share.param:
        return None, None, None, None
    if share.link_group == link_groups.ALL:  # "Stand für alle" (concept stand-fuer-alle): every group and person
        return None, None, None, link_groups.overview(survey, share.param, panel.group_counts(survey), share.value)
    person_url = person_qr = person = None
    # the link of one person (a link per person with a name, "Eigene Links"): their own participation link on top, to
    # copy and as QR code, so the person gets both in one place (UI/UX audit 2026-10-09, X57, S19)
    if share.value in panel.value_labels(survey).get(share.param, {}):
        person_url = participant_url(survey, [(share.param, share.value)])
        person_qr = render._qr(person_url)
    # the person's own number against their target and the sum of their group (E9 of
    # anwerbe-links-gruppensoll-konzept.md): never a name or a number of another member
    if share.link_group:  # the link of a group (E8): its sum against its target, no member's name or number
        group = link_groups.group_status(survey, share.param, share.link_group, panel.group_counts(survey))
        person = {"own": None, "target": 0, "group": group} if group else None
    elif link_groups.per_person(survey, share.param) or link_groups.groups_of(survey, share.param):
        person = link_groups.person_status(survey, share.param, share.value, panel.group_counts(survey))
    return person_url, person_qr, person, None


def _page(board, state, live_url, share=None, hall=False, frame=False, arrange=False, images=False, embed=False):
    from app import links

    survey = board.survey
    qr = None
    if hall:
        qr = render._qr(links.participant_url(survey))
    person_url, person_qr, person, overview = _person_parts(survey, share, links.participant_url) if share is not None and not hall else (None,) * 4
    page = render_template("boards/view.html", overview=overview, person_url=person_url, person_qr=person_qr, person=person, board=board, survey=survey, state=state, tiles=Markup(render.render_tiles(board, state)),
                           share=share, expires=expiry(share) if share else None, hall=hall, frame=frame, embed=embed, arrange=arrange, images=images, qr=qr, live_url=live_url, join_url=links.participant_url(survey) if hall else None,
                           stand=render._stand(state), version=state["key"][:16] + ("s" if state.get("sampled") else ""),
                           lang=state.get("lang") or survey.default_language, live=survey.status == Survey.RUNNING or frame,
                           language_links=_language_links(survey, state.get("lang")),
                           cited=[] if hall else render.page_sources(state, state.get("lang") or survey.default_language),
                           closed=survey.status == Survey.CLOSED,
                           every=current_app.config.get("BOARD_POLL_SECONDS", 15) if not hall else current_app.config.get("BOARD_HALL_POLL_SECONDS", 5))
    return page, 200, {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _board(survey, board_id):
    board = next((b for b in survey.boards if b.id == board_id), None)
    if board is None:
        abort(404)
    return board
