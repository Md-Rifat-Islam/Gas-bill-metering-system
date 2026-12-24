"""
Building Excel export: one sheet, one row per unit, holding every column
collected at unit import plus that unit's bill for ONE month (the month of
the bills passed in; the view passes the building's latest billed month).

Bill figures are the SAVED values, never re-computed by spreadsheet
formulas. The previous formula version added the whole due amount on top of
the charges and treated Kg as m3. Only the totals row uses formulas.

The file holds personal data (mobile, email, NID): staff use only.
"""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FONT_NAME = 'Arial'
HEADER_FILL = PatternFill('solid', start_color='1F4E78', end_color='1F4E78')
BILL_HEADER_FILL = PatternFill('solid', start_color='375623', end_color='375623')
TOTAL_FILL = PatternFill('solid', start_color='D9E1F2', end_color='D9E1F2')
THIN = Side(style='thin', color='B7B7B7')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

MONEY = '#,##0.00'
READING = '#,##0.000'
KG = '#,##0.0000'
PERCENT = '0.00'


def _allottee(unit, field):
    return getattr(getattr(unit, 'allottee', None), field, '') or ''


def _meter(unit, field, default=''):
    meter = getattr(unit, 'meter', None)
    value = getattr(meter, field, None)
    return default if value is None else value


def _number(value):
    return None if value is None else float(value)


# (header, width, number format, value). Same order as the bulk import template.
UNIT_COLUMNS = [
    ('Floor No.', 9, None, lambda u: u.floor_no),
    ('Unit No.', 10, None, lambda u: u.unit_no),
    ('Mobile Number', 15, None, lambda u: u.mobile_number or ''),
    ('Allottee Name', 24, None, lambda u: _allottee(u, 'name')),
    ('Allottee Email', 24, None, lambda u: _allottee(u, 'email')),
    ('Allottee NID', 18, None, lambda u: _allottee(u, 'nid')),
    ('Meter No.', 16, None, lambda u: _meter(u, 'meter_no')),
    ('Initial Reading', 13, READING, lambda u: _number(_meter(u, 'initial_reading', None))),
    ('Meter Type', 13, None, lambda u: _meter(u, 'meter_type')),
    ('Barcode', 18, None, lambda u: _meter(u, 'barcode')),
    ('Package Name', 20, None, lambda u: u.package.name if u.package else ''),
    ('Status', 10, None, lambda u: u.status),
]

# (header, width, number format, bill attribute, has a total)
BILL_COLUMNS = [
    ('Bill No.', 15, None, 'bill_number', False),
    ('Previous Reading', 13, READING, 'previous_reading', False),
    ('Current Reading', 13, READING, 'current_reading', False),
    ('Usage (m³)', 11, READING, 'total_usage_m3', True),
    ('Usage (Kg)', 11, KG, 'total_usage_kg', True),
    ('Unit Price', 11, MONEY, 'unit_price', False),
    ('Base Amount', 13, MONEY, 'base_amount', True),
    ('Service Charge', 12, MONEY, 'service_charge', True),
    ('Service Charge (%)', 11, PERCENT, 'percentage_rate', False),
    ('Service % Amount', 12, MONEY, 'percentage_amount', True),
    ('bKash Fee (%)', 10, PERCENT, 'bkash_fee_rate', False),
    ('bKash Fee', 11, MONEY, 'bkash_fee_amount', True),
    ('Extra Charge', 11, MONEY, 'extra_charge', True),
    ('Discount', 11, MONEY, 'discount', True),
    ('Late Fee', 11, MONEY, 'late_fee', True),
    ('Total Amount', 14, MONEY, 'total_amount', True),
    ('Paid', 13, MONEY, 'paid_amount', True),
    ('Due', 13, MONEY, 'due_amount', True),
    ('Bill Status', 11, None, 'status', False),
]


def _write(ws, row, col, value, num_fmt=None, bold=False, fill=None):
    cell = ws.cell(row=row, column=col, value=value)
    # Keep typed text as text: a name starting with "=" must not become a formula.
    if isinstance(value, str) and not (bold and value.startswith('=SUM(')):
        cell.data_type = 's'
    cell.font = Font(name=FONT_NAME, size=10, bold=bold)
    cell.border = BORDER
    if num_fmt:
        cell.number_format = num_fmt
    if fill:
        cell.fill = fill
    return cell


def generate_building_workbook(building, bills) -> Workbook:
    from apps.units.models import Unit

    units = list(
        Unit.objects.filter(building=building)
        .select_related('allottee', 'meter', 'package')
        .order_by('floor_no', 'unit_no')
    )
    bill_by_unit = {bill.unit_id: bill for bill in bills}
    month = bills[0].billing_month.strftime('%B %Y') if bills else 'No bills yet'

    wb = Workbook()
    ws = wb.active
    ws.title = 'Building Summary'

    project = building.project.name if building.project else ''
    ws['A1'] = f'{project} / {building.name}'
    ws['A1'].font = Font(name=FONT_NAME, size=13, bold=True)
    ws['A2'] = f'Billing month: {month}  |  Units: {len(units)}  |  Billed: {len(bill_by_unit)}'
    ws['A2'].font = Font(name=FONT_NAME, size=10, bold=True)

    header_row, first_row = 4, 5
    headers = [(c[0], c[1], HEADER_FILL) for c in UNIT_COLUMNS]
    headers += [(c[0], c[1], BILL_HEADER_FILL) for c in BILL_COLUMNS]
    for col, (title, width, fill) in enumerate(headers, start=1):
        cell = _write(ws, header_row, col, title, fill=fill)
        cell.font = Font(name=FONT_NAME, size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[header_row].height = 30

    offset = len(UNIT_COLUMNS)
    for row, unit in enumerate(units, start=first_row):
        for col, (_title, _width, fmt, get) in enumerate(UNIT_COLUMNS, start=1):
            _write(ws, row, col, get(unit), fmt)
        bill = bill_by_unit.get(unit.id)
        for col, (_title, _width, fmt, attr, _total) in enumerate(BILL_COLUMNS, start=offset + 1):
            value = getattr(bill, attr) if bill else None
            _write(ws, row, col, _number(value) if fmt else value, fmt)

    if units:
        last_row = first_row + len(units) - 1
        total_row = last_row + 1
        for col in range(1, len(headers) + 1):
            _write(ws, total_row, col, None, bold=True, fill=TOTAL_FILL)
        ws.cell(row=total_row, column=1, value='Total')
        for col, (_title, _width, fmt, _attr, total) in enumerate(BILL_COLUMNS, start=offset + 1):
            if total:
                letter = get_column_letter(col)
                _write(ws, total_row, col, f'=SUM({letter}{first_row}:{letter}{last_row})',
                       fmt, bold=True, fill=TOTAL_FILL)
        ws.auto_filter.ref = f'A{header_row}:{get_column_letter(len(headers))}{last_row}'

    ws.freeze_panes = 'C5'   # keeps headers, floor and unit visible
    return wb