from __future__ import annotations

import csv
from io import BytesIO, StringIO
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _safe_csv_cell(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def export_csv(report: dict) -> bytes:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["MedVantage", report["report_label"]])
    writer.writerow(["Period", report["start_date"].isoformat(), "to", report["end_date"].isoformat()])
    writer.writerow([])
    writer.writerow(report["headers"])
    for row in report["rows"]:
        writer.writerow([_safe_csv_cell(value) for value in row])
    return buffer.getvalue().encode("utf-8-sig")


def export_xlsx(report: dict) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = report["report_type"].title()[:31]
    sheet.append(["MedVantage — " + report["report_label"]])
    sheet.append([f"Reporting period: {report['start_date'].isoformat()} to {report['end_date'].isoformat()}"])
    sheet.append([])
    sheet.append(report["headers"])
    for row in report["rows"]:
        safe_row = [("'" + value) if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value for value in row]
        sheet.append(safe_row)

    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A4:{get_column_letter(len(report['headers']))}{max(4, sheet.max_row)}"
    for cell in sheet[1]:
        cell.font = Font(name="Aptos Display", size=15, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17324D")
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(report["headers"])))
    for cell in sheet[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2864DC")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[4].height = 28
    for column_index, column in enumerate(sheet.columns, start=1):
        values = [str(cell.value or "") for cell in list(column)[:200]]
        width = min(max(max((len(value) for value in values), default=10) + 2, 12), 42)
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    for row in sheet.iter_rows(min_row=5):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _pdf_text(value) -> str:
    """Keep ReportLab's built-in Helvetica/WinAnsi text encoding safe for user data."""
    text = str(value if value is not None else "")
    text = text.encode("cp1252", errors="replace").decode("cp1252")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def export_pdf(report: dict) -> bytes:
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4), rightMargin=10 * mm, leftMargin=10 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm, title="MedVantage " + report["report_label"],
        author="MedVantage",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("MVTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=16, leading=20, alignment=TA_LEFT, textColor=colors.HexColor("#17324D"))
    small_style = ParagraphStyle("MVSmall", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#5B6573"))
    cell_style = ParagraphStyle("MVCell", parent=styles["Normal"], fontSize=6.5, leading=8, wordWrap="CJK")
    story = [
        Paragraph("MedVantage — " + report["report_label"], title_style),
        Spacer(1, 3 * mm),
        Paragraph(f"Reporting period: {report['start_date'].isoformat()} to {report['end_date'].isoformat()} · Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}", small_style),
        Spacer(1, 5 * mm),
    ]
    matrix = [[Paragraph(_pdf_text(value), cell_style) for value in report["headers"]]]
    for row in report["rows"]:
        matrix.append([Paragraph(_pdf_text(value), cell_style) for value in row])
    available_width = landscape(A4)[0] - 20 * mm
    col_count = max(1, len(report["headers"]))
    table = Table(matrix, repeatRows=1, colWidths=[available_width / col_count] * col_count, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2864DC")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D8DEE8")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FB")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)
    if report.get("truncated"):
        story.extend([Spacer(1, 3 * mm), Paragraph("Note: The report table is limited to the first 10,000 records. Summary totals are calculated separately from the full reporting period.", small_style)])
    document.build(story)
    return output.getvalue()
