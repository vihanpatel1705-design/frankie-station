"""Generate a clean single-page Frankie Station receipt PDF for WhatsApp & POS download."""

from collections import OrderedDict
import hashlib
from io import BytesIO
import json
import os
import sys
import threading

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:  # pragma: no cover - fallback kept for stripped environments
    HAS_PIL = False

_PDF_CACHE = OrderedDict()
_PDF_CACHE_LOCK = threading.Lock()
_PDF_CACHE_MAX = 24


def _cache_key_for_order(order):
    payload = {
        'n': int(order.get('order_number') or 0),
        's': str(order.get('status') or ''),
        't': int(order.get('total') or 0),
        'cn': str(order.get('customer_note') or ''),
        'ot': str(order.get('order_type') or ''),
        'pm': str(order.get('payment_method') or ''),
        'it': [
            (
                it.get('frankie_name'),
                it.get('quantity'),
                it.get('line_total'),
                it.get('spice_level'),
                it.get('custom_note'),
            )
            for it in (order.get('items') or [])
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def prewarm_order_receipt_pdf_async(order):
    """Pre-generate and cache receipt PDF in background right after order creation."""
    if not order or 'test' in sys.argv:
        return
    threading.Thread(target=lambda: render_order_receipt_pdf(order), daemon=True).start()


def _load_font(size, bold=False):
    candidates = (
        [
            'C:/Windows/Fonts/segoeuib.ttf',
            'C:/Windows/Fonts/arialbd.ttf',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
            '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
        ]
        if bold
        else [
            'C:/Windows/Fonts/segoeui.ttf',
            'C:/Windows/Fonts/arial.ttf',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
            '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _supports_rupee(font):
    try:
        return bool(font.getmask('₹').getbbox())
    except Exception:
        return False


def _sanitize_text(text, font):
    val = str(text or '')
    if not _supports_rupee(font):
        val = val.replace('₹', 'Rs. ')
    return val


def _wrap_text(draw, text, font, max_width):
    text = _sanitize_text(text, font).strip()
    if not text:
        return ['']
    words = text.split()
    lines = []
    cur = ''
    for word in words:
        candidate = f'{cur} {word}'.strip()
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur = candidate
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _draw_dashed_line(draw, x1, x2, y, color='#94a3b8', dash=10, gap=6, width=2):
    x = x1
    while x < x2:
        draw.line([(x, y), (min(x + dash, x2), y)], fill=color, width=width)
        x += dash + gap


def _draw_brand_logo(canvas_img, draw, x, y, size=76):
    """Paste the official Frankie Station chef logo PNG, falling back to flame vector if missing."""
    logo_path = os.path.join(os.path.dirname(__file__), 'static', 'pos', 'images', 'frankie-logo.png')
    if os.path.exists(logo_path):
        try:
            with Image.open(logo_path) as raw_logo:
                logo = raw_logo.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
                canvas_img.paste(logo, (int(x), int(y)), logo)
                return
        except Exception:
            pass
    _draw_flame_logo(draw, x, y, size=size)


def _draw_flame_logo(draw, x, y, size=72):
    """Draw the orange rounded square badge with Frankie Station white flame icon."""
    draw.rounded_rectangle([x, y, x + size, y + size], radius=16, fill='#ea580c')
    cx = x + size / 2.0
    cy = y + size / 2.0
    s = size / 24.0
    outer_pts = [
        (cx + (12 - 12) * s, cy + (2 - 12) * s),
        (cx + (14.4 - 12) * s, cy + (6.6 - 12) * s),
        (cx + (16.5 - 12) * s, cy + (9.0 - 12) * s),
        (cx + (17.2 - 12) * s, cy + (13.6 - 12) * s),
        (cx + (15.7 - 12) * s, cy + (17.3 - 12) * s),
        (cx + (12.0 - 12) * s, cy + (19.2 - 12) * s),
        (cx + (8.3 - 12) * s, cy + (17.3 - 12) * s),
        (cx + (6.8 - 12) * s, cy + (13.8 - 12) * s),
        (cx + (8.2 - 12) * s, cy + (9.5 - 12) * s),
        (cx + (11.2 - 12) * s, cy + (5.8 - 12) * s),
    ]
    draw.polygon(outer_pts, fill='#ffffff')
    inner_pts = [
        (cx, cy + (12.6 - 12) * s),
        (cx + (14.3 - 12) * s, cy + (15.3 - 12) * s),
        (cx + (13.7 - 12) * s, cy + (18.2 - 12) * s),
        (cx, cy + (19.1 - 12) * s),
        (cx + (10.3 - 12) * s, cy + (18.2 - 12) * s),
        (cx + (9.7 - 12) * s, cy + (15.3 - 12) * s),
    ]
    draw.polygon(inner_pts, fill='#ea580c')


def _build_minimal_pdf(order):
    """Pure-Python single-page PDF fallback if Pillow is unavailable."""
    order_num = int(order.get('order_number') or 0)
    cust = str(order.get('customer_note') or 'Walk-in Counter Customer').encode('ascii', 'replace').decode('ascii')
    total = int(order.get('total') or 0)
    lines = [
        f'FRANKIE STATION - Order #{order_num} Receipt',
        f'Token #{order_num}',
        f'Customer: {cust}',
        f'Order Type: {order.get("order_type") or "Takeaway / Parcel"}',
        f'Payment: {order.get("payment_method") or "Cash on Delivery"}',
        '--- ITEMS ---',
    ]
    for it in (order.get('items') or []):
        qty = int(it.get('quantity') or 1)
        name = str(it.get('frankie_name') or 'Frankie').encode('ascii', 'replace').decode('ascii')
        lines.append(f'{qty}x {name} - Rs.{int(it.get("line_total") or 0)}')
    lines.extend([
        f'Subtotal: Rs.{int(order.get("subtotal") or 0)}',
        f'GST (5%): Rs.{int(order.get("gst") or 0)}',
        f'Grand Total: Rs.{total}',
    ])
    stream_cmds = ['BT', '/F1 12 Tf', '54 760 Td', '18 TL']
    for idx, line in enumerate(lines):
        escaped = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        stream_cmds.append(f'({escaped}) Tj' if idx == 0 else f'T* ({escaped}) Tj')
    stream_cmds.append('ET')
    stream = '\n'.join(stream_cmds).encode('latin-1', 'replace')

    objs = [
        b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
        b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
        b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n',
        f'4 0 obj << /Length {len(stream)} >>\nstream\n'.encode('ascii') + stream + b'\nendstream\nendobj\n',
        b'5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode('ascii'))
    for off in offsets[1:]:
        out.extend(f'{off:010d} 00000 n \n'.encode('ascii'))
    out.extend(f'trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n'.encode('ascii'))
    return bytes(out)


def render_order_receipt_pdf(order):
    """Render an official single-page Frankie Station receipt PDF matching the POS layout."""
    cache_key = _cache_key_for_order(order)
    with _PDF_CACHE_LOCK:
        cached = _PDF_CACHE.get(cache_key)
        if cached:
            _PDF_CACHE.move_to_end(cache_key)
            return cached

    if not HAS_PIL:
        pdf_out = _build_minimal_pdf(order)
        with _PDF_CACHE_LOCK:
            _PDF_CACHE[cache_key] = pdf_out
            if len(_PDF_CACHE) > _PDF_CACHE_MAX:
                _PDF_CACHE.popitem(last=False)
        return pdf_out

    order_num = int(order.get('order_number') or 0)
    customer_text = (order.get('customer_note') or '').strip() or 'Walk-in Counter Customer'
    order_type = (order.get('order_type') or 'Takeaway / Parcel').strip()
    pay_raw = (order.get('payment_method') or '').strip()
    pay_method = pay_raw if pay_raw and pay_raw != 'Counter POS' else 'Counter Cash'
    date_time = ' • '.join(p for p in [order.get('order_date'), order.get('time_label')] if p)
    items = order.get('items') or []

    f_title = _load_font(28, bold=True)
    f_sub = _load_font(17, bold=False)
    f_brand = _load_font(31, bold=True)
    f_pill = _load_font(18, bold=True)
    f_lbl = _load_font(18, bold=False)
    f_val = _load_font(18, bold=True)
    f_head = _load_font(15, bold=True)
    f_item = _load_font(20, bold=True)
    f_item_sub = _load_font(16, bold=False)
    f_custom_ttl = _load_font(15, bold=True)
    f_grand = _load_font(28, bold=True)
    f_footer = _load_font(16, bold=False)

    w = 920
    pad_outer = 44
    pad_in = 84
    content_w = w - pad_in * 2

    # Measure layout cleanly on a dummy surface first so the single page fits dynamically
    probe = Image.new('RGB', (w, 400), '#ffffff')
    pdraw = ImageDraw.Draw(probe)

    cust_lines = _wrap_text(pdraw, customer_text, f_val, int(content_w * 0.62))
    details_h = 36 + len(cust_lines) * 28 + 34 * (3 if date_time else 2)

    item_blocks = []
    items_total_h = 0
    for it in items:
        qty = int(it.get('quantity') or 1)
        fname = str(it.get('frankie_name') or 'Frankie').strip()
        unit_p = int(it.get('unit_price') or 0)
        line_p = int(it.get('line_total') or 0)
        spice = str(it.get('spice_level') or 'Medium').strip() or 'Medium'
        note = str(it.get('custom_note') or '').strip()
        is_custom = bool(note) or spice != 'Medium'
        extra = f'{spice} • {note}' if note else (spice if spice != 'Medium' else 'Standard (Medium)')
        title_lines = _wrap_text(pdraw, f'{qty}× {fname}', f_item, content_w - 130)
        sub_lines = _wrap_text(pdraw, f'{qty} × ₹{unit_p} • {extra}', f_item_sub, content_w - 130)
        blk_h = len(title_lines) * 28 + len(sub_lines) * 24 + 18
        item_blocks.append((title_lines, sub_lines, f'₹{line_p}', is_custom, blk_h))
        items_total_h += blk_h

    custom_rows = []
    for it in items:
        qty = int(it.get('quantity') or 1)
        fname = str(it.get('frankie_name') or 'Frankie').strip()
        spice = str(it.get('spice_level') or 'Medium').strip() or 'Medium'
        note = str(it.get('custom_note') or '').strip()
        if note or spice != 'Medium':
            txt = f'{spice} • {note}' if note else spice
            custom_rows.extend(_wrap_text(pdraw, f'{qty}× {fname}: {txt}', f_item_sub, content_w - 40))
    if not custom_rows and (order.get('customizations_summary') or '').strip():
        custom_rows.extend(_wrap_text(pdraw, str(order['customizations_summary']), f_item_sub, content_w - 40))

    custom_box_h = (52 + len(custom_rows) * 26 + 22) if custom_rows else 0

    header_block_h = 112
    brand_block_h = 110
    pill_block_h = 62
    items_head_h = 54
    totals_block_h = 220

    card_h = (
        header_block_h
        + brand_block_h
        + pill_block_h
        + details_h
        + 26
        + items_head_h
        + items_total_h
        + (custom_box_h + 24 if custom_box_h else 16)
        + totals_block_h
    )
    h = max(1120, pad_outer * 2 + card_h)

    img = Image.new('RGB', (w, h), '#ffffff')
    draw = ImageDraw.Draw(img)

    # Soft slate outer receipt card matching print design
    draw.rounded_rectangle(
        [pad_outer, pad_outer, w - pad_outer, h - pad_outer],
        radius=20,
        fill='#ffffff',
        outline='#94a3b8',
        width=2,
    )

    y = pad_outer + 34
    draw.text((pad_in, y), _sanitize_text(f'Order #{order_num} Receipt', f_title), fill='#1e293b', font=f_title)
    draw.text((pad_in, y + 36), _sanitize_text('Frankie Station • Official Order Bill', f_sub), fill='#475569', font=f_sub)
    y += 78
    draw.line([(pad_outer, y), (w - pad_outer, y)], fill='#94a3b8', width=2)
    y += 30

    # Centered Logo + Brand copy (positioned comfortably like modal/print)
    brand_text = 'FRANKIE STATION'
    sub_text = _sanitize_text('Pure Veg & Cheese Kitchen • Official Receipt', f_sub)
    tb = draw.textbbox((0, 0), brand_text, font=f_brand)
    sb = draw.textbbox((0, 0), sub_text, font=f_sub)
    text_block_w = max(tb[2] - tb[0], sb[2] - sb[0])
    logo_size = 76
    total_brand_w = logo_size + 18 + text_block_w
    bx = (w - total_brand_w) // 2
    _draw_brand_logo(img, draw, bx, y, size=logo_size)
    draw.text((bx + logo_size + 18, y + 8), brand_text, fill='#1e293b', font=f_brand)
    draw.text((bx + logo_size + 18, y + 46), sub_text, fill='#475569', font=f_sub)
    y += logo_size + 24

    # Centered Token + Order Type pills (no Preparing or Counter POS pills)
    token_label = f'Token #{order_num}'
    type_label = _sanitize_text(order_type, f_pill)
    pb = draw.textbbox((0, 0), token_label, font=f_pill)
    tyb = draw.textbbox((0, 0), type_label, font=f_pill)
    pw = (pb[2] - pb[0]) + 36
    tw = (tyb[2] - tyb[0]) + 32
    ph = 36
    gap_pills = 12
    px = (w - (pw + gap_pills + tw)) // 2
    draw.rounded_rectangle([px, y, px + pw, y + ph], radius=18, fill='#1e293b')
    draw.text((px + 18, y + 6), token_label, fill='#ffffff', font=f_pill)
    tx = px + pw + gap_pills
    draw.rounded_rectangle([tx, y, tx + tw, y + ph], radius=18, fill='#fff7ed', outline='#fdba74', width=2)
    draw.text((tx + 16, y + 6), type_label, fill='#9a3412', font=f_pill)
    y += ph + 24

    # Customer details card
    draw.rounded_rectangle(
        [pad_in, y, w - pad_in, y + details_h],
        radius=14,
        fill='#faf6f0',
        outline='#94a3b8',
        width=2,
    )
    dy = y + 20
    draw.text((pad_in + 20, dy), 'Customer', fill='#475569', font=f_lbl)
    for cl in cust_lines:
        cb = draw.textbbox((0, 0), cl, font=f_val)
        draw.text((w - pad_in - 20 - (cb[2] - cb[0]), dy), cl, fill='#1e293b', font=f_val)
        dy += 28
    for lbl, val in [('Order Type', order_type), ('Payment', pay_method)] + ([('Date & Time', date_time)] if date_time else []):
        val_s = _sanitize_text(val, f_val)
        draw.text((pad_in + 20, dy), lbl, fill='#475569', font=f_lbl)
        vb = draw.textbbox((0, 0), val_s, font=f_val)
        draw.text((w - pad_in - 20 - (vb[2] - vb[0]), dy), val_s, fill='#1e293b', font=f_val)
        dy += 34

    y += details_h + 26
    _draw_dashed_line(draw, pad_in, w - pad_in, y, color='#94a3b8', width=2)
    y += 16
    draw.text((pad_in, y), 'ITEM DETAILS', fill='#475569', font=f_head)
    ab = draw.textbbox((0, 0), 'AMOUNT', font=f_head)
    draw.text((w - pad_in - (ab[2] - ab[0]), y), 'AMOUNT', fill='#475569', font=f_head)
    y += 30
    draw.line([(pad_in, y), (w - pad_in, y)], fill='#cbd5e1', width=2)
    y += 16

    for title_lines, sub_lines, amt_txt, is_custom, _ in item_blocks:
        amt_s = _sanitize_text(amt_txt, f_item)
        amb = draw.textbbox((0, 0), amt_s, font=f_item)
        draw.text((w - pad_in - (amb[2] - amb[0]), y), amt_s, fill='#1e293b', font=f_item)
        for tl in title_lines:
            draw.text((pad_in, y), tl, fill='#1e293b', font=f_item)
            y += 28
        sub_color = '#9a3412' if is_custom else '#475569'
        for sl in sub_lines:
            draw.text((pad_in, y), sl, fill=sub_color, font=f_item_sub)
            y += 24
        y += 16

    if custom_rows:
        y += 4
        _draw_dashed_line(draw, pad_in, w - pad_in, y, color='#94a3b8', width=2)
        y += 18
        draw.rounded_rectangle(
            [pad_in, y, w - pad_in, y + custom_box_h],
            radius=12,
            fill='#fdf6ee',
            outline='#cbd5e1',
            width=2,
        )
        cy_box = y + 16
        draw.text((pad_in + 18, cy_box), 'CUSTOMIZATIONS', fill='#9a3412', font=f_custom_ttl)
        cy_box += 28
        for cr in custom_rows:
            draw.text((pad_in + 18, cy_box), cr, fill='#1e293b', font=f_item_sub)
            cy_box += 26
        y += custom_box_h + 18

    # Anchor totals at the bottom comfortably
    ty = max(y + 10, h - pad_outer - 210)
    draw.line([(pad_in, ty), (w - pad_in, ty)], fill='#94a3b8', width=2)
    ty += 18

    for lbl, val in [('Subtotal', f"₹{int(order.get('subtotal') or 0)}"), ('GST (5%)', f"₹{int(order.get('gst') or 0)}")]:
        val_s = _sanitize_text(val, f_lbl)
        draw.text((pad_in, ty), lbl, fill='#475569', font=f_lbl)
        vb = draw.textbbox((0, 0), val_s, font=f_lbl)
        draw.text((w - pad_in - (vb[2] - vb[0]), ty), val_s, fill='#334155', font=f_lbl)
        ty += 32

    ty += 6
    draw.line([(pad_in, ty), (w - pad_in, ty)], fill='#94a3b8', width=2)
    ty += 18
    gt_s = _sanitize_text(f"₹{int(order.get('total') or 0)}", f_grand)
    draw.text((pad_in, ty), 'Grand Total', fill='#1e293b', font=f_grand)
    gb = draw.textbbox((0, 0), gt_s, font=f_grand)
    draw.text((w - pad_in - (gb[2] - gb[0]), ty), gt_s, fill='#1e293b', font=f_grand)

    ty += 52
    draw.line([(pad_in, ty), (w - pad_in, ty)], fill='#cbd5e1', width=1)
    ty += 14
    footer_txt = _sanitize_text('Thank you for visiting Frankie Station • 100% Pure Veg Kitchen', f_footer)
    fb = draw.textbbox((0, 0), footer_txt, font=f_footer)
    draw.text(((w - (fb[2] - fb[0])) // 2, ty), footer_txt, fill='#475569', font=f_footer)

    buf = BytesIO()
    img.save(buf, format='PDF', resolution=135.0)
    pdf_out = buf.getvalue()
    with _PDF_CACHE_LOCK:
        _PDF_CACHE[cache_key] = pdf_out
        if len(_PDF_CACHE) > _PDF_CACHE_MAX:
            _PDF_CACHE.popitem(last=False)
    return pdf_out
