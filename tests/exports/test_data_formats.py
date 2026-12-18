"""The data set for statistics programs: one selection object and one register of formats (design pattern review
2026-12-18, E7)."""
from app import export_spss
from app.data_selection import Selection


def test_the_selection_gives_the_keywords_of_every_export():
    pool = {"all": True, "sources": ("real", "dummy"), "drop": True}
    assert Selection.of_pool(pool, scales=True).kwargs() == {
        "include_incomplete": True, "sources": ("real", "dummy"), "speed_sources": ("real", "dummy"),
        "drop_speeders": True, "scales": True, "standard": False}


def test_every_format_has_its_file_ending_and_kind():
    assert set(export_spss.FORMATS) == {"spss", "sav", "omv", "rds", "dta"}
    assert {f.ext for f in export_spss.FORMATS.values()} == {"zip", "sav", "omv", "rds", "dta"}


def test_a_data_file_comes_with_its_name_and_type(monkeypatch):
    seen = {}

    def build(survey, **kwargs):
        seen.update(kwargs)
        return b"file"

    monkeypatch.setitem(export_spss.FORMATS, "dta", export_spss.DataFormat(build, "application/x-stata-dta", "stata", "dta"))
    monkeypatch.setattr(export_spss.export, "filename", lambda survey, kind: f"survey-{kind}.csv")
    assert export_spss.data_file("dta", object(), Selection(standard=True)) == (
        b"file", "application/x-stata-dta", "survey-stata.dta")
    assert seen["standard"] is True and seen["speed_sources"] == ("real",)
