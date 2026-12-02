"""The request's side of quality: the page of the list."""
from app import quality


def page(survey, pool):
    """What the page "Qualitätssicherung" computes from the participations: {"speed": export.speed_data, "tempo_pages":
    tempo.calibration (with page times), "patterns": summary()}. Kept per server process under stamp(): a page shown
    again with nothing changed reads no participation (before: every one decoded on every request, 1.5 s at 2000;
    audit 2026-10-10, Q-Rest). Kept also on the server for every process (results_store, file "quality"), under
    stamp() and the program: another process, the report process and the next one after a restart read it instead of
    computing it anew (4.6 s at 5000, 8.4 s at 10 000 participations; performance audit 2026-10-18, PERF rest).
    Computed, the participations are read once for all three. The result is shared: callers must not change it."""
    key = quality._page_key(survey, pool)
    found = quality._PAGE.get(key) or quality._from_store(survey, pool, key)
    if found is None:
        from flask import g

        from app import heavy

        already_held = g.get("_heavy_place") is not None
        if not heavy.hold():
            from flask import abort

            abort(heavy.busy())
        try:
            return quality._build_page(survey, pool, key)
        finally:
            if not already_held:
                heavy.release()
    return found
