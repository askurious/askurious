"""The rule of small cells: a number of participations under MIN_CELL (and above 0) is shown as "< 5" wherever it
breaks the participations down (Administration > Befragungen, app/admin/stats.py; the summarised results and the
break-offs per page for programs and AI agents, app/api_queries.py), so nobody can single out one person by a
small group. Totals stay exact. The dashboards keep their own setting per board (app/boards/base.py)."""

MIN_CELL = 5


def small_cell(n):
    """A number of participations in a breakdown: under MIN_CELL (and above 0) as "< 5"."""
    return f"< {MIN_CELL}" if 0 < n < MIN_CELL else n
