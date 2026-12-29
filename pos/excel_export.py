"""Pure-Python OOXML (.xlsx) workbook builder for Frankie Station Sales Report."""

import io
import re
import zipfile
from xml.sax.saxutils import escape

_ILLEGAL_XML_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _clean_text(value):
    text = '' if value is None else str(value)
    return escape(_ILLEGAL_XML_RE.sub('', text))


def _col_letter(idx_1based):
    result = []
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result.append(chr(65 + rem))
    return ''.join(reversed(result))


def _cell_str(row_idx, col_idx, value, style_idx=4):
    ref = f'{_col_letter(col_idx)}{row_idx}'
    return f'<c r="{ref}" s="{style_idx}" t="inlineStr"><is><t xml:space="preserve">{_clean_text(value)}</t></is></c>'


def _cell_num(row_idx, col_idx, value, style_idx=5):
    ref = f'{_col_letter(col_idx)}{row_idx}'
    num = 0 if value is None else value
    return f'<c r="{ref}" s="{style_idx}"><v>{num}</v></c>'


def _cell_formula(row_idx, col_idx, formula, cached_value, style_idx=8):
    ref = f'{_col_letter(col_idx)}{row_idx}'
    val = 0 if cached_value is None else cached_value
    return f'<c r="{ref}" s="{style_idx}"><f>{escape(formula)}</f><v>{val}</v></c>'


def _header_and_meta_rows(title, meta_text, headers):
    col_count = len(headers)
    sheet_rows = []
    title_cells = [_cell_str(1, 1, title, style_idx=1)] + [_cell_str(1, c, '', style_idx=1) for c in range(2, col_count + 1)]
    sheet_rows.append(f'<row r="1" ht="26" customHeight="1">{"".join(title_cells)}</row>')
    meta_cells = [_cell_str(2, 1, meta_text, style_idx=2)] + [_cell_str(2, c, '', style_idx=2) for c in range(2, col_count + 1)]
    sheet_rows.append(f'<row r="2" ht="18" customHeight="1">{"".join(meta_cells)}</row>')
    sheet_rows.append('<row r="3" ht="8" customHeight="1"/>')
    header_cells = ''.join(_cell_str(4, c_idx, h, style_idx=3) for c_idx, h in enumerate(headers, start=1))
    sheet_rows.append(f'<row r="4" ht="22" customHeight="1">{header_cells}</row>')
    return sheet_rows


def _finalize_xlsx_workbook(sheet_name, col_widths, sheet_rows, last_col_idx):
    last_col = _col_letter(last_col_idx)
    cols_xml = ''.join(
        f'<col min="{idx}" max="{idx}" width="{w}" customWidth="1"/>'
        for idx, w in enumerate(col_widths, start=1)
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="4" topLeftCell="A5" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="18"/>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        '<mergeCells count="2">'
        f'<mergeCell ref="A1:{last_col}1"/>'
        f'<mergeCell ref="A2:{last_col}2"/>'
        '</mergeCells>'
        '</worksheet>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<numFmts count="1">'
        '<numFmt numFmtId="164" formatCode="&quot;₹&quot;#,##0"/>'
        '</numFmts>'
        '<fonts count="5">'
        '<font><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        '<font><b/><sz val="14"/><color rgb="FFEA580C"/><name val="Calibri"/></font>'
        '<font><sz val="10"/><color rgb="FF64748B"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF0F172A"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF7ED"/></patternFill></fill>'
        '</fills>'
        '<borders count="3">'
        '<border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border><left style="thin"><color rgb="FFE2E8F0"/></left><right style="thin"><color rgb="FFE2E8F0"/></right><top style="thin"><color rgb="FFE2E8F0"/></top><bottom style="thin"><color rgb="FFE2E8F0"/></bottom><diagonal/></border>'
        '<border><top style="medium"><color rgb="FFEA580C"/></top><bottom style="double"><color rgb="FFEA580C"/></bottom><left/><right/><diagonal/></border>'
        '</borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="10">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="3" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="1" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>'
        '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>'
        '<xf numFmtId="0" fontId="4" fillId="3" borderId="2" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>'
        '<xf numFmtId="1" fontId="4" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>'
        '<xf numFmtId="164" fontId="4" fillId="3" borderId="2" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>'
        '</cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{_clean_text(sheet_name)}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types_xml)
        zf.writestr('_rels/.rels', rels_xml)
        zf.writestr('xl/workbook.xml', workbook_xml)
        zf.writestr('xl/_rels/workbook.xml.rels', workbook_rels_xml)
        zf.writestr('xl/styles.xml', styles_xml)
        zf.writestr('xl/worksheets/sheet1.xml', sheet_xml)
    return buf.getvalue()


def build_sales_report_xlsx(report_payload):
    """
    Build an Excel (.xlsx) file in memory containing the filtered sales report
    rows and a bold TOTAL SALE summary row at the bottom.
    """
    rows = report_payload.get('rows') or []
    summary = report_payload.get('summary') or {}
    filters = report_payload.get('filters') or {}

    range_label = filters.get('range_label') or 'All Dates'
    search_q = filters.get('q') or 'None'
    generated_at = report_payload.get('generated_at') or ''

    sheet_rows = []

    # Row 1: Report Title
    title_cells = [_cell_str(1, 1, 'Frankie Station — Sales Report', style_idx=1)]
    for c in range(2, 13):
        title_cells.append(_cell_str(1, c, '', style_idx=1))
    sheet_rows.append(f'<row r="1" ht="26" customHeight="1">{"".join(title_cells)}</row>')

    # Row 2: Active Filter Metadata
    meta_text = f'Period: {range_label}   |   Search: {search_q}   |   Generated: {generated_at}'
    meta_cells = [_cell_str(2, 1, meta_text, style_idx=2)]
    for c in range(2, 13):
        meta_cells.append(_cell_str(2, c, '', style_idx=2))
    sheet_rows.append(f'<row r="2" ht="18" customHeight="1">{"".join(meta_cells)}</row>')

    # Row 3: Blank spacer
    sheet_rows.append('<row r="3" ht="8" customHeight="1"/>')

    # Row 4: Table Header
    headers = [
        'Date',
        'Time',
        'Order #',
        'Customer Name',
        'Order Type',
        'Frankie Name',
        'Qty',
        'Price (INR)',
        'Subtotal (INR)',
        'GST 5% (INR)',
        'Total Sale (INR)',
        'Status',
    ]
    header_cells = ''.join(_cell_str(4, c_idx, h, style_idx=3) for c_idx, h in enumerate(headers, start=1))
    sheet_rows.append(f'<row r="4" ht="22" customHeight="1">{header_cells}</row>')

    data_start_row = 5
    cur_row = data_start_row

    for item in rows:
        cells = [
            _cell_str(cur_row, 1, item.get('order_date', ''), style_idx=4),
            _cell_str(cur_row, 2, item.get('time_label', ''), style_idx=4),
            _cell_str(cur_row, 3, f"#{item.get('order_number', '')}", style_idx=4),
            _cell_str(cur_row, 4, item.get('customer_name', ''), style_idx=4),
            _cell_str(cur_row, 5, item.get('order_type', ''), style_idx=4),
            _cell_str(cur_row, 6, item.get('frankie_name', ''), style_idx=4),
            _cell_num(cur_row, 7, item.get('quantity', 0), style_idx=5),
            _cell_num(cur_row, 8, item.get('unit_price', 0), style_idx=6),
            _cell_num(cur_row, 9, item.get('line_subtotal', 0), style_idx=6),
            _cell_num(cur_row, 10, item.get('gst_share', 0), style_idx=6),
            _cell_num(cur_row, 11, item.get('total_sale', 0), style_idx=6),
            _cell_str(cur_row, 12, item.get('status', ''), style_idx=4),
        ]
        sheet_rows.append(f'<row r="{cur_row}" ht="19" customHeight="1">{"".join(cells)}</row>')
        cur_row += 1

    data_end_row = cur_row - 1

    if not rows:
        empty_cells = [_cell_str(cur_row, 1, 'No sales records found for the selected filter.', style_idx=2)]
        for c in range(2, 13):
            empty_cells.append(_cell_str(cur_row, c, '', style_idx=2))
        sheet_rows.append(f'<row r="{cur_row}" ht="20" customHeight="1">{"".join(empty_cells)}</row>')
        cur_row += 1

    # Final TOTAL SALE row at the end of the sheet
    total_row = cur_row
    total_qty = summary.get('total_quantity', 0)
    total_sub = summary.get('total_subtotal', 0)
    total_gst = summary.get('total_gst', 0)
    total_sale = summary.get('total_sale', 0)
    order_count = summary.get('order_count', 0)

    total_cells = [
        _cell_str(total_row, 1, 'TOTAL SALE', style_idx=7),
        _cell_str(total_row, 2, '', style_idx=7),
        _cell_str(total_row, 3, f'{order_count} orders', style_idx=7),
        _cell_str(total_row, 4, '', style_idx=7),
        _cell_str(total_row, 5, '', style_idx=7),
        _cell_str(total_row, 6, f'{len(rows)} items', style_idx=7),
    ]
    if data_end_row >= data_start_row:
        total_cells.extend([
            _cell_formula(total_row, 7, f'SUM(G{data_start_row}:G{data_end_row})', total_qty, style_idx=8),
            _cell_str(total_row, 8, '', style_idx=7),
            _cell_formula(total_row, 9, f'SUM(I{data_start_row}:I{data_end_row})', total_sub, style_idx=9),
            _cell_formula(total_row, 10, f'SUM(J{data_start_row}:J{data_end_row})', total_gst, style_idx=9),
            _cell_formula(total_row, 11, f'SUM(K{data_start_row}:K{data_end_row})', total_sale, style_idx=9),
        ])
    else:
        total_cells.extend([
            _cell_num(total_row, 7, 0, style_idx=8),
            _cell_str(total_row, 8, '', style_idx=7),
            _cell_num(total_row, 9, 0, style_idx=9),
            _cell_num(total_row, 10, 0, style_idx=9),
            _cell_num(total_row, 11, 0, style_idx=9),
        ])
    total_cells.append(_cell_str(total_row, 12, '', style_idx=7))
    sheet_rows.append(f'<row r="{total_row}" ht="23" customHeight="1">{"".join(total_cells)}</row>')

    col_widths = [13, 11, 10, 22, 19, 30, 8, 15, 16, 14, 17, 13]
    return _finalize_xlsx_workbook('Sales Report', col_widths, sheet_rows, 12)


def build_payments_report_xlsx(payments_payload):
    """Build an Excel (.xlsx) workbook detailing who paid via Card, Cash on Delivery, or Online Payments."""
    rows = payments_payload.get('rows') or []
    summary = payments_payload.get('summary') or {}
    filters = payments_payload.get('filters') or {}

    range_label = filters.get('range_label') or 'All Dates'
    method_label = {'all': 'All Methods', 'online': 'Online Payments', 'cod': 'Cash on Delivery', 'card': 'Card'}.get(
        filters.get('method') or 'all', 'All Methods'
    )
    search_q = filters.get('q') or 'None'
    generated_at = payments_payload.get('generated_at') or ''
    meta_text = f'Period: {range_label}   |   Method: {method_label}   |   Search: {search_q}   |   Generated: {generated_at}'
    headers = [
        'Date',
        'Time',
        'Order #',
        'Customer Name',
        'Order Type',
        'Source',
        'Payment Category',
        'Payment Method / App',
        'Items Ordered',
        'Subtotal (INR)',
        'GST 5% (INR)',
        'Amount Paid (INR)',
        'Status',
    ]
    sheet_rows = _header_and_meta_rows('Frankie Station — Payments Report', meta_text, headers)

    data_start_row = 5
    cur_row = data_start_row
    for item in rows:
        cells = [
            _cell_str(cur_row, 1, item.get('order_date', ''), style_idx=4),
            _cell_str(cur_row, 2, item.get('time_label', ''), style_idx=4),
            _cell_str(cur_row, 3, f"#{item.get('order_number', '')}", style_idx=4),
            _cell_str(cur_row, 4, item.get('customer_name', ''), style_idx=4),
            _cell_str(cur_row, 5, item.get('order_type', ''), style_idx=4),
            _cell_str(cur_row, 6, item.get('source', ''), style_idx=4),
            _cell_str(cur_row, 7, item.get('payment_category_label', ''), style_idx=4),
            _cell_str(cur_row, 8, item.get('payment_method', ''), style_idx=4),
            _cell_str(cur_row, 9, item.get('items_summary', ''), style_idx=4),
            _cell_num(cur_row, 10, item.get('subtotal', 0), style_idx=6),
            _cell_num(cur_row, 11, item.get('gst', 0), style_idx=6),
            _cell_num(cur_row, 12, item.get('total', 0), style_idx=6),
            _cell_str(cur_row, 13, item.get('status', ''), style_idx=4),
        ]
        sheet_rows.append(f'<row r="{cur_row}" ht="19" customHeight="1">{"".join(cells)}</row>')
        cur_row += 1

    data_end_row = cur_row - 1
    if not rows:
        empty_cells = [_cell_str(cur_row, 1, 'No payment transactions matched your filter.', style_idx=2)] + [
            _cell_str(cur_row, c, '', style_idx=2) for c in range(2, 14)
        ]
        sheet_rows.append(f'<row r="{cur_row}" ht="20" customHeight="1">{"".join(empty_cells)}</row>')
        cur_row += 1

    total_row = cur_row
    total_cells = [
        _cell_str(total_row, 1, 'TOTAL PAYMENTS', style_idx=7),
        _cell_str(total_row, 2, '', style_idx=7),
        _cell_str(total_row, 3, f"{summary.get('filtered_count', len(rows))} orders", style_idx=7),
        _cell_str(total_row, 4, f"Online ₹{summary.get('online_amount', 0)}", style_idx=7),
        _cell_str(total_row, 5, f"COD ₹{summary.get('cod_amount', 0)}", style_idx=7),
        _cell_str(total_row, 6, f"Card ₹{summary.get('card_amount', 0)}", style_idx=7),
        _cell_str(total_row, 7, '', style_idx=7),
        _cell_str(total_row, 8, '', style_idx=7),
        _cell_str(total_row, 9, '', style_idx=7),
    ]
    if data_end_row >= data_start_row:
        total_cells.extend([
            _cell_formula(total_row, 10, f'SUM(J{data_start_row}:J{data_end_row})', summary.get('filtered_subtotal', 0), style_idx=9),
            _cell_formula(total_row, 11, f'SUM(K{data_start_row}:K{data_end_row})', summary.get('filtered_gst', 0), style_idx=9),
            _cell_formula(total_row, 12, f'SUM(L{data_start_row}:L{data_end_row})', summary.get('filtered_total', 0), style_idx=9),
        ])
    else:
        total_cells.extend([
            _cell_num(total_row, 10, 0, style_idx=9),
            _cell_num(total_row, 11, 0, style_idx=9),
            _cell_num(total_row, 12, 0, style_idx=9),
        ])
    total_cells.append(_cell_str(total_row, 13, '', style_idx=7))
    sheet_rows.append(f'<row r="{total_row}" ht="23" customHeight="1">{"".join(total_cells)}</row>')

    col_widths = [13, 10, 10, 22, 18, 14, 18, 22, 32, 14, 14, 16, 12]
    return _finalize_xlsx_workbook('Payments Report', col_widths, sheet_rows, 13)
