"""What a data export holds: which participations (complete only or all, the sources of the data pool, without the
speeders) and which further columns (scale scores, the standard variables). One object instead of the same six
keywords at every export and every caller (design pattern review 2026-12-18, E7: parameter object)."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Selection:
    include_incomplete: bool = False
    sources: Any = ("real",)  # the sources of the data pool (app/surveys/base.py, data_pool)
    drop_speeders: bool = False
    scales: bool = False  # the scale scores as columns (app/scales.py)
    standard: bool = False  # the KonsortSWD standard variables x_... (app/standard_vars.py)

    @classmethod
    def of_pool(cls, pool: Mapping[str, Any], scales: bool = False, standard: bool = False) -> "Selection":
        """From the data pool of a page or a token ({"all", "sources", "drop"}) and the two ticks of the export."""
        return cls(include_incomplete=pool["all"], sources=pool["sources"], drop_speeders=pool["drop"], scales=scales,
                   standard=standard)

    def kwargs(self) -> dict[str, Any]:
        """The keywords of the export functions; the speeder median comes from the same sources as the data."""
        return {"include_incomplete": self.include_incomplete, "sources": self.sources, "speed_sources": self.sources,
                "drop_speeders": self.drop_speeders, "scales": self.scales, "standard": self.standard}
