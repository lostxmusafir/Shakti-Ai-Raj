import os
import pytest
from app.storage.local import StorageService
from app.analysis.profiling.profiler import DataProfiler

@pytest.mark.asyncio
async def test_storage_service(tmp_path):
    storage = StorageService(base_dir=str(tmp_path))
    data = b"id,name\n1,alpha\n2,beta"
    storage_key = await storage.save_file("test.csv", data)
    assert storage_key is not None
    
    # Read back
    read_data = storage.read_file(storage_key)
    assert read_data == data

    # Exists & Delete
    path = storage.get_file_path(storage_key)
    assert os.path.exists(path)
    assert storage.delete_file(storage_key) is True
    assert not os.path.exists(path)

def test_data_profiler_csv():
    sample_path = os.path.abspath("data/samples/incidents.csv")
    profile = DataProfiler.profile_file(sample_path, "incidents.csv")
    
    assert profile["row_count"] == 12
    assert profile["column_count"] == 6
    col_names = [c["name"] for c in profile["columns"]]
    assert "incident_id" in col_names
    assert "department" in col_names
    assert "severity" in col_names
    assert "resolution_hours" in col_names

    res_col = next(c for c in profile["columns"] if c["name"] == "resolution_hours")
    assert res_col["inferred_type"] in ["float", "integer"]
    assert res_col["null_count"] == 0


def test_data_profiler_semicolon_csv_and_local_example_retrieval(tmp_path, monkeypatch):
    csv_path = tmp_path / "bank.csv"
    csv_path.write_text('age;"job";"duration"\n30;"admin.";261\n45;"technician";151\n', encoding="utf-8")
    profile = DataProfiler.profile_file(str(csv_path), "bank.csv")
    assert profile["row_count"] == 2
    assert profile["column_count"] == 3
    assert [c["name"] for c in profile["columns"]] == ["age", "job", "duration"]

    unnamed_csv = tmp_path / "indexed.csv"
    unnamed_csv.write_text(",id,pulse\n0,1,100\n1,2,110\n", encoding="utf-8")
    unnamed_profile = DataProfiler.profile_file(str(unnamed_csv), "indexed.csv")
    assert [c["name"] for c in unnamed_profile["columns"]] == ["id", "pulse"]

    codes_csv = tmp_path / "codes.csv"
    codes_csv.write_text("VendorID,zipcode,latitude,total_amount\n1,10001,40.71,25.5\n2,10002,40.72,30.0\n1,10001,40.71,15.0\n", encoding="utf-8")
    codes_prof = DataProfiler.profile_file(str(codes_csv), "codes.csv")
    roles = {c["name"]: c["role"] for c in codes_prof["columns"]}
    assert roles["VendorID"] in ("identifier", "dimension")
    assert roles["zipcode"] == "identifier"
    assert roles["latitude"] == "dimension"
    assert roles["total_amount"] == "measure"

    import json
    from app.ai.learning import example_retrieval

    local_path = tmp_path / "external_learned_examples.json"
    local_path.write_text(json.dumps([{
        "example_id": "ext-1",
        "question": "Average duration by job",
        "language": "english",
        "intent": "grouped_distribution",
        "semantic_target": "avg_duration",
        "approval_status": "approved",
        "column_mapping": {"job": "job", "duration": "duration"},
        "sql_query": "SELECT job, AVG(duration) FROM ds_1 GROUP BY job",
    }]), encoding="utf-8")
    monkeypatch.setattr(example_retrieval, "LOCAL_LEARNED_FILE", str(local_path))
    monkeypatch.setattr(example_retrieval.ExampleRetriever, "_cached_examples", None)
    retrieved = example_retrieval.ExampleRetriever.retrieve("Average duration by job", ["age", "job", "duration"])
    assert any(item["example_id"] == "ext-1" for item in retrieved)
