"""
Report Generator: Creates a formatted .xlsx analysis report from SQL analysis results.
Uses openpyxl with professional styling — Arial font, colour-coded severity, charts.
"""
import io
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, GradientFill
)
from openpyxl.chart import BarChart, Reference, PieChart
from openpyxl.chart.series import DataPoint
from openpyxl.utils import get_column_letter


# ── Colour palette ────────────────────────────────────────────────────────────
DARK_BLUE   = "1F3864"
MID_BLUE    = "2E75B6"
LIGHT_BLUE  = "BDD7EE"
RED         = "C00000"
ORANGE      = "E26B0A"
GREEN       = "375623"
LIGHT_GREEN = "E2EFDA"
LIGHT_RED   = "FFDAD6"
LIGHT_ORANGE= "FCE4D6"
GRAY_BG     = "F2F2F2"
WHITE       = "FFFFFF"
BLACK       = "000000"

SEVERITY_COLORS = {
    "Critical": (RED,    LIGHT_RED),
    "Warning":  (ORANGE, LIGHT_ORANGE),
    "Info":     (GREEN,  LIGHT_GREEN),
}


def _thin_border():
    s = Side(style="thin", color="BFBFBF")
    return Border(left=s, right=s, top=s, bottom=s)


def _hdr_font(size=11, bold=True, color=WHITE):
    return Font(name="Arial", size=size, bold=bold, color=color)


def _body_font(size=10, bold=False, color=BLACK):
    return Font(name="Arial", size=size, bold=bold, color=color)


def _fill(hex_color: str):
    return PatternFill("solid", fgColor=hex_color)


def _center():
    return Alignment(horizontal="center", vertical="center", wrap_text=True)


def _left():
    return Alignment(horizontal="left", vertical="top", wrap_text=True)


class ReportGenerator:
    def generate(self, analysis: dict) -> bytes:
        wb = Workbook()
        wb.remove(wb.active)  # remove default sheet

        self._sheet_summary(wb, analysis)
        self._sheet_explanation(wb, analysis)
        self._sheet_optimizer(wb, analysis)
        self._sheet_cost(wb, analysis)
        self._sheet_components(wb, analysis)

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.read()

    # ── Sheet 1: Executive Summary ───────────────────────────────────────────
    def _sheet_summary(self, wb: Workbook, data: dict):
        ws = wb.create_sheet("Summary")
        ws.sheet_view.showGridLines = False

        # Title row
        ws.merge_cells("A1:F1")
        ws["A1"] = "🔍  SQL Analyser — Execution Report"
        ws["A1"].font = Font(name="Arial", size=16, bold=True, color=WHITE)
        ws["A1"].fill = _fill(DARK_BLUE)
        ws["A1"].alignment = _center()
        ws.row_dimensions[1].height = 36

        # Subtitle
        ws.merge_cells("A2:F2")
        ws["A2"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  Dialect: BigQuery Standard SQL"
        ws["A2"].font = Font(name="Arial", size=10, italic=True, color=WHITE)
        ws["A2"].fill = _fill(MID_BLUE)
        ws["A2"].alignment = _center()
        ws.row_dimensions[2].height = 20

        ws.append([])  # spacer row 3

        # KPI headers
        headers = ["Metric", "Value"]
        ws.append(headers)
        for col, h in enumerate(headers, 1):
            cell = ws.cell(row=4, column=col)
            cell.font = _hdr_font()
            cell.fill = _fill(MID_BLUE)
            cell.alignment = _center()
            cell.border = _thin_border()
        ws.row_dimensions[4].height = 22

        explain = data.get("explanation", {})
        cost    = data.get("cost", {})
        optim   = data.get("optimization", {})
        comps   = explain.get("components", {})

        kpis = [
            ("Query Type",           comps.get("query_type", "SELECT")),
            ("Complexity",           explain.get("complexity_label", "—")),
            ("Complexity Score",     str(explain.get("complexity_score", 0))),
            ("Source Tables",        str(len(comps.get("source_tables", [])))),
            ("JOINs Detected",       str(len(comps.get("join_info", [])))),
            ("Subqueries",           str(comps.get("subqueries", 0))),
            ("Aggregations",         ", ".join(comps.get("aggregations", [])) or "None"),
            ("Window Functions",     ", ".join(comps.get("window_functions", [])) or "None"),
            ("Optimisation Issues",  str(optim.get("total_issues", 0))),
            ("  — Critical",         str(optim.get("critical", 0))),
            ("  — Warnings",         str(optim.get("warnings", 0))),
            ("  — Info",             str(optim.get("info", 0))),
            ("Est. Bytes Processed", cost.get("bytes_processed_human", "N/A")),
            ("Est. Query Cost",      cost.get("estimated_cost_display", "N/A")),
        ]

        for i, (label, value) in enumerate(kpis, start=5):
            ws.cell(row=i, column=1, value=label).font   = _body_font(bold=True)
            ws.cell(row=i, column=2, value=value).font   = _body_font()
            ws.cell(row=i, column=1).fill  = _fill(GRAY_BG) if i % 2 == 0 else _fill(WHITE)
            ws.cell(row=i, column=2).fill  = _fill(GRAY_BG) if i % 2 == 0 else _fill(WHITE)
            ws.cell(row=i, column=1).border = _thin_border()
            ws.cell(row=i, column=2).border = _thin_border()
            ws.cell(row=i, column=1).alignment = _left()
            ws.cell(row=i, column=2).alignment = _left()

        # Severity chart data (hidden area used for chart)
        chart_row_start = 5 + len(kpis) + 2
        ws.cell(row=chart_row_start,     column=4, value="Severity")
        ws.cell(row=chart_row_start,     column=5, value="Count")
        ws.cell(row=chart_row_start + 1, column=4, value="Critical")
        ws.cell(row=chart_row_start + 1, column=5, value=optim.get("critical", 0))
        ws.cell(row=chart_row_start + 2, column=4, value="Warning")
        ws.cell(row=chart_row_start + 2, column=5, value=optim.get("warnings", 0))
        ws.cell(row=chart_row_start + 3, column=4, value="Info")
        ws.cell(row=chart_row_start + 3, column=5, value=optim.get("info", 0))

        # Pie chart – issue severity
        pie = PieChart()
        pie.title = "Optimisation Issues by Severity"
        pie.style = 10
        pie.width = 14
        pie.height = 10
        labels = Reference(ws, min_col=4, min_row=chart_row_start + 1, max_row=chart_row_start + 3)
        data_ref = Reference(ws, min_col=5, min_row=chart_row_start, max_row=chart_row_start + 3)
        pie.add_data(data_ref, titles_from_data=True)
        pie.set_categories(labels)
        slice_colors = ["C00000", "E26B0A", "375623"]
        for idx, color in enumerate(slice_colors):
            pt = DataPoint(idx=idx)
            pt.graphicalProperties.solidFill = color
            pie.series[0].dPt.append(pt)
        ws.add_chart(pie, "D5")

        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 32
        ws.column_dimensions["C"].width = 4
        ws.column_dimensions["D"].width = 16
        ws.column_dimensions["E"].width = 12

    # ── Sheet 2: SQL Explanation ─────────────────────────────────────────────
    def _sheet_explanation(self, wb: Workbook, data: dict):
        ws = wb.create_sheet("SQL Explanation")
        ws.sheet_view.showGridLines = False

        self._write_sheet_header(ws, "SQL Explanation", "Plain-English breakdown of your query")

        explain = data.get("explanation", {})
        comps   = explain.get("components", {})

        # Explanation text
        ws.append([])
        row = ws.max_row + 1
        ws.merge_cells(f"A{row}:D{row}")
        ws.cell(row=row, column=1, value="Query Summary").font = _hdr_font(size=11, color=BLACK)
        ws.cell(row=row, column=1).fill = _fill(LIGHT_BLUE)
        ws.cell(row=row, column=1).alignment = _left()
        row += 1

        ws.merge_cells(f"A{row}:D{row}")
        ws.cell(row=row, column=1, value=explain.get("explanation", "")).font = _body_font()
        ws.cell(row=row, column=1).fill = _fill(WHITE)
        ws.cell(row=row, column=1).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        ws.row_dimensions[row].height = 72
        ws.cell(row=row, column=1).border = _thin_border()
        row += 2

        # Detailed breakdown table
        sections = [
            ("Query Type",          comps.get("query_type", "")),
            ("Source Tables",       ", ".join(comps.get("source_tables", []))),
            ("Selected Columns",    "\n".join(comps.get("selected_columns", []))),
            ("SELECT *",            "Yes ⚠️" if comps.get("is_select_star") else "No ✅"),
            ("JOINs",               "\n".join(f"{j['type']} {j['table']}" for j in comps.get("join_info", []))),
            ("WHERE Filters",       "\n".join(comps.get("filter_conditions", []))),
            ("GROUP BY",            ", ".join(comps.get("group_by_cols", []))),
            ("ORDER BY",            ", ".join(comps.get("order_by_cols", []))),
            ("HAVING",              "\n".join(comps.get("having_conditions", []))),
            ("LIMIT",               str(comps.get("limit_value")) if comps.get("limit_value") else "None"),
            ("Subqueries",          str(comps.get("subqueries", 0))),
            ("Aggregations",        ", ".join(comps.get("aggregations", []))),
            ("Window Functions",    ", ".join(comps.get("window_functions", []))),
            ("CTEs",                ", ".join(comps.get("ctes", []))),
        ]

        ws.cell(row=row, column=1, value="Component").font = _hdr_font()
        ws.cell(row=row, column=1).fill = _fill(MID_BLUE)
        ws.cell(row=row, column=1).alignment = _center()
        ws.merge_cells(f"B{row}:D{row}")
        ws.cell(row=row, column=2, value="Detail").font = _hdr_font()
        ws.cell(row=row, column=2).fill = _fill(MID_BLUE)
        ws.cell(row=row, column=2).alignment = _center()
        row += 1

        for i, (label, value) in enumerate(sections):
            bg = GRAY_BG if i % 2 == 0 else WHITE
            c1 = ws.cell(row=row, column=1, value=label)
            c1.font = _body_font(bold=True)
            c1.fill = _fill(bg)
            c1.border = _thin_border()
            c1.alignment = _left()
            ws.merge_cells(f"B{row}:D{row}")
            c2 = ws.cell(row=row, column=2, value=value or "—")
            c2.font = _body_font()
            c2.fill = _fill(bg)
            c2.border = _thin_border()
            c2.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            ws.row_dimensions[row].height = max(15, min(60, value.count("\n") * 14 + 15)) if value else 15
            row += 1

        ws.column_dimensions["A"].width = 22
        ws.column_dimensions["B"].width = 50
        ws.column_dimensions["C"].width = 20
        ws.column_dimensions["D"].width = 20

    # ── Sheet 3: Optimisation Suggestions ───────────────────────────────────
    def _sheet_optimizer(self, wb: Workbook, data: dict):
        ws = wb.create_sheet("Optimisation")
        ws.sheet_view.showGridLines = False

        self._write_sheet_header(ws, "Optimisation Suggestions", "Rule-based BigQuery best-practice analysis")

        optim = data.get("optimization", {})
        suggestions = optim.get("suggestions", [])

        ws.append([])
        row = ws.max_row + 1

        # Score summary row
        ws.merge_cells(f"A{row}:F{row}")
        score_text = (f"Total Issues: {optim.get('total_issues', 0)}  |  "
                      f"🔴 Critical: {optim.get('critical', 0)}  |  "
                      f"🟠 Warnings: {optim.get('warnings', 0)}  |  "
                      f"🟢 Info: {optim.get('info', 0)}")
        ws.cell(row=row, column=1, value=score_text).font = _body_font(bold=True)
        ws.cell(row=row, column=1).fill = _fill(LIGHT_BLUE)
        ws.cell(row=row, column=1).alignment = _center()
        row += 2

        # Column headers
        col_headers = ["#", "Rule ID", "Severity", "Category", "Issue", "Suggestion"]
        col_widths   = [4,   10,        12,         14,         40,      50]
        for ci, (h, w) in enumerate(zip(col_headers, col_widths), 1):
            c = ws.cell(row=row, column=ci, value=h)
            c.font = _hdr_font()
            c.fill = _fill(MID_BLUE)
            c.alignment = _center()
            c.border = _thin_border()
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.row_dimensions[row].height = 20
        row += 1

        if not suggestions:
            ws.merge_cells(f"A{row}:F{row}")
            ws.cell(row=row, column=1, value="✅  No issues detected — query follows BigQuery best practices!").font = _body_font(bold=True, color=GREEN)
            ws.cell(row=row, column=1).alignment = _center()
            return

        for i, s in enumerate(suggestions, 1):
            sev = s.get("severity", "Info")
            fg_color, bg_color = SEVERITY_COLORS.get(sev, (BLACK, WHITE))

            vals = [i, s.get("id"), sev, s.get("category"), s.get("title"), s.get("suggestion")]
            for ci, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=ci, value=val)
                c.font = Font(name="Arial", size=9, bold=(ci == 3), color=fg_color if ci == 3 else BLACK)
                c.fill = _fill(bg_color)
                c.border = _thin_border()
                c.alignment = Alignment(horizontal="center" if ci <= 4 else "left",
                                        vertical="top", wrap_text=True)
            ws.row_dimensions[row].height = 30
            row += 1

        # Optimised SQL
        row += 1
        ws.merge_cells(f"A{row}:F{row}")
        ws.cell(row=row, column=1, value="Suggested Rewritten SQL").font = _hdr_font(size=11, color=BLACK)
        ws.cell(row=row, column=1).fill = _fill(LIGHT_BLUE)
        ws.cell(row=row, column=1).alignment = _left()
        row += 1

        rewritten = optim.get("optimised_sql", "")
        ws.merge_cells(f"A{row}:F{row + 10}")
        c = ws.cell(row=row, column=1, value=rewritten)
        c.font = Font(name="Courier New", size=9, color=BLACK)
        c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        c.border = _thin_border()
        ws.row_dimensions[row].height = 200

    # ── Sheet 4: Cost Estimate ───────────────────────────────────────────────
    def _sheet_cost(self, wb: Workbook, data: dict):
        ws = wb.create_sheet("Cost Estimate")
        ws.sheet_view.showGridLines = False

        self._write_sheet_header(ws, "Cost Estimate", "BigQuery on-demand pricing analysis")

        cost = data.get("cost", {})
        ws.append([])
        row = ws.max_row + 1

        fields = [
            ("Bytes Processed",        cost.get("bytes_processed_human", "N/A")),
            ("Estimated Cost",         cost.get("estimated_cost_display", "N/A")),
            ("Billing Tier",           cost.get("billing_tier", "on-demand")),
            ("Cache Hit",              "Yes" if cost.get("cache_hit") else "No"),
            ("Slots Used",             str(cost.get("slots_used") or "N/A")),
            ("Error",                  cost.get("error") or "None"),
            ("Note",                   cost.get("note", "")),
        ]

        for ci, h in enumerate(["Field", "Value"], 1):
            c = ws.cell(row=row, column=ci, value=h)
            c.font = _hdr_font()
            c.fill = _fill(MID_BLUE)
            c.alignment = _center()
            c.border = _thin_border()
        row += 1

        for i, (label, value) in enumerate(fields):
            bg = GRAY_BG if i % 2 == 0 else WHITE
            c1 = ws.cell(row=row, column=1, value=label)
            c1.font = _body_font(bold=True)
            c1.fill = _fill(bg)
            c1.border = _thin_border()
            c1.alignment = _left()
            c2 = ws.cell(row=row, column=2, value=value)
            c2.font = _body_font()
            c2.fill = _fill(bg)
            c2.border = _thin_border()
            c2.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            ws.row_dimensions[row].height = max(15, len(str(value)) // 60 * 14 + 15)
            row += 1

        # Cost benchmark bar chart
        row += 2
        benchmarks = [
            ("Your Query",  cost.get("bytes_processed", 0) / 1024**3),
            ("100MB",       0.1),
            ("1GB",         1),
            ("10GB",        10),
            ("100GB",       100),
            ("1TB",         1024),
        ]
        ws.cell(row=row, column=1, value="Benchmark").font = _hdr_font(color=BLACK)
        ws.cell(row=row, column=2, value="Size (GB)").font  = _hdr_font(color=BLACK)
        ws.cell(row=row, column=1).fill = _fill(LIGHT_BLUE)
        ws.cell(row=row, column=2).fill = _fill(LIGHT_BLUE)
        row += 1
        bm_start = row
        for label, gb in benchmarks:
            ws.cell(row=row, column=1, value=label).font = _body_font()
            ws.cell(row=row, column=2, value=round(gb, 4)).font = _body_font()
            row += 1

        chart = BarChart()
        chart.type = "col"
        chart.title = "Data Scanned vs Benchmarks (GB)"
        chart.y_axis.title = "GB"
        chart.x_axis.title = "Scenario"
        chart.style = 10
        chart.width = 20
        chart.height = 12
        data_ref   = Reference(ws, min_col=2, min_row=bm_start - 1, max_row=row - 1)
        cats       = Reference(ws, min_col=1, min_row=bm_start,     max_row=row - 1)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats)
        ws.add_chart(chart, "D5")

        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 30

    # ── Sheet 5: Raw Components ──────────────────────────────────────────────
    def _sheet_components(self, wb: Workbook, data: dict):
        ws = wb.create_sheet("Query Components")
        ws.sheet_view.showGridLines = False
        self._write_sheet_header(ws, "Query Components", "Parsed structural elements of the SQL")

        comps = data.get("explanation", {}).get("components", {})
        ws.append([])
        row = ws.max_row + 1

        list_fields = {
            "Source Tables":   comps.get("source_tables", []),
            "Selected Cols":   comps.get("selected_columns", []),
            "WHERE Filters":   comps.get("filter_conditions", []),
            "GROUP BY":        comps.get("group_by_cols", []),
            "ORDER BY":        comps.get("order_by_cols", []),
            "Aggregations":    comps.get("aggregations", []),
            "Window Funcs":    comps.get("window_functions", []),
            "CTEs":            comps.get("ctes", []),
        }

        for section, items in list_fields.items():
            ws.merge_cells(f"A{row}:C{row}")
            ws.cell(row=row, column=1, value=section).font = _hdr_font(color=BLACK)
            ws.cell(row=row, column=1).fill = _fill(LIGHT_BLUE)
            ws.cell(row=row, column=1).alignment = _left()
            row += 1
            if not items:
                ws.cell(row=row, column=1, value="—").font = _body_font(color="888888")
                row += 1
            else:
                for item in items:
                    ws.cell(row=row, column=1, value=item).font = _body_font()
                    ws.cell(row=row, column=1).border = _thin_border()
                    ws.cell(row=row, column=1).alignment = _left()
                    row += 1
            row += 1

        ws.column_dimensions["A"].width = 60
        ws.column_dimensions["B"].width = 20
        ws.column_dimensions["C"].width = 20

    # ── Helpers ──────────────────────────────────────────────────────────────
    def _write_sheet_header(self, ws, title: str, subtitle: str):
        ws.merge_cells("A1:F1")
        ws["A1"] = title
        ws["A1"].font = Font(name="Arial", size=14, bold=True, color=WHITE)
        ws["A1"].fill = _fill(DARK_BLUE)
        ws["A1"].alignment = _center()
        ws.row_dimensions[1].height = 30

        ws.merge_cells("A2:F2")
        ws["A2"] = subtitle
        ws["A2"].font = Font(name="Arial", size=9, italic=True, color=WHITE)
        ws["A2"].fill = _fill(MID_BLUE)
        ws["A2"].alignment = _center()
        ws.row_dimensions[2].height = 18
