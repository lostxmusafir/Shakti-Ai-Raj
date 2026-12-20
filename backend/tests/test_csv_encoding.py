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


def test_feedback_correction_sql_must_be_a_single_read_only_query(tmp_path):
    from app.ai.learning.feedback_service import FeedbackService, FeedbackSubmission

    csv = tmp_path / "d.csv"
    csv.write_text("region,amt\nDelhi,5\nPune,7\n", encoding="utf-8")

    def submit(sql):
        return FeedbackService.record_feedback(FeedbackSubmission(
            analysis_id="a", user_id="u", unit_id="x", user_role="employee", question="q",
            category="incorrect_answer", correction_sql=sql, dataset_path=str(csv),
        ))

    assert submit("SELECT SUM(amt) AS total FROM dataset").verification_status == "verified"
    assert submit("SELECT 1; DROP TABLE dataset").verification_status == "verification_failed"
    assert submit("SELECT * FROM read_csv_auto('/etc/passwd')").verification_status == "verification_failed"
