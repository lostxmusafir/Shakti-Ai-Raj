from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence


SOURCE_COMMIT = "3fe50c5182735117f5903b6b4731a4af68697cb1"
GITHUB_SKILLS_REPO = "https://github.com/alivirgo/Major-AI-Skills"
GITHUB_SKILLS_COMMIT = "d44b765bbd26400fd4616d428287af24035b87fc"


@dataclass(frozen=True)
class SkillManifest:
    name: str
    description: str
    category: str
    source: str
    source_commit: str
    runtime_capabilities: tuple[str, ...]
    guidance_only_capabilities: tuple[str, ...]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "source": self.source,
            "source_commit": self.source_commit,
            "runtime_capabilities": list(self.runtime_capabilities),
            "guidance_only_capabilities": list(self.guidance_only_capabilities),
        }


MICROSOFT_EXCEL = SkillManifest(
    name="microsoft-excel",
    description="Analyze Excel workbooks and generate safe Excel automation guidance.",
    category="office",
    source="https://github.com/alivirgo/Major-AI-Skills",
    source_commit=SOURCE_COMMIT,
    runtime_capabilities=(
        "workbook_profile",
        "worksheet_profile",
        "formula_inspection",
        "multi_sheet_comparison",
        "duplicate_detection",
        "missing_value_detection",
        "safe_deterministic_analysis",
        "source_row_evidence",
    ),
    guidance_only_capabilities=(
        "office_scripts_generation",
        "power_query_generation",
        "vba_guidance",
        "pivot_table_generation",
        "excel_export",
        "formula_recalculation",
    ),
)

DATA_ANALYSIS_WITH_DUCKDB = SkillManifest(
    name="data-analysis-with-duckdb",
    description="Deterministic analytical query planning and execution with DuckDB over tabular datasets (CSV, Parquet, Excel).",
    category="analytics",
    source="https://mcpmarket.com/tools/skills/data-analysis-with-duckdb",
    source_commit=SOURCE_COMMIT,
    runtime_capabilities=(
        "columnar_sql_analysis",
        "fast_csv_scan",
        "fast_parquet_scan",
        "aggregate_calculation",
        "group_by_analysis",
        "top_n_ranking",
        "multi_file_join",
        "anti_join_reconciliation",
        "window_functions",
        "date_truncation",
        "conditional_aggregation",
        "predicate_pushdown",
    ),
    guidance_only_capabilities=(
        "external_database_federation",
        "arbitrary_sql_execution",
        "custom_udf_execution",
        "runtime_extension_loading",
    ),
)

GITHUB_SKILLS = (
    SkillManifest(
        name="duckdb",
        description="Run embedded OLAP SQL on Parquet/CSV/tabular data locally with bounded memory and thread limits.",
        category="analytics",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("columnar_sql_analysis", "aggregate_calculation", "window_functions"),
        guidance_only_capabilities=("external_database_federation", "arbitrary_sql_execution"),
    ),
    SkillManifest(
        name="polars",
        description="Build Polars expression and DataFrame pipelines for fast local tabular profiling and Excel/CSV ingestion.",
        category="analytics",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("schema_profiling", "deterministic_eda", "fast_csv_scan"),
        guidance_only_capabilities=(),
    ),
    SkillManifest(
        name="ask-ai-to-audit-itself",
        description="Audit generated plans and draft answers for missing constraints, invented filters, and logical errors.",
        category="verification",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("plan_self_audit", "independent_verification"),
        guidance_only_capabilities=(),
    ),
    SkillManifest(
        name="ask-for-tables-over-paragraphs",
        description="Present multi-row breakdowns, rankings, and numeric comparisons in clean markdown tables.",
        category="presentation",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("tabular_presentation",),
        guidance_only_capabilities=(),
    ),
    SkillManifest(
        name="flag-speculative-statements",
        description="Keep verified query outputs strictly separate from unverified assumptions or invented figures.",
        category="verification",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("verified_narrative",),
        guidance_only_capabilities=(),
    ),
    SkillManifest(
        name="keep-sensitive-financials-private",
        description="Protect confidential financial records and enforce unit-scoped authorization during analysis.",
        category="security",
        source=GITHUB_SKILLS_REPO,
        source_commit=GITHUB_SKILLS_COMMIT,
        runtime_capabilities=("tenant_boundary_enforcement",),
        guidance_only_capabilities=(),
    ),
)

NATIVE_SKILLS = (
    SkillManifest("programmatic-eda", "Profile and inspect datasets with the existing deterministic analytics engine.", "analytics", "native", "workspace", ("schema_profiling", "deterministic_eda"), ()),
    SkillManifest("data-quality-audit", "Audit nulls, duplicates, type issues, and malformed inputs.", "analytics", "native", "workspace", ("missing_value_detection", "input_validation"), ()),
    SkillManifest("schema-mapper", "Map natural-language concepts to actual profiled columns.", "analytics", "native", "workspace", ("schema_semantic_mapping",), ()),
    SkillManifest("metric-reconciliation", "Reconcile computed aggregates and source evidence.", "analytics", "native", "workspace", ("independent_verification",), ()),
    SkillManifest("business-metrics-calculator", "Calculate validated business aggregates using DuckDB.", "analytics", "native", "workspace", ("aggregate_calculation",), ()),
    SkillManifest("time-series-analysis", "Build deterministic time-based groupings from actual date columns.", "analytics", "native", "workspace", ("date_grouping",), ()),
    SkillManifest("insight-synthesis", "Explain verified results without inventing values.", "analytics", "native", "workspace", ("verified_narrative",), ()),
)


class SkillRegistry:
    """Manifest and SKILL.md registry used by the runtime orchestrator."""

    _manifests = {
        skill.name: skill
        for skill in (MICROSOFT_EXCEL, DATA_ANALYSIS_WITH_DUCKDB, *GITHUB_SKILLS, *NATIVE_SKILLS)
    }

    @classmethod
    def discover(cls) -> List[SkillManifest]:
        return list(cls._manifests.values())

    @classmethod
    def get(cls, name: str) -> SkillManifest | None:
        return cls._manifests.get(name)

    @classmethod
    def count(cls) -> int:
        return len(cls._manifests)

    @classmethod
    def route(cls, question: str, files_map: Mapping[str, Any]) -> Dict[str, Any]:
        text = (question or "").lower()
        workbook_present = any(
            str(getattr(file, "original_name", "")).lower().endswith((".xlsx", ".xls"))
            or str(getattr(file, "content_type", "")).lower()
            in {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "application/vnd.ms-excel",
            }
            for file in files_map.values()
        )
        excel_terms = (
            "excel", "workbook", "worksheet", "sheet", "formula", "pivot",
            "power query", "office script", "vba", "table", "duplicate",
            "missing value", "blank", "compare", "difference",
        )
        policy_terms = (
            "company policy", "policy kya", "rule book", "rulebook",
            "compliance policy", "leave policy", "what is the policy",
        )
        is_pure_policy = any(p in text for p in policy_terms) and not any(
            term in text for term in (
                "count", "sum", "total", "average", "avg", "revenue", "sales",
                "profit", "calculate", "group", "top", "rank", "dataset", "file"
            )
        )

        selected: List[str] = []
        reasons: List[str] = []

        if workbook_present or any(term in text for term in excel_terms):
            selected.append(MICROSOFT_EXCEL.name)
            if workbook_present:
                reasons.append("an uploaded workbook is in scope")
            if any(term in text for term in excel_terms):
                reasons.append("the question requests an Excel/workbook operation")

        analysis_terms = ("analyze", "count", "sum", "total", "average", "top", "highest", "most", "revenue", "profit", "expense", "data")
        if workbook_present or any(term in text for term in analysis_terms):
            selected.append("programmatic-eda")

        # DuckDB deterministic tabular data analysis skill.
        # Generic analytical vocabulary only - no dataset, industry or provider names,
        # so new datasets route by capability rather than by name matching.
        duckdb_terms = (
            "calculate", "compare", "count", "group", "rank", "filter",
            "aggregate", "reconcile", "trend", "join", "sum", "total",
            "average", "avg", "mean", "median", "min", "max", "top",
            "highest", "lowest", "most", "least", "revenue", "profit",
            "sales", "expense", "amount", "difference", "differences",
            "anti-join", "anti join", "reconciliation", "percentage",
            "ratio", "rate", "breakdown", "distribution", "distinct",
            "customer", "customers", "employee", "employees", "payroll",
            "region-wise", "department-wise", "per",
            "batao", "kitne", "kitni", "kya hai",
            "parquet", "csv", "tabular", "rows", "records", "column",
        )
        has_tabular_files = any(
            str(getattr(file, "original_name", "")).lower().endswith((".csv", ".parquet", ".xlsx", ".xls"))
            for file in files_map.values()
        ) if files_map else False

        if not is_pure_policy and (has_tabular_files or any(term in text for term in duckdb_terms)):
            if MICROSOFT_EXCEL.name in selected:
                # Place after Excel-specific inspector to preserve Excel-first order
                if "programmatic-eda" in selected:
                    idx = selected.index("programmatic-eda") + 1
                    selected.insert(idx, DATA_ANALYSIS_WITH_DUCKDB.name)
                else:
                    selected.append(DATA_ANALYSIS_WITH_DUCKDB.name)
            else:
                # Primary analytical engine for tabular analysis
                selected.insert(0, DATA_ANALYSIS_WITH_DUCKDB.name)
            reasons.append("the task requests deterministic analytical SQL execution on tabular data")

        if any(term in text for term in ("duplicate", "duplicates", "missing", "blank", "null", "quality")):
            selected.append("data-quality-audit")
        if any(term in text for term in ("compare", "difference", "differences", "reconcile", "missing employees", "payroll")):
            selected.extend(["schema-mapper", "metric-reconciliation"])
        if any(term in text for term in ("revenue", "profit", "sales", "expense", "amount", "department-wise", "summary")):
            selected.append("business-metrics-calculator")
        if any(term in text for term in ("month", "trend", "over time", "daily", "weekly", "monthly")):
            selected.append("time-series-analysis")
        if any(term in text for term in ("explain", "insight", "report", "summarize")):
            selected.append("insight-synthesis")

        if DATA_ANALYSIS_WITH_DUCKDB.name in selected:
            selected.extend(["duckdb", "polars", "ask-ai-to-audit-itself", "flag-speculative-statements"])
        if any(term in text for term in ("top", "group", "breakdown", "distribution", "compare", "summary", "wise", "rank", "by ")):
            selected.append("ask-for-tables-over-paragraphs")
        if any(term in text for term in ("finance", "financial", "salary", "payroll", "invoice", "bank", "debit", "credit", "amount", "tax")):
            selected.append("keep-sensitive-financials-private")

        selected = list(dict.fromkeys(selected))

        guidance: List[str] = []
        if MICROSOFT_EXCEL.name in selected:
            guidance.extend(MICROSOFT_EXCEL.guidance_only_capabilities)
        if DATA_ANALYSIS_WITH_DUCKDB.name in selected:
            guidance.extend(DATA_ANALYSIS_WITH_DUCKDB.guidance_only_capabilities)

        return {
            "skills": selected,
            "reasons": reasons,
            "guidance_only": guidance,
        }

    @classmethod
    def get_skill_guidance(cls, skill_names: Sequence[str], max_chars: int = 2400) -> str:
        """Load concise operational directives from shipped SKILL.md playbooks."""
        snippets: List[str] = []
        used = 0
        for name in skill_names:
            path = skill_source_path(name)
            if not path.is_file():
                continue
            raw = path.read_text(encoding="utf-8")
            if raw.startswith("---"):
                parts = raw.split("---", 2)
                if len(parts) == 3:
                    raw = parts[2]
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("```")]
            # Keep concise headings/directives, avoiding ASCII diagrams
            filtered = [ln for ln in lines if not any(box in ln for box in ("┌", "│", "└", "─", "▼"))]
            body = " ".join(filtered)[:450]
            entry = f"[{name}] {body}"
            if used + len(entry) > max_chars:
                break
            snippets.append(entry)
            used += len(entry) + 1
        return "\n".join(snippets)


def skill_source_path(name: str = "microsoft-excel") -> Path:
    return Path(__file__).resolve().parent / name / "SKILL.md"
