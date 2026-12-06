"""Values OOXML cannot hold (security review 2026-12-06): NaN and infinity stay empty cells, control characters
leave the names of sheets, so the file opens."""
import io
import zipfile

from app import xlsx


def test_no_nan_and_no_control_characters():
    data = xlsx.workbook([("Blatt\x01eins", ["a", "b"], [[float("nan"), float("inf")], [1.5, 2]], [10, 10])])
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
        book = z.read("xl/workbook.xml").decode()
    assert "nan" not in sheet.lower() and "inf" not in sheet.lower() and "<v>1.5</v>" in sheet
    assert "\x01" not in book and "Blatteins" in book
