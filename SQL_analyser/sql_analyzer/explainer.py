"""
SQL Explainer: Parses SQL and produces a plain-English breakdown.
Supports BigQuery Standard SQL.
"""
import re
from dataclasses import dataclass, field
from typing import Optional
import sqlparse
from sqlparse.sql import IdentifierList, Identifier, Where, Comparison
from sqlparse.tokens import Keyword, DML, Wildcard, Punctuation


@dataclass
class QueryComponents:
    query_type: str = ""
    source_tables: list[str] = field(default_factory=list)
    selected_columns: list[str] = field(default_factory=list)
    join_info: list[dict] = field(default_factory=list)
    filter_conditions: list[str] = field(default_factory=list)
    group_by_cols: list[str] = field(default_factory=list)
    order_by_cols: list[str] = field(default_factory=list)
    having_conditions: list[str] = field(default_factory=list)
    limit_value: Optional[int] = None
    subqueries: int = 0
    aggregations: list[str] = field(default_factory=list)
    window_functions: list[str] = field(default_factory=list)
    ctes: list[str] = field(default_factory=list)
    is_select_star: bool = False


AGGREGATE_FUNCS = {"COUNT", "SUM", "AVG", "MAX", "MIN", "STDDEV", "VARIANCE",
                   "APPROX_COUNT_DISTINCT", "COUNTIF", "ARRAY_AGG", "STRING_AGG"}
WINDOW_KEYWORDS = {"OVER", "PARTITION BY", "ROW_NUMBER", "RANK", "DENSE_RANK",
                   "LAG", "LEAD", "NTILE", "FIRST_VALUE", "LAST_VALUE"}
JOIN_TYPES = {"JOIN", "INNER JOIN", "LEFT JOIN", "RIGHT JOIN", "FULL JOIN",
              "FULL OUTER JOIN", "LEFT OUTER JOIN", "CROSS JOIN"}


class SQLExplainer:
    def explain(self, sql: str) -> dict:
        cleaned = self._clean_sql(sql)
        components = self._parse(cleaned)
        explanation = self._build_explanation(components)
        return {
            "components": self._components_to_dict(components),
            "explanation": explanation,
            "complexity_score": self._complexity_score(components),
            "complexity_label": self._complexity_label(self._complexity_score(components)),
        }

    # ------------------------------------------------------------------ helpers

    def _clean_sql(self, sql: str) -> str:
        sql = re.sub(r"--[^\n]*", "", sql)
        sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
        return sql.strip().rstrip(";")

    def _parse(self, sql: str) -> QueryComponents:
        c = QueryComponents()
        upper = sql.upper()

        # CTEs
        if upper.startswith("WITH"):
            cte_matches = re.findall(r"(\w+)\s+AS\s*\(", sql, re.IGNORECASE)
            c.ctes = cte_matches

        # Query type
        for qt in ("SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "MERGE"):
            if re.search(rf"\b{qt}\b", upper):
                c.query_type = qt
                break

        # Subqueries
        c.subqueries = len(re.findall(r"\(\s*SELECT\b", sql, re.IGNORECASE))

        # Aggregations
        for fn in AGGREGATE_FUNCS:
            if re.search(rf"\b{fn}\s*\(", sql, re.IGNORECASE):
                c.aggregations.append(fn)

        # Window functions
        if re.search(r"\bOVER\s*\(", sql, re.IGNORECASE):
            for wf in ["ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD",
                       "NTILE", "FIRST_VALUE", "LAST_VALUE", "SUM", "AVG"]:
                if re.search(rf"\b{wf}\s*\(.*?\)\s*OVER", sql, re.IGNORECASE):
                    c.window_functions.append(wf)

        # Parse with sqlparse
        parsed = sqlparse.parse(sql)
        if not parsed:
            return c

        stmt = parsed[0]
        tokens = [t for t in stmt.flatten() if not t.is_whitespace]

        # Tables from FROM/JOIN clauses
        c.source_tables = self._extract_tables(sql)

        # SELECT columns
        c.selected_columns, c.is_select_star = self._extract_select_columns(sql)

        # JOIN info
        c.join_info = self._extract_joins(sql)

        # WHERE conditions
        c.filter_conditions = self._extract_where(sql)

        # GROUP BY
        gb = re.search(r"\bGROUP\s+BY\b(.*?)(?=\bHAVING\b|\bORDER\b|\bLIMIT\b|$)",
                       sql, re.IGNORECASE | re.DOTALL)
        if gb:
            c.group_by_cols = [x.strip() for x in gb.group(1).split(",") if x.strip()]

        # ORDER BY
        ob = re.search(r"\bORDER\s+BY\b(.*?)(?=\bLIMIT\b|$)",
                       sql, re.IGNORECASE | re.DOTALL)
        if ob:
            c.order_by_cols = [x.strip() for x in ob.group(1).split(",") if x.strip()]

        # HAVING
        hav = re.search(r"\bHAVING\b(.*?)(?=\bORDER\b|\bLIMIT\b|$)",
                        sql, re.IGNORECASE | re.DOTALL)
        if hav:
            c.having_conditions = [hav.group(1).strip()]

        # LIMIT
        lim = re.search(r"\bLIMIT\s+(\d+)", sql, re.IGNORECASE)
        if lim:
            c.limit_value = int(lim.group(1))

        return c

    def _extract_tables(self, sql: str) -> list[str]:
        tables = []
        pattern = r"\b(?:FROM|JOIN)\s+([\w.`\[\]\"]+(?:\s+(?:AS\s+)?\w+)?)"
        for m in re.finditer(pattern, sql, re.IGNORECASE):
            raw = m.group(1).split()[0]
            clean = raw.strip("`\"[]")
            if clean.upper() not in ("SELECT", "WITH", "("):
                tables.append(clean)
        return list(dict.fromkeys(tables))  # dedupe, preserve order

    def _extract_select_columns(self, sql: str) -> tuple[list[str], bool]:
        m = re.search(r"\bSELECT\b(.*?)\bFROM\b", sql, re.IGNORECASE | re.DOTALL)
        if not m:
            return [], False
        raw = m.group(1).strip()
        if "*" in raw and not re.search(r"\w+\.\*|\w+\s*\(", raw):
            return ["*"], True
        cols = [c.strip() for c in raw.split(",") if c.strip()]
        return cols[:10], False  # cap at 10 for display

    def _extract_joins(self, sql: str) -> list[dict]:
        joins = []
        pattern = r"\b((?:LEFT|RIGHT|FULL|INNER|CROSS|FULL\s+OUTER|LEFT\s+OUTER|RIGHT\s+OUTER)?\s*JOIN)\s+([\w.`\"]+)(?:\s+(?:AS\s+)?(\w+))?\s*(?:ON\s+([^(JOIN|WHERE|GROUP|ORDER|LIMIT|HAVING)]+))?"
        for m in re.finditer(pattern, sql, re.IGNORECASE | re.DOTALL):
            join_type = " ".join(m.group(1).upper().split())
            table = m.group(2).strip("`\"")
            alias = m.group(3) or ""
            condition = (m.group(4) or "").strip()
            joins.append({"type": join_type, "table": table, "alias": alias, "on": condition[:120]})
        return joins

    def _extract_where(self, sql: str) -> list[str]:
        m = re.search(r"\bWHERE\b(.*?)(?=\bGROUP\b|\bHAVING\b|\bORDER\b|\bLIMIT\b|$)",
                      sql, re.IGNORECASE | re.DOTALL)
        if not m:
            return []
        raw = m.group(1).strip()
        conditions = re.split(r"\bAND\b|\bOR\b", raw, flags=re.IGNORECASE)
        return [c.strip() for c in conditions if c.strip()][:8]

    def _build_explanation(self, c: QueryComponents) -> str:
        lines = []

        # Opening sentence
        if c.query_type == "SELECT":
            if c.ctes:
                lines.append(f"This query uses {len(c.ctes)} CTE(s) ({', '.join(c.ctes)}) to define intermediate result sets before the main query.")
            if c.is_select_star:
                lines.append("The main SELECT retrieves **all columns** (*) from the source.")
            else:
                col_count = len(c.selected_columns)
                lines.append(f"The query selects {col_count} column(s): {', '.join(c.selected_columns[:5])}{'…' if col_count > 5 else ''}.")

        # Source tables
        if c.source_tables:
            tables_str = ", ".join(f"`{t}`" for t in c.source_tables)
            lines.append(f"Data is sourced from {len(c.source_tables)} table(s): {tables_str}.")

        # Joins
        if c.join_info:
            for j in c.join_info:
                on_text = f" on `{j['on']}`" if j["on"] else ""
                lines.append(f"A **{j['type']}** is performed with `{j['table']}`{on_text}.")

        # Filters
        if c.filter_conditions:
            lines.append(f"Results are filtered using {len(c.filter_conditions)} condition(s): {' | '.join(c.filter_conditions[:3])}{'…' if len(c.filter_conditions) > 3 else ''}.")

        # Aggregations
        if c.aggregations:
            lines.append(f"Aggregate functions used: {', '.join(set(c.aggregations))}.")
        if c.group_by_cols:
            lines.append(f"Results are grouped by: {', '.join(c.group_by_cols[:5])}.")
        if c.having_conditions:
            lines.append(f"Groups are filtered by HAVING: {c.having_conditions[0][:80]}.")

        # Window functions
        if c.window_functions:
            lines.append(f"Window/analytic functions detected: {', '.join(set(c.window_functions))} — computed over partitioned sets without collapsing rows.")

        # Subqueries
        if c.subqueries:
            lines.append(f"Contains {c.subqueries} subquery/subqueries — consider refactoring to CTEs for readability and BigQuery performance.")

        # Ordering & limiting
        if c.order_by_cols:
            lines.append(f"Output is ordered by: {', '.join(c.order_by_cols[:3])}.")
        if c.limit_value is not None:
            lines.append(f"Results are capped at **{c.limit_value:,}** rows via LIMIT.")

        return " ".join(lines) if lines else "Could not fully parse query structure."

    def _complexity_score(self, c: QueryComponents) -> int:
        score = 0
        score += len(c.join_info) * 2
        score += len(c.subqueries) * 3
        score += len(c.aggregations)
        score += len(c.window_functions) * 2
        score += len(c.ctes)
        score += len(c.group_by_cols)
        score += 1 if c.is_select_star else 0
        return score

    def _complexity_label(self, score: int) -> str:
        if score <= 3:
            return "Simple"
        elif score <= 8:
            return "Moderate"
        elif score <= 15:
            return "Complex"
        return "Very Complex"

    def _components_to_dict(self, c: QueryComponents) -> dict:
        return {
            "query_type": c.query_type,
            "source_tables": c.source_tables,
            "selected_columns": c.selected_columns,
            "is_select_star": c.is_select_star,
            "join_info": c.join_info,
            "filter_conditions": c.filter_conditions,
            "group_by_cols": c.group_by_cols,
            "order_by_cols": c.order_by_cols,
            "having_conditions": c.having_conditions,
            "limit_value": c.limit_value,
            "subqueries": c.subqueries,
            "aggregations": c.aggregations,
            "window_functions": c.window_functions,
            "ctes": c.ctes,
        }
