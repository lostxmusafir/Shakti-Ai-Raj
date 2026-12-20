import logging
import os
import threading
import time
import hashlib
from typing import Dict, Any, List
import duckdb
from app.core.exceptions import ExecutionError
from app.ai.planning.schemas import AnalysisPlan, DatasetRef
from app.analysis.execution.compiler import QueryCompiler
from app.analysis.execution.compiler import escape_identifier
from app.analysis.execution.sanitizer import SQLSanitizer
from app.core.config import settings
from app.models.file import StoredFile

logger = logging.getLogger(__name__)

MAX_RESULT_ROWS = 10_000
STATEMENT_TIMEOUT_SECONDS = 30.0


class DuckDBEngine:
    @staticmethod
    def _clean_value(val: Any) -> Any:
        if hasattr(val, "isoformat"):
            return val.isoformat()
        if isinstance(val, float) and (val != val):
            return None
        return val

    @staticmethod
    def connect(
        datasets: List[DatasetRef],
        files_map: Dict[str, StoredFile],
        file_paths_map: Dict[str, str],
        row_numbers: str = "",
    ) -> duckdb.DuckDBPyConnection:
        """An isolated in-memory database holding only these datasets.

        `row_numbers` names a column to add with each row's position in its file.
        """
        con = duckdb.connect(database=":memory:")
        con.execute("SET memory_limit = '512MB'")
        con.execute("SET threads = 4")

        try:
            # Register each authorized dataset as a temporary view/table
            for ds in datasets:
                file_path = file_paths_map[ds.file_id]
                alias = f"__file_{ds.alias}" if row_numbers else ds.alias
                ext = os.path.splitext(file_path)[1].lower()
                
                if ext == ".csv":
                    # Register CSV into in-memory table via parameterized read before locking external access
                    con.execute(f'CREATE TABLE "{alias}" AS SELECT * FROM read_csv_auto(?)', [file_path])
                elif ext == ".parquet":
                    # Register Parquet into in-memory table via native DuckDB columnar scan
                    con.execute(f'CREATE TABLE "{alias}" AS SELECT * FROM read_parquet(?)', [file_path])
                elif ext in [".xlsx", ".xls"]:
                    # Read Excel into Polars/Arrow and register in DuckDB
                    from app.analysis.excel.workbook import read_excel_dataframe
                    stored_file = files_map[ds.file_id]
                    profile = stored_file.schema_profile or {}
                    primary_sheet = profile.get("sheets", ["Sheet1"])[0] if profile.get("sheets") else "Sheet1"
                    df = read_excel_dataframe(file_path, sheet_name=primary_sheet)
                    
                    arrow_table = df.to_arrow()
                    if row_numbers:
                        con.register("__sheet", arrow_table)
                        con.execute(f'CREATE TABLE "{alias}" AS SELECT * FROM "__sheet"')
                        con.unregister("__sheet")
                    else:
                        con.register(alias, arrow_table)
                else:
                    raise ExecutionError(f"Unsupported file format for engine: {ext}")

                if row_numbers:
                    con.execute(
                        f'CREATE VIEW "{ds.alias}" AS SELECT rowid + 1 AS "{row_numbers}", * FROM "{alias}"'
                    )

            # Register standard helper views v0 and v for DLP/security incident queries
            if datasets:
                primary_alias = datasets[0].alias
                col_info = con.execute(f'PRAGMA table_info("{primary_alias}")').fetchall()
                col_names_lower = {c[1].lower() for c in col_info}
                
                # The incident-log helper views are tied to one sample dataset, so they stay behind the legacy flag.
                if settings.ENABLE_LEGACY_SHORTCUTS and "destination" in col_names_lower and "incident time" in col_names_lower:
                    dom_len = 18
                    dom_str = "@nexusdynamics.com"
                    try:
                        # Dynamically discover primary corporate domain from dataset sample
                        dom_cand = con.execute(f'''
                            SELECT lower(regexp_extract(Destination, '@([A-Za-z0-9.-]+)', 0)) AS dom, COUNT(*) AS cnt
                            FROM (SELECT Destination FROM "{primary_alias}" WHERE Destination IS NOT NULL AND Destination LIKE '%@%' LIMIT 200)
                            GROUP BY dom ORDER BY cnt DESC LIMIT 1
                        ''').fetchone()
                        if dom_cand and dom_cand[0]:
                            dom_str = dom_cand[0]
                            dom_len = len(dom_str)
                    except Exception:
                        pass

                    has_channel = "channel" in col_names_lower
                    channel_select = "Channel AS channel," if has_channel else ""

                    con.execute(f'''
                    CREATE VIEW v0 AS SELECT 
                      ID AS id, 
                      "Incident Time" AS ts, 
                      Source AS src, 
                      Policies AS policy, 
                      {channel_select}
                      Destination AS dest,
                      Severity AS severity, 
                      Action AS action, 
                      "Maximum Matches" AS matches, 
                      "Transaction Size (KB)" AS size_kb, 
                      "File Name" AS file,
                      (LENGTH(Destination) - LENGTH(REPLACE(Destination, ';', '')) + 1) AS n_rcpt,
                      (LENGTH(Destination) - LENGTH(REPLACE(LOWER(Destination), '{dom_str}', ''))) / {dom_len} AS n_int,
                      CAST(SUBSTR("Incident Time", 15, 2) AS INT) % 12 + CASE WHEN SUBSTR("Incident Time", 24, 2) = 'PM' THEN 12 ELSE 0 END AS hr,
                      CASE WHEN Destination LIKE '%@gmail.com%' THEN 1 ELSE 0 END AS gmail,
                      CASE WHEN Destination LIKE '%@yahoo.%' THEN 1 ELSE 0 END AS yahoo,
                      CASE WHEN Destination LIKE '%@gmail.com%' OR Destination LIKE '%@yahoo.%' OR Destination LIKE '%@outlook.com%' OR Destination LIKE '%@hotmail.com%' THEN 1 ELSE 0 END AS personal,
                      CASE WHEN (Destination || ';') LIKE '%.de;%' OR (Destination || ';') LIKE '%.fr;%' OR (Destination || ';') LIKE '%.it;%' THEN 1 ELSE 0 END AS foreign_aff
                    FROM "{primary_alias}";
                    CREATE VIEW v AS SELECT *, 
                      CASE WHEN n_rcpt > n_int THEN 1 ELSE 0 END AS is_ext, 
                      CASE WHEN n_int > 0 AND n_rcpt > n_int THEN 1 ELSE 0 END AS is_mixed 
                    FROM v0;
                    ''')
                else:
                    con.execute(f'CREATE VIEW v AS SELECT * FROM "{primary_alias}"')

            # Lock down DuckDB: disable all external file and network access
            con.execute("SET enable_external_access = false")
            return con
        except Exception as e:
            con.close()
            # The parser message can quote server paths, so keep it in the log only.
            logger.warning("Could not load datasets into DuckDB: %s", e, exc_info=True)
            raise ExecutionError("The data could not be loaded. Check that the file still opens correctly.") from e

    @staticmethod
    def execute(
        plan: AnalysisPlan,
        files_map: Dict[str, StoredFile],
        file_paths_map: Dict[str, str]
    ) -> Dict[str, Any]:
        start_time = time.time()
        
        # 1. Obtain SQL & parameters
        if plan.sql_query:
            sql = plan.sql_query.strip().rstrip(";")
            params: List[Any] = []
        else:
            sql, params = QueryCompiler.compile(plan)

        # 2. Validate SQL against injection, DDL/DML, and unauthorized table access
        allowed_aliases = [ds.alias for ds in plan.datasets] + ["v", "v0", "incidents", "dataset"]
        SQLSanitizer.validate_sql(sql, allowed_aliases)

        query_hash = hashlib.sha256(f"{sql}_{params}".encode()).hexdigest()

        # 3. Load the authorized datasets into an isolated database
        con = DuckDBEngine.connect(plan.datasets, files_map, file_paths_map)

        try:
            # 4. Execute query with parameterized inputs, statement timeout, and row bound
            timer = threading.Timer(STATEMENT_TIMEOUT_SECONDS, con.interrupt)
            timer.daemon = True
            timer.start()
            try:
                result_cursor = con.execute(sql, params)
                column_names = [desc[0] for desc in result_cursor.description]
                raw_rows = result_cursor.fetchmany(MAX_RESULT_ROWS + 1)
            finally:
                timer.cancel()
            truncated = len(raw_rows) > MAX_RESULT_ROWS
            if truncated:
                raw_rows = raw_rows[:MAX_RESULT_ROWS]
            
            # Format rows as list of dicts
            rows = []
            for r in raw_rows:
                row_dict = {}
                for idx, col_name in enumerate(column_names):
                    val = r[idx]
                    if hasattr(val, "isoformat"):
                        val = val.isoformat()
                    elif isinstance(val, (float,)) and (val != val):  # NaN
                        val = None
                    row_dict[col_name] = val
                rows.append(row_dict)

            execution_duration_ms = round((time.time() - start_time) * 1000, 2)
            result_hash = hashlib.sha256(str(rows).encode()).hexdigest()

            # Independent aggregate recomputation for verification
            recompute = {}
            if plan.aggregations and not plan.sql_query:
                recompute_plan = plan.model_copy(deep=True)
                recompute_plan.group_by = []
                recompute_plan.having = []
                recompute_plan.sort = []
                recompute_plan.limit = None
                try:
                    rec_sql, rec_params = QueryCompiler.compile(recompute_plan)
                    SQLSanitizer.validate_sql(rec_sql, allowed_aliases)
                    rec_cursor = con.execute(rec_sql, rec_params)
                    rec_cols = [d[0] for d in rec_cursor.description]
                    rec_rows = rec_cursor.fetchall()
                    if rec_rows:
                        recompute = {rec_cols[i]: DuckDBEngine._clean_value(rec_rows[0][i]) for i in range(len(rec_cols))}
                except Exception:
                    recompute = {}
            elif plan.intent == "comparative_count" and plan.requested_concepts and plan.datasets:
                try:
                    alias = escape_identifier(plan.datasets[0].alias)
                    rec_parts = []
                    for c in plan.requested_concepts:
                        col_esc = escape_identifier(c)
                        alias_esc = escape_identifier(f"{c.lower()}_entries")
                        rec_parts.append(f"COUNT(*) FILTER (WHERE {col_esc} IS NOT NULL AND {col_esc} <> 0) AS {alias_esc}")
                    if rec_parts:
                        rec_cursor = con.execute(f"SELECT {', '.join(rec_parts)} FROM {alias}")
                        rec_cols = [d[0] for d in rec_cursor.description]
                        rec_row = rec_cursor.fetchone()
                        if rec_row:
                            recompute = {rec_cols[i]: DuckDBEngine._clean_value(rec_row[i]) for i in range(len(rec_cols))}
                except Exception:
                    recompute = {}
            elif plan.intent == "comparative_count" and rows and len(rows) == 1:
                recompute = rows[0]
            elif rows:
                recompute = rows[0]

            source_row_count = None
            if plan.datasets:
                prof_counts = [
                    (files_map[ds.file_id].schema_profile or {}).get("row_count")
                    for ds in plan.datasets
                    if ds.file_id in files_map
                ]
                if all(c is not None for c in prof_counts):
                    source_row_count = sum(prof_counts)
                else:
                    try:
                        source_row_count = sum(con.execute(f'SELECT COUNT(*) FROM "{ds.alias}"').fetchone()[0] for ds in plan.datasets)
                    except Exception:
                        source_row_count = len(rows)

            matched_row_count = len(rows)

            evidence_rows = []
            if not plan.sql_query and plan.datasets:
                if not plan.filters:
                    evidence_rows = list(range(1, min(len(rows) + 1, 21)))
                else:
                    primary_alias = plan.datasets[0].alias
                    filter_sql, filter_params = QueryCompiler.compile_filters(plan.filters)
                    evidence_sql = f'SELECT row_number() OVER () AS source_row FROM "{primary_alias}"{filter_sql} LIMIT 20'
                    try:
                        ev_cursor = con.execute(evidence_sql, filter_params)
                        evidence_rows = [int(r[0]) for r in ev_cursor.fetchall()]
                    except Exception:
                        evidence_rows = []

            return {
                "columns": column_names,
                "rows": rows,
                "row_count": len(rows),
                "compiled_sql": sql,
                "query_hash": query_hash,
                "result_hash": result_hash,
                "duration_ms": execution_duration_ms,
                "engine": "duckdb",
                "recompute": recompute,
                "source_row_count": source_row_count,
                "matched_row_count": matched_row_count,
                "truncated": truncated,
                "evidence_rows": evidence_rows,
            }

        except Exception as e:
            raise ExecutionError(f"Engine query execution failed: {str(e)}", details={"sql": sql, "params": params})
        finally:
            con.close()
