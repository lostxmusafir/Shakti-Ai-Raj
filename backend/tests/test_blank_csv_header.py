import duckdb

from app.analysis.profiling.profiler import DataProfiler


def test_blank_csv_header_gets_the_name_duckdb_uses(tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text("a,,c\n1,2,3\n4,5,6\n", encoding="utf-8")

    profiled = [column["name"] for column in DataProfiler.profile_file(str(path), "blank.csv")["columns"]]
    loaded = [d[0] for d in duckdb.connect().execute("SELECT * FROM read_csv_auto(?)", [str(path)]).description]

    assert profiled == loaded == ["a", "column1", "c"]
