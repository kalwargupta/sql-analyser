"""
SQL Optimizer: Rule-based optimization suggestions for BigQuery Standard SQL.
"""
import re
from dataclasses import dataclass


@dataclass
class OptimizationRule:
    id: str
    category: str          # "Performance" | "Cost" | "Readability" | "Best Practice"
    severity: str          # "Critical" | "Warning" | "Info"
    title: str
    description: str
    suggestion: str
    docs_url: str = ""


ALL_RULES: list[OptimizationRule] = [
    OptimizationRule(
        id="R001", category="Cost", severity="Critical",
        title="Avoid SELECT *",
        description="SELECT * reads all columns, including those not needed, increasing bytes processed and query cost.",
        suggestion="Replace SELECT * with explicit column names to reduce data scanned.",
        docs_url="https://cloud.google.com/bigquery/docs/best-practices-costs#avoid_select_",
    ),
    OptimizationRule(
        id="R002", category="Performance", severity="Critical",
        title="Missing Partition Filter",
        description="Querying a partitioned table without a filter on the partition column scans the entire table.",
        suggestion="Add a WHERE clause filtering on the partition column (e.g., _PARTITIONTIME, date, or event_date).",
        docs_url="https://cloud.google.com/bigquery/docs/querying-partitioned-tables",
    ),
    OptimizationRule(
        id="R003", category="Performance", severity="Warning",
        title="Subquery Instead of CTE",
        description="Nested subqueries reduce readability and can hinder BigQuery query plan optimisation.",
        suggestion="Refactor correlated or repeated subqueries into WITH clauses (CTEs).",
        docs_url="https://cloud.google.com/bigquery/docs/reference/standard-sql/query-syntax#with_clause",
    ),
    OptimizationRule(
        id="R004", category="Cost", severity="Warning",
        title="Use APPROX_COUNT_DISTINCT Instead of COUNT(DISTINCT)",
        description="COUNT(DISTINCT col) on large tables is expensive. APPROX_COUNT_DISTINCT is ~98% accurate and far cheaper.",
        suggestion="Replace COUNT(DISTINCT col) with APPROX_COUNT_DISTINCT(col) unless exact count is critical.",
        docs_url="https://cloud.google.com/bigquery/docs/reference/standard-sql/approximate_aggregate_functions",
    ),
    OptimizationRule(
        id="R005", category="Performance", severity="Critical",
        title="CROSS JOIN Detected",
        description="CROSS JOINs produce a Cartesian product and can explode data size exponentially.",
        suggestion="Verify the CROSS JOIN is intentional. If joining for lookup, use a filtered JOIN instead.",
        docs_url="https://cloud.google.com/bigquery/docs/best-practices-performance-input",
    ),
    OptimizationRule(
        id="R006", category="Best Practice", severity="Warning",
        title="ORDER BY in Subquery",
        description="ORDER BY inside a subquery is meaningless in BigQuery (result order is non-deterministic) and wastes resources.",
        suggestion="Remove ORDER BY from subqueries. Apply it only at the outermost query level.",
        docs_url="https://cloud.google.com/bigquery/docs/best-practices-performance-compute",
    ),
    OptimizationRule(
        id="R007", category="Cost", severity="Info",
        title="No LIMIT Clause",
        description="Queries without LIMIT during development/exploration scan the full result set, incurring unnecessary costs.",
        suggestion="Add LIMIT during development and exploration (e.g., LIMIT 1000).",
        docs_url="https://cloud.google.com/bigquery/docs/best-practices-costs",
    ),
    OptimizationRule(
        id="R008", category="Performance", severity="Warning",
        title="Using NOT IN with Subquery",
        description="NOT IN with a subquery can be slow and returns unexpected results when NULLs are present.",
        suggestion="Replace NOT IN (SELECT ...) with NOT EXISTS(...) or a LEFT JOIN ... WHERE key IS NULL pattern.",
        docs_url="https://cloud.google.com/bigquery/docs/best-practices-performance-compute",
    ),
    OptimizationRule(
        id="R009", category="Performance", severity="Warning",
        title="Avoid Functions on Filtered Columns",
        description="Wrapping a partition or cluster column in a function (e.g., DATE(ts) = ...) prevents partition pruning.",
        suggestion="Filter on the raw column: use ts >= TIMESTAMP('2024-01-01') instead of DATE(ts) = '2024-01-01'.",
        docs_url="https://cloud.google.com/bigquery/docs/querying-partitioned-tables#filtering_on_partition_column",
    ),
    OptimizationRule(
        id="R010", category="Best Practice", severity="Info",
        title="Use Table Aliases",
        description="Long fully-qualified table names repeated in multi-table queries reduce readability.",
        suggestion="Use short aliases (e.g., FROM `project.dataset.table` AS t) and prefix all columns with the alias.",
        docs_url="",
    ),
    OptimizationRule(
        id="R011", category="Performance", severity="Warning",
        title="JOIN on Non-Clustered / Non-Partitioned Columns",
        description="JOINs on high-cardinality unclustered columns trigger full table scans on both sides.",
        suggestion="Ensure JOIN keys are clustered columns or partition columns to leverage BigQuery pruning.",
        docs_url="https://cloud.google.com/bigquery/docs/clustered-tables",
    ),
    OptimizationRule(
        id="R012", category="Performance", severity="Info",
        title="Consider Materialising Repeated Subqueries",
        description="If the same subquery or CTE is referenced more than once, BigQuery may re-execute it each time.",
        suggestion="Materialise intermediate results in a temporary table or use CREATE TEMP TABLE ... AS SELECT.",
        docs_url="https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_table_statement",
    ),
    OptimizationRule(
        id="R013", category="Cost", severity="Warning",
        title="DISTINCT on Full Result Set",
        description="SELECT DISTINCT on large result sets triggers a shuffle operation across all slots.",
        suggestion="Add filters or GROUP BY before using DISTINCT, or reconsider if DISTINCT is truly required.",
        docs_url="",
    ),
    OptimizationRule(
        id="R014", category="Best Practice", severity="Info",
        title="Use STRUCT / ARRAY for Repeated Data",
        description="Storing repeated 1:N data as separate rows instead of nested STRUCT/ARRAY increases storage and query cost.",
        suggestion="Use nested and repeated fields (STRUCT, ARRAY) for hierarchical data in BigQuery.",
        docs_url="https://cloud.google.com/bigquery/docs/nested-repeated",
    ),
]

RULE_MAP = {r.id: r for r in ALL_RULES}


class SQLOptimizer:
    def optimize(self, sql: str) -> dict:
        upper = sql.upper()
        triggered: list[OptimizationRule] = []

        # R001 – SELECT *
        if re.search(r"\bSELECT\s+\*", upper):
            triggered.append(RULE_MAP["R001"])

        # R002 – Missing partition filter (heuristic: no _PARTITIONTIME / DATE / event_date filter)
        has_partition_filter = any(kw in upper for kw in (
            "_PARTITIONTIME", "_PARTITIONDATE", "DATE_TRUNC", "TIMESTAMP_TRUNC",
            "EVENT_DATE", "CREATED_DATE", "LOAD_DATE", "PARTITION_DATE"
        ))
        if not has_partition_filter and re.search(r"\bFROM\b", upper):
            triggered.append(RULE_MAP["R002"])

        # R003 – Subquery instead of CTE
        subquery_count = len(re.findall(r"\(\s*SELECT\b", sql, re.IGNORECASE))
        if subquery_count > 0 and not sql.upper().strip().startswith("WITH"):
            triggered.append(RULE_MAP["R003"])

        # R004 – COUNT(DISTINCT)
        if re.search(r"\bCOUNT\s*\(\s*DISTINCT\b", upper):
            triggered.append(RULE_MAP["R004"])

        # R005 – CROSS JOIN
        if re.search(r"\bCROSS\s+JOIN\b", upper):
            triggered.append(RULE_MAP["R005"])

        # R006 – ORDER BY in subquery
        if re.search(r"\(\s*SELECT.*?\bORDER\s+BY\b", sql, re.IGNORECASE | re.DOTALL):
            triggered.append(RULE_MAP["R006"])

        # R007 – No LIMIT
        if not re.search(r"\bLIMIT\s+\d+", upper):
            triggered.append(RULE_MAP["R007"])

        # R008 – NOT IN with subquery
        if re.search(r"\bNOT\s+IN\s*\(\s*SELECT\b", upper):
            triggered.append(RULE_MAP["R008"])

        # R009 – Function wrapping on likely partition cols
        partition_func_patterns = [
            r"\bDATE\s*\(.*?(timestamp|_partitiontime|ts|created_at|updated_at)",
            r"\bTIMESTAMP_TRUNC\s*\(",
        ]
        for pat in partition_func_patterns:
            if re.search(pat, sql, re.IGNORECASE):
                triggered.append(RULE_MAP["R009"])
                break

        # R013 – SELECT DISTINCT
        if re.search(r"\bSELECT\s+DISTINCT\b", upper):
            triggered.append(RULE_MAP["R013"])

        # R011 – JOIN hint (if many joins, suggest checking clustering)
        join_count = len(re.findall(r"\bJOIN\b", upper))
        if join_count >= 2:
            triggered.append(RULE_MAP["R011"])

        # R012 – Repeated subquery reference
        if subquery_count >= 2:
            triggered.append(RULE_MAP["R012"])

        # Build optimised SQL suggestion
        rewritten = self._rewrite(sql, triggered)

        return {
            "total_issues": len(triggered),
            "critical": sum(1 for r in triggered if r.severity == "Critical"),
            "warnings": sum(1 for r in triggered if r.severity == "Warning"),
            "info": sum(1 for r in triggered if r.severity == "Info"),
            "suggestions": [self._rule_to_dict(r) for r in triggered],
            "optimised_sql": rewritten,
        }

    def _rewrite(self, sql: str, triggered: list[OptimizationRule]) -> str:
        """Apply safe, non-destructive rewrites."""
        rewritten = sql

        # Replace COUNT(DISTINCT x) with APPROX_COUNT_DISTINCT(x)
        if any(r.id == "R004" for r in triggered):
            rewritten = re.sub(
                r"\bCOUNT\s*\(\s*DISTINCT\s+(\w[\w.]*)\s*\)",
                r"APPROX_COUNT_DISTINCT(\1)",
                rewritten, flags=re.IGNORECASE
            )

        # Wrap in CTE skeleton if subqueries detected and no CTE yet
        if (any(r.id == "R003" for r in triggered)
                and not rewritten.strip().upper().startswith("WITH")):
            rewritten = (
                "-- TODO: Consider refactoring subqueries into CTEs\n"
                "-- WITH my_cte AS (\n"
                "--   <move subquery here>\n"
                "-- )\n"
                + rewritten
            )

        # Remove ORDER BY from subqueries (comment it out)
        def comment_order_in_subquery(m):
            return re.sub(
                r"(\bORDER\s+BY\b[^)]+)",
                r"-- \1 (removed: ORDER BY inside subquery is ignored in BQ)",
                m.group(0), flags=re.IGNORECASE
            )
        if any(r.id == "R006" for r in triggered):
            rewritten = re.sub(
                r"\(\s*SELECT.*?\)",
                comment_order_in_subquery,
                rewritten, flags=re.IGNORECASE | re.DOTALL
            )

        return rewritten

    def _rule_to_dict(self, r: OptimizationRule) -> dict:
        return {
            "id": r.id,
            "category": r.category,
            "severity": r.severity,
            "title": r.title,
            "description": r.description,
            "suggestion": r.suggestion,
            "docs_url": r.docs_url,
        }
