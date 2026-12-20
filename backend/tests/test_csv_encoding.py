from app.analysis.profiling.profiler import DataProfiler
from app.api.v1.routes.files import _ensure_utf8_csv


def test_windows_code_page_csv_is_converted_so_it_can_be_profiled(tmp_path):
    raw = "name,city,amount\nJosé,Zürich,10\nRenée,Köln,20\n".encode("cp1252")
    fixed = _ensure_utf8_csv(raw)
    assert fixed.decode("utf-8").startswith("name,city,amount")
    path = tmp_path / "ledger.csv"
    path.write_bytes(fixed)
    profile = DataProfiler.profile_file(str(path), path.name)
    assert [c["name"] for c in profile["columns"]] == ["name", "city", "amount"]


def test_utf8_csv_is_left_untouched():
    raw = "नाम,रकम\nराज,10\n".encode("utf-8")
    assert _ensure_utf8_csv(raw) == raw
