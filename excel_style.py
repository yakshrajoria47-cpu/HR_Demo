import datetime
import os
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.properties import PageSetupProperties

HEADER_COLOR = "1F4E78"
ZEBRA_COLOR = "F2F7FB"
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

def solid(color):
    return PatternFill(start_color=color, end_color=color, fill_type="solid")

def put(ws, values):
    """Append a row. Text starting with '=' is stored as text, never as a formula."""
    ws.append(values)

    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str) and cell.value.startswith("="):
            cell.data_type = "s"

def style_header(cells, color):
    for cell in cells:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = solid(color)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER 

def style_sheet(ws, header_color=HEADER_COLOR, date_columns=()):
    """Header, borders, zebra rows, date format, filters, widths and print setup."""
    if ws.max_row < 1:
        return

    style_header(ws[1], header_color)
    ws.row_dimensions[1].height = 24

    for row in ws.iter_rows(min_row=2):
        zebra = row[0].row % 2 == 1

        for cell in row:
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center", wrap_text=True)

            if zebra:
                cell.fill = solid(ZEBRA_COLOR)

            if cell.column in date_columns:
                cell.number_format = "dd mmm yyyy"
                cell.alignment = Alignment(horizontal="center", vertical="center")

    ws.freeze_panes = "A2"

    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions

    for column in ws.columns:
        longest = max(len(str(c.value)) if c.value is not None else 0 for c in column)
        ws.column_dimensions[column[0].column_letter].width = min(max(longest + 3, 10), 50)

    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.print_title_rows = "1:1"

def color_event_column(ws, column_letter):
    """Blue text for Birthday, green for Work Anniversary (kept as rules, not fixed styles)."""
    last = max(ws.max_row, 2)
    rng = f"{column_letter}2:{column_letter}{last}"

    ws.conditional_formatting.add(
        rng, CellIsRule(operator="equal", formula=['"Birthday"'],
                        font=Font(bold=True, color="1565C0")))
    ws.conditional_formatting.add(
        rng, CellIsRule(operator="equal", formula=['"Work Anniversary"'],
                        font=Font(bold=True, color="2E7D32")))

def add_table_sheet(wb, title, headers, rows, color=HEADER_COLOR,
                    date_columns=(), empty_message=None):
    ws = wb.create_sheet(title)
    ws.append(headers)

    if not rows and empty_message:
        ws.append([empty_message])
        style_header(ws[1], color)
        ws["A2"].font = Font(italic=True, color="595959")
        ws.column_dimensions["A"].width = min(len(empty_message) + 3, 60)
        ws.freeze_panes = "A2"
        return ws

    for row in rows:
        put(ws, row)

    style_sheet(ws, color, date_columns)
    return ws

def save_workbook_safely(wb, path):
    """Save the workbook. If the file is open in Excel, save under a new name instead."""
    try:
        wb.save(path)
        return path

    except PermissionError:
        base, extension = os.path.splitext(path)
        alternative = f"{base}_{datetime.datetime.now():%H%M%S}{extension}"
        wb.save(alternative)
        return alternative 
