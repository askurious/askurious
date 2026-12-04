"""Which waves a survey belongs to (survey.waves, set on the page "Studienplan"; app/waves.py links and merges
them). Apart from the pages, so that the plan, the metadata and the texts ask without importing one (architecture
review 2026-11-29, E5)."""
from typing import Any

MAX_LABEL = 40


def of(survey: Any) -> list[dict[str, Any]]:
    """[{"survey": id, "label": str}] of the waves this survey belongs to, in their order; [] for none."""
    rows = ((survey.waves or {}).get("waves") or []) if survey is not None else []
    out: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("survey"), int):
            out.append({"survey": row["survey"], "label": str(row.get("label") or "")[:MAX_LABEL]})
    return out if any(r["survey"] == survey.id for r in out) else []
