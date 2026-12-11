from datetime import datetime
from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


PDF_LABELS = {'processing': '委外加工单', 'spray': '管材喷塑计划'}
FONT_DIR = Path(__file__).resolve().parent.parent / 'procurement' / 'fonts'
pdfmetrics.registerFont(TTFont('OutsourcingText', str(FONT_DIR / 'NotoSansSC-Regular.ttf')))
pdfmetrics.registerFont(TTFont('OutsourcingTitle', str(FONT_DIR / 'NotoSerifSC-Bold.ttf')))
TEXT = ParagraphStyle('OutsourcingText', fontName='OutsourcingText', fontSize=9, leading=12, wordWrap='CJK')
CENTER = ParagraphStyle('OutsourcingCenter', parent=TEXT, alignment=TA_CENTER)
TITLE = ParagraphStyle('OutsourcingTitle', parent=CENTER, fontName='OutsourcingTitle', fontSize=18, leading=24)
SPRAY_COLUMNS = (66, 75, 60.75, 51.75, 53.25, 57, 62.25, 68.25)
SPRAY_REMARK = ParagraphStyle('SprayRemark', parent=TEXT, leftIndent=3)
CONTENT_WIDTH = A4[0] - 42 * mm
DETAIL_WIDTHS = [15.15] * 6 + [9.1]
SHANGHAI = ZoneInfo('Asia/Shanghai')


def _text(value):
    return (str(value).strip() if value is not None else '') or '—'


def _timestamp(value):
    if not value:
        return '—'
    stamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    return stamp.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')


def _paragraph(value, style=TEXT):
    return Paragraph(escape(_text(value)).replace('\n', '<br/>'), style)


def _cells(row, style=TEXT):
    return [_paragraph(value, style) if value != '' else '' for value in row]


def _table(rows, widths, *, repeat=0, commands=(), grid=True):
    table = LongTable(
        [_cells(row) for row in rows],
        colWidths=[CONTENT_WIDTH * width / 100 for width in widths], repeatRows=repeat,
        hAlign='LEFT', splitInRow=1, minRowHeights=[6.5 * mm] * len(rows),
    )
    borders = [('GRID', (0, 0), (-1, -1), .75, colors.black)] if grid else []
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), mm), ('RIGHTPADDING', (0, 0), (-1, -1), mm),
        ('TOPPADDING', (0, 0), (-1, -1), .6 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), .6 * mm),
        *borders, *commands,
    ]))
    return table


def _detail_table(title, headings, rows):
    empty = [('SPAN', (0, 2), (-1, 2))] if not rows else []
    return _table(
        [[title, *([''] * 6)], headings, *(rows or [['暂无明细', *([''] * 6)]])],
        DETAIL_WIDTHS, repeat=2, commands=[('SPAN', (0, 0), (-1, 0)), *empty],
    )


def _printed_part_name(line, order):
    due = line.get('expected_return_date')
    if due and due != order['expected_return_date']:
        return f"{line['part_name']}\n预计回货 {due}"
    return line['part_name']


def _tube_processing_rows(order):
    number = order['task_order_number']
    quantity = order['quantity']
    plans = [[
        '是' if order['status'] == 'COMPLETED' else '否', number, order['item_number'] or order['product_number'],
        order['product_name'], order['planned_quantity'], order['color'], order['specification'],
    ]]
    materials = []
    for line in order['lines']:
        specification = _text(line['specification'])
        if order['category'] != 'cutting' and line['cutting_length_mm'] not in (None, ''):
            specification += f" × {line['cutting_length_mm']}mm"
        materials.append([
            number, _printed_part_name(line, order), line['pieces_per_product'], quantity, line['quantity'],
            line['unit'] if order['part_flow'] else order['output_unit'], specification,
            line['raw_color'], line['material'],
        ])
    materials.extend([
        number, row['name'], row['unit_consumption'], quantity, row['quantity'], row['unit'],
        row['specification'], row['color'], row['material'],
    ] for row in order['materials'])
    return plans, materials


def _regular_processing_rows(order):
    number = order['sales_order_number']
    complete = '是' if order['status'] == 'COMPLETED' else '否'
    plans, materials = [], []
    for row in order['products']:
        product = row['product']
        plans.append([
            complete, number, product.get('item_number') or product.get('product_number'), product.get('product_name'),
            row['planned_quantity'], product.get('color_name'), product.get('specification'),
        ])
        for item in row['processing_items']:
            for allocation in item['allocations']:
                materials.extend([
                    number, entry['name'], entry['unit_consumption'], row['order_quantity'],
                    entry['planned_issue_quantity'], entry['unit'], entry['specification'], entry['color'], entry['material'],
                ] for entry in allocation['materials'])
    return plans, materials


def _powder_print_lines(order):
    groups = {}
    for member in order['print_products']:
        for row in member['lines']:
            stock_key = row.get('powder_stock_key')
            key = (stock_key, row['factory_id'], row.get('expected_return_date'), row.get('price_unit'),
                   Decimal(row['unit_price']) if row.get('unit_price') else None,
                   Decimal(row['unit_area_sqm']) if row.get('price_unit') == 'SQUARE_METER' and row.get('unit_area_sqm') else None) if stock_key else (member['id'], row['id'])
            groups.setdefault(key, []).append((member, row))
    for entries in groups.values():
        member, line = entries[0]
        products = {item['id']: Decimal(str(item['quantity'])) for item, _ in entries}
        total = sum(int(Decimal(str(row['quantity']))) for _, row in entries)
        consumption = {row.get('pieces_per_product') for _, row in entries}
        part = _printed_part_name(line, order)
        if not line.get('powder_stock_key'):
            part = ' · '.join(filter(None, [member['product_name'], member['color'], part]))
        dimensions = line.get('powder_specification') or line['tube_diameter'] or line['specification']
        if line.get('thickness'):
            dimensions = f"{dimensions} / 壁厚 {line['thickness']} mm"
        yield line, part, dimensions, next(iter(consumption)) if len(consumption) == 1 and len(products) == len(entries) else '—', format(sum(products.values()).normalize(), 'f'), total


def _group_powder(order):
    return order.get('print_products') and order.get('source_kind') in {'METAL', 'PUBLIC_SEMI', 'RAW_PIPE'} and any(
        line.get('powder_stock_key') for member in order['print_products'] for line in member['lines'])


def _processing_story(order, *, tube):
    created = _timestamp(order['created_at'])
    order_number = order['order_number']
    if tube:
        powder = _group_powder(order)
        task = order['task_number']
        author, craft, delivery = order['created_by_name'], order['craft_name'], order['expected_return_date']
        factories = dict.fromkeys(row['factory_name'] for row in [*order['lines'], *order['materials']] if row['factory_name'])
        if order.get('print_products'):
            plans, materials = [], []
            for member in order['print_products']:
                member_plans, member_materials = _tube_processing_rows(member)
                plans.extend(member_plans)
                for row in member_materials:
                    row[1] = ' · '.join(filter(None, [member['product_name'], member['color'], row[1]]))
                materials.extend(member_materials[len(member['lines']):] if powder else member_materials)
                factories.update(dict.fromkeys(line['factory_name'] for line in member['lines'] if line['factory_name']))
            if powder:
                materials[:0] = [[order['task_order_number'], part, consumption, quantity, total, '支',
                    f"{dimensions} / 长 {line['cutting_length_mm']} mm", line['spray_color'], line['material']]
                    for line, part, dimensions, consumption, quantity, total in _powder_print_lines(order)]
        else:
            plans, materials = _tube_processing_rows(order)
    else:
        task = order['production_task_number']
        author, craft, delivery = order['created_by']['name'], order['craft']['name'], order['delivery_date']
        factories = order['factory_names']
        plans, materials = _regular_processing_rows(order)
    story = [
        _paragraph(PDF_LABELS['processing'], TITLE), Spacer(1, 3.5 * mm),
        _table([
            [f'生产任务单号：{_text(task)}', f'提交人：{_text(author)}'],
            [f'提交时间：{created}', f"更新时间：{_timestamp(order['updated_at'])}"],
        ], [45.5, 54.5], grid=False),
        _table([
            ['委外加工单编号', '委外工艺'], [order_number, craft],
            ['委外加工厂', '制单人'], ['、'.join(factories) or '—', author],
            ['承包人', '制单日期'], ['', created[:10]], ['交货日期', ''], [delivery, ''],
        ], [45.5, 54.5], commands=[('SPAN', (0, 6), (1, 6)), ('SPAN', (0, 7), (1, 7))]),
        Spacer(1, 2 * mm),
        _detail_table('主计划明细', ['外发是否完成', '订单号', '货号', '产品名称', '排产数量', '颜色', '规格'], plans),
        Spacer(1, 2 * mm),
        _detail_table('材料明细', ['订单号', '品名', '单个用量', '订单量', '需外发数量', '单位', '规格'],
                      [row[:7] for row in materials]),
    ]
    if materials:
        story.append(_table([['颜色', '材质'], *[row[7:] for row in materials]], DETAIL_WIDTHS[:2], repeat=1))
    return story


def _spray_table(rows, widths, *, heights, repeat=0, commands=()):
    table = LongTable(rows, colWidths=widths, minRowHeights=heights, repeatRows=repeat,
                      hAlign='LEFT', splitInRow=1)
    table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        *commands,
    ]))
    return table


def _spray_story(order):
    members = order.get('print_products') or [order]
    if _group_powder(order):
        rows = [[line['factory_name'], part, dimensions, line['cutting_length_mm'], consumption,
                 quantity, total, line['spray_color']] for line, part, dimensions, consumption, quantity, total in _powder_print_lines(order)]
    else:
        rows = []
        for member in members:
            for row in member['lines']:
                part = _printed_part_name(row, member)
                if order.get('print_products'):
                    part = ' · '.join(filter(None, [member['product_name'], member['color'], part]))
                rows.append([row['factory_name'], part, row['tube_diameter'] or row['specification'], row['cutting_length_mm'],
                    row['pieces_per_product'], member['quantity'], row['quantity'], row['spray_color']])
    commands = [('SPAN', (2, 0), (3, 0)), ('SPAN', (3, -1), (4, -1)), ('SPAN', (5, -1), (7, -1))]
    if not rows:
        rows = [['暂无明细', '', '', '', '', '', '', '']]
        commands.append(('SPAN', (0, 1), (-1, 1)))
    dispatch = order['actual_dispatch_date'] or order['planned_dispatch_date']
    product_names = '、'.join(dict.fromkeys(_text(member['product_name']) for member in members))
    number = ' '.join(_text(order['task_order_number']).splitlines())
    title = f'{number}单 嗨趣休闲用品有限公司喷塑计划'
    meta = [['产品名称：', product_names, '回厂时间：', order['expected_return_date']],
            ['来厂拉货时间：', dispatch, '', '']]
    header = _cells(['加工厂', '部件名称', '材料规格', '', '单耗量', '订单数量', '总支数'], CENTER)
    header.append(_paragraph('喷塑颜色'))
    footer = _cells(['制表人：', order['created_by_name'], '日期：', _timestamp(order['created_at']), '',
                     '喷塑回来请注明单号，否则一律拒收。仓库电话：15284640047张', '', ''])
    grid = [header, *[_cells(row, CENTER) for row in rows], footer]
    width = sum(SPRAY_COLUMNS)
    title_size = min(TITLE.fontSize, (width - 6) / pdfmetrics.stringWidth(title, TITLE.fontName, 1))
    return [
        _spray_table([[title]], [width], heights=[50.8], commands=[
            ('FONT', (0, 0), (-1, -1), TITLE.fontName, title_size, 25.4), ('ALIGN', (0, 0), (-1, -1), 'CENTER')]),
        Spacer(1, 19),
        _spray_table([_cells(row) for row in meta],
                     [75, 126.75, 51.75, width - 253.5], heights=[18, 18]),
        Spacer(1, 8.34),
        _spray_table(grid, SPRAY_COLUMNS, heights=[18] * (len(grid) - 1) + [36], repeat=1,
                     commands=[('GRID', (0, 0), (-1, -1), .5, colors.black), *commands]),
        Spacer(1, 39), _paragraph(f"备注：{order['remark']}", SPRAY_REMARK),
    ]


def build_outsourcing_pdf(order, *, kind, tube):
    output = BytesIO()
    spray = kind == 'spray'
    side = (A4[0] - sum(SPRAY_COLUMNS)) / 2 if spray else 21 * mm
    # SimpleDocTemplate adds six points of frame padding on each side.
    document = SimpleDocTemplate(output, pagesize=A4, title=f"{order['order_number']} {PDF_LABELS[kind]}",
        leftMargin=side - 6, rightMargin=side - 6, topMargin=(56.2 if spray else 28 * mm) - 6,
        bottomMargin=(45 if spray else 20 * mm) - 6, subject=(order.get('task_number') or '') if spray else '')
    document.build(_spray_story(order) if spray else _processing_story(order, tube=tube))
    output.seek(0)
    return output
