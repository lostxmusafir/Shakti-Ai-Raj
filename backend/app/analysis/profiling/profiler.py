import csv
import os
import re
import logging
from typing import Dict, Any, List
import polars as pl
from app.analysis.excel.workbook import ExcelWorkbookService, read_excel_dataframe
from app.analysis.profiling.family_discovery import RowFamilyDiscovery

logger = logging.getLogger(__name__)

class DataProfiler:
    @staticmethod
    def profile_file(file_path: str, filename: str) -> Dict[str, Any]:
        ext = os.path.splitext(filename)[1].lower()
        if ext == ".csv":
            return DataProfiler._profile_csv(file_path)
        elif ext in [".xlsx", ".xls"]:
            return DataProfiler._profile_excel(file_path)
        elif ext == ".parquet":
            return DataProfiler._profile_parquet(file_path)
        else:
            raise ValueError(f"Unsupported file format for profiling: {ext}")

    @staticmethod
    def _profile_parquet(file_path: str) -> Dict[str, Any]:
        df = pl.read_parquet(file_path)
        return DataProfiler._extract_profile_from_df(df, sheet_names=["Sheet1"])

    @staticmethod
    def _profile_csv(file_path: str) -> Dict[str, Any]:
        # Read using Polars with automatic delimiter detection for ; / \t / | CSVs
        df = pl.read_csv(file_path, infer_schema_length=10000, ignore_errors=True)
        if df.width == 1 and df.columns:
            header = df.columns[0]
            separator = None
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    sample = f.read(4096)
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                separator = dialect.delimiter
            except Exception:
                for cand in (";", "\t", "|"):
                    if cand in header:
                        separator = cand
                        break
            if separator and separator != ",":
                df = pl.read_csv(file_path, separator=separator, infer_schema_length=10000, ignore_errors=True)
        # DuckDB names a blank header "column<position>" when it loads the file, so the profile
        # must use that same name or questions about the column would not find it. A blank first
        # column is a saved row index, which the profile leaves out on purpose.
        blank = {name: f"column{index}" for index, name in enumerate(df.columns) if index > 0 and not name.strip()}
        if blank:
            df = df.rename({name: new for name, new in blank.items()})
        return DataProfiler._extract_profile_from_df(df, sheet_names=["Sheet1"])

    @staticmethod
    def _profile_excel(file_path: str) -> Dict[str, Any]:
        workbook_meta = ExcelWorkbookService.profile(file_path)
        sheet_names = workbook_meta["sheets"]

        # Read first/primary sheet via Polars + openpyxl (no fastexcel/pandas required)
        primary_sheet = sheet_names[0] if sheet_names else "Sheet1"
        df = read_excel_dataframe(file_path, sheet_name=primary_sheet)

        profile = DataProfiler._extract_profile_from_df(df, sheet_names=sheet_names)
        profile["sheet_profiles"] = workbook_meta["sheet_profiles"]
        profile["formula_count"] = workbook_meta["formula_count"]
        profile["workbook_type"] = workbook_meta["workbook_type"]
        return profile

    # End in "date" or "time" without naming a moment.
    _NOT_DATES = {"candidate", "mandate", "update", "overtime", "downtime", "uptime", "lifetime", "runtime", "parttime", "fulltime"}

    @classmethod
    def _is_date_column(cls, col_name: str, inferred_type: str, sample_values: List[str]) -> bool:
        """Decide from whole words in the name and the values, so "sentiment" or "overtime_hours" is not a date."""
        samples = [str(value).strip() for value in sample_values if str(value).strip()]
        if inferred_type == "string" and samples and all(re.match(r"\d{4}-\d{2}-\d{2}(?:[ T]|$)", item) for item in samples):
            return True
        words = re.findall(r"[a-z]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(col_name)).lower())
        named = any(word.endswith(("date", "time", "timestamp")) and word not in cls._NOT_DATES for word in words) or (
            len(words) > 1 and words[-1] == "at"
        )
        if not named:
            return False
        if inferred_type == "float":
            return False  # a duration such as "response_time" in hours
        if inferred_type == "integer":
            # Epoch seconds, or dates and years written as numbers; small integers are durations.
            return bool(samples) and all(item.lstrip("-").isdigit() and int(item) >= 10_000_000 for item in samples)
        return True

    @staticmethod
    def _classify_column_role(
        col_name: str,
        inferred_type: str,
        row_count: int,
        unique_count: int,
        null_count: int,
        zero_count: int,
        non_zero_count: int,
        sample_values: List[str]
    ) -> str:
        name_lower = col_name.strip().lower()

        # 1. Timestamp
        if inferred_type == "datetime":
            return "timestamp"
        if DataProfiler._is_date_column(col_name, inferred_type, sample_values):
            return "timestamp"

        # 2. Flag
        if inferred_type == "boolean":
            return "flag"
        if unique_count <= 2 and (name_lower.startswith("is_") or name_lower.startswith("has_")):
            return "flag"

        # 3. Identifier & geographic/postal codes (not summable measures)
        id_suffixes = ("_id", " id", "id", "_key", " key", "_code", " code", "_no", " no", "number")
        postal_names = {"zip", "zipcode", "zip_code", "zip code", "postal", "postal_code", "postal code", "fips"}
        is_id_name = any(name_lower.endswith(sfx) or name_lower == sfx for sfx in id_suffixes)
        if name_lower in postal_names or (
            is_id_name
            and inferred_type != "float" and row_count > 0 and (unique_count / row_count > 0.4 or unique_count >= 100)
        ):
            return "identifier"
        if is_id_name and inferred_type != "float":
            return "dimension"

        coord_names = {"lat", "lon", "long", "latitude", "longitude", "year"}
        if name_lower in coord_names:
            return "dimension"

        # 4. Status & low-cardinality categorical type codes
        if (
            name_lower in {"status", "action", "severity", "state", "stage", "action_status", "channel"}
            or (1 < unique_count <= 20 and any(kw in name_lower for kw in ["status", "action", "severity", "stage", "channel", "priority", "_type", "_tier", "_grade", "_level", "_flag"]))
        ):
            return "status"

        # 5. Text
        if inferred_type == "string" and (
            any(len(str(s)) > 80 for s in sample_values)
            or name_lower in {"description", "policies", "policy", "notes", "comment", "file name", "file_name", "message", "query"}
        ):
            return "text"

        # 6. Numeric Measures vs Sparse Measures
        if inferred_type in ["integer", "float"]:
            # If zero or null indicates absent event (e.g. debit/credit entries, refund, discounts)
            if row_count > 0 and (null_count > 0 or zero_count > 0) and non_zero_count > 0:
                return "sparse_measure"
            return "measure"

        # 7. Dimension (categorical grouping field)
        if inferred_type == "string":
            return "dimension"

        return "dimension"

    @staticmethod
    def _extract_profile_from_df(df: pl.DataFrame, sheet_names: List[str]) -> Dict[str, Any]:
        row_count = df.height
        columns_profile = []

        for col_name in df.columns:
            if not str(col_name).strip():
                continue
            series = df[col_name]
            null_count = int(series.null_count())
            unique_count = int(series.n_unique())
            dtype_str = str(series.dtype).lower()

            # Map polars type to clean simplified type
            if "int" in dtype_str:
                inferred = "integer"
            elif "float" in dtype_str:
                inferred = "float"
            elif "bool" in dtype_str:
                inferred = "boolean"
            elif "date" in dtype_str or "time" in dtype_str:
                inferred = "datetime"
            else:
                inferred = "string"

            # Get up to 5 non-null sample values
            samples = series.drop_nulls().head(5).to_list()
            # Clean samples for json serialization
            clean_samples = [str(s) for s in samples]

            zero_count = 0
            non_zero_count = 0
            if inferred in ["integer", "float"] and row_count > 0:
                try:
                    zero_count = int((series == 0).sum())
                    non_zero_count = int(((series != 0) & series.is_not_null()).sum())
                except Exception:
                    zero_count = 0
                    non_zero_count = max(0, row_count - null_count)

            role = DataProfiler._classify_column_role(
                col_name=col_name,
                inferred_type=inferred,
                row_count=row_count,
                unique_count=unique_count,
                null_count=null_count,
                zero_count=zero_count,
                non_zero_count=non_zero_count,
                sample_values=clean_samples,
            )

            col_meta: Dict[str, Any] = {
                "name": col_name,
                "inferred_type": inferred,
                "role": role,
                "null_count": null_count,
                "unique_count": unique_count,
                "distinct_count": unique_count,
                "zero_count": zero_count,
                "non_zero_count": non_zero_count,
                "sample_values": clean_samples,
            }

            if role == "timestamp":
                # Lets a question about "2025" be recognised as covering the whole file.
                moments = [str(v)[:10] for v in (series.drop_nulls().min(), series.drop_nulls().max())]
                if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", moment) for moment in moments):
                    col_meta["earliest"], col_meta["latest"] = moments

            if inferred == "string" and 1 < unique_count <= 100:
                try:
                    top_values = series.value_counts(sort=True).head(20).to_dicts()
                    col_meta["top_values"] = {
                        str(item[col_name]): int(item["count"])
                        for item in top_values
                    }
                except Exception:
                    col_meta["top_values"] = {}

            if inferred == "string":
                domain_counts: Dict[str, int] = {}
                for value in series.drop_nulls().to_list():
                    for domain in re.findall(r"@([A-Za-z0-9.-]+)", str(value).lower()):
                        domain_counts[domain] = domain_counts.get(domain, 0) + 1
                if domain_counts:
                    col_meta["domain_counts"] = dict(
                        sorted(domain_counts.items(), key=lambda item: item[1], reverse=True)[:20]
                    )

            if inferred in ["integer", "float"] and row_count > 0:
                try:
                    col_meta["min"] = float(series.min()) if series.min() is not None else None
                    col_meta["max"] = float(series.max()) if series.max() is not None else None
                    col_meta["mean"] = round(float(series.mean()), 2) if series.mean() is not None else None
                except Exception:
                    pass

            columns_profile.append(col_meta)

        family_res = RowFamilyDiscovery.discover(df)

        return {
            "sheets": sheet_names,
            "row_count": row_count,
            "column_count": len(df.columns),
            "columns": columns_profile,
            "is_mixed": family_res.get("is_mixed", False),
            "discriminator_column": family_res.get("discriminator_column"),
            "primary_domain": family_res.get("primary_domain"),
            "record_families": family_res.get("families", []),
        }
