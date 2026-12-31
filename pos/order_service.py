"""Shared atomic order, cancellation, and menu serialization services for POS & Customer APIs."""

import uuid

from django.db import transaction
from django.utils import timezone

from .models import (
    FrankieVariety,
    Ingredient,
    Order,
    OrderItem,
    StationMeta,
    StockLog,
    calc_can_make,
    format_num,
    round_half_up,
)
from .seed import build_deduction_text

IMAGE_SLUG_BY_NAME = {
    'Classic Veg Aloo Frankie': 'classic-veg-aloo.jpg',
    'Schezwan Paneer Frankie': 'schezwan-paneer.jpg',
    'Cheese Mayo Veg Frankie': 'cheese-mayo-veg.jpg',
    'Tandoori Aloo Tikki Frankie': 'tandoori-aloo-tikki.jpg',
    'Classic Chesse Overload Frankie': 'cheese-overload.jpg',
    'Franki Station Special': 'station-special.jpg',
    'Classic Veg Frankie': 'classic-veg.jpg',
}

DEFAULT_DESCRIPTIONS = {
    'Classic Veg Aloo Frankie': 'Butter-toasted roti filled with spiced potato masala, crunchy cabbage & onions, tangy mint chutney & eggless garlic mayo.',
    'Schezwan Paneer Frankie': 'Soft malai paneer cubes tossed in fiery Schezwan sauce with crisp shredded veggies, fresh mint chutney & toasted butter wrap.',
    'Cheese Mayo Veg Frankie': 'Creamy eggless garlic mayo and melted grated cheese layered generously over spiced aloo masala and crunchy slaw.',
    'Tandoori Aloo Tikki Frankie': 'Smoky aloo tikki masala paired with spicy Schezwan kick, cooling mint coriander chutney, creamy mayo & toasted wrap.',
    'Classic Chesse Overload Frankie': 'Pure melted cheese heaven wrapped with crunchy cabbage, red onions and our signature tangy street-style masala.',
    'Franki Station Special': 'Our #1 bestseller! Grilled malai paneer cubes + loaded melted cheese, crunchy slaw and extra signature Frankie masala.',
    'Classic Veg Frankie': 'Traditional Mumbai-style potato masala roll seasoned with signature Frankie spice mix and rich salted butter.',
}

BESTSELLER_NAMES = {'Classic Veg Aloo Frankie', 'Schezwan Paneer Frankie', 'Franki Station Special'}


class OrderActionError(Exception):
    """Domain error with explicit code and HTTP status for order mutations."""

    def __init__(self, message, code='bad_request', status_code=400, order=None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.order = order


def now_time_label():
    return timezone.localtime().strftime('%I:%M %p').lstrip('0').lower()


def get_or_create_meta(for_update=False):
    if for_update:
        meta = StationMeta.objects.select_for_update().filter(pk=1).first()
    else:
        meta = StationMeta.objects.filter(pk=1).first()
    if not meta:
        meta, _ = StationMeta.objects.get_or_create(pk=1)
        if for_update:
            meta = StationMeta.objects.select_for_update().get(pk=1)
    if not meta.sync_epoch:
        meta.sync_epoch = uuid.uuid4().hex[:12]
        meta.save(update_fields=['sync_epoch'])
    return meta


def image_name_for_variety(name, category):
    if name in IMAGE_SLUG_BY_NAME:
        return IMAGE_SLUG_BY_NAME[name]
    if category == 'Special':
        return 'station-special.jpg'
    if category == 'Paneer & Cheese':
        return 'schezwan-paneer.jpg'
    return 'classic-veg-aloo.jpg'


def serialize_customer_menu():
    """Build live customer menu payload directly from POS varieties & BOM stock."""
    meta = get_or_create_meta(for_update=False)
    varieties_qs = list(
        FrankieVariety.objects.prefetch_related('recipe_items__ingredient')
        .all()
        .order_by('display_order', 'id')
    )
    max_order = Order.objects.order_by('-order_number').values_list('order_number', flat=True).first() or 100
    next_num = max(meta.next_order_number, max_order + 1)
    preparing_cnt = Order.objects.filter(status='Preparing').count()

    items = []
    for v in varieties_qs:
        recipes = list(v.recipe_items.all().order_by('display_order', 'id'))
        caps = [
            calc_can_make(r.ingredient.current_stock, r.quantity)
            for r in recipes
            if r.quantity > 0
        ]
        can_make = min(caps) if caps else 0
        ings_summary = ' • '.join(r.ingredient.name for r in recipes) or 'Freshly prepared with kitchen specials'
        raw_url = (v.image_url or '').strip()
        if not raw_url and v.image_file:
            try:
                raw_url = v.image_file.url
            except ValueError:
                raw_url = ''
        img_slug = image_name_for_variety(v.name, v.category)
        low_ing = 'cheese' if v.category == 'Paneer & Cheese' else 'veg'
        spice_tag = 'Spicy' if 'schezwan' in v.name.lower() or 'tandoori' in v.name.lower() else ('Mild' if low_ing == 'cheese' else 'Medium')
        items.append({
            'id': v.id,
            'name': v.name,
            'category': v.category,
            'description': DEFAULT_DESCRIPTIONS.get(
                v.name,
                'Freshly rolled vegetarian Frankie wrap grilled with salted butter and signature spices.',
            ),
            'ingredients_text': ings_summary,
            'selling_price': int(v.selling_price),
            'image_name': img_slug,
            'image_url': raw_url if raw_url.startswith(('http://', 'https://')) else '',
            'available_qty': can_make,
            'is_bestseller': v.name in BESTSELLER_NAMES,
            'prep_minutes': 12 if v.category == 'Special' else (10 if v.category == 'Paneer & Cheese' else 8),
            'spice_tag': spice_tag,
        })

    return {
        'mode': 'pos_live',
        'kitchen_status': 'Kitchen Open • 10–15 min prep',
        'kitchen_open': True,
        'preparing_count': preparing_cnt,
        'next_order_number': next_num,
        'station_epoch': meta.sync_epoch,
        'items': items,
    }


def format_item_customization(spice_level='Medium', custom_note=''):
    """Return human-readable customization summary for a single Frankie line item."""
    spice = str(spice_level or 'Medium').strip() or 'Medium'
    note = str(custom_note or '').strip()
    return f'{spice} • {note}' if note else spice


def format_order_customizations_summary(items):
    """Build concise order-level customization text across all customized line items."""
    parts = []
    for it in items or []:
        spice = str(it.get('spice_level') or 'Medium').strip() or 'Medium'
        note = str(it.get('custom_note') or '').strip()
        if note or spice != 'Medium':
            qty = int(it.get('quantity') or 1)
            name = it.get('frankie_name') or 'Frankie'
            parts.append(f'{qty}× {name}: {format_item_customization(spice, note)}')
    return ' | '.join(parts)


def serialize_order_for_customer(order):
    """Serialize a POS Order record cleanly for Customer App clients."""
    step = 5 if order.status == 'Completed' else max(1, min(5, int(order.tracker_step or 1)))
    is_cancelled = order.status == 'Cancelled'
    is_completed = not is_cancelled and (order.status == 'Completed' or step >= 5)
    steps = []
    for st in Order.TRACKER_STEPS:
        s_num = st['step']
        st_state = (
            'cancelled'
            if is_cancelled
            else 'done'
            if (is_completed or s_num < step)
            else 'current'
            if s_num == step
            else 'upcoming'
        )
        steps.append({**st, 'state': st_state})

    items = [
        {
            'menu_item_id': it.frankie_id,
            'frankie_name': it.frankie_name,
            'unit_price': it.unit_price,
            'quantity': it.quantity,
            'line_total': it.line_total,
            'spice_level': (it.spice_level or 'Medium'),
            'custom_note': (it.custom_note or ''),
        }
        for it in order.items.all()
    ]
    current_obj = next((s for s in Order.TRACKER_STEPS if s['step'] == step), Order.TRACKER_STEPS[0])
    parts = [p.strip() for p in (order.customer_note or '').split('•') if p.strip()]
    cust_name = parts[0] if parts else (order.order_type or 'Customer')

    return {
        'order_number': order.order_number,
        'cloud_doc_id': order.external_ref or '',
        'source': order.source or 'Counter POS',
        'order_type': order.order_type,
        'customer_name': cust_name,
        'customer_display': order.customer_display_name,
        'customer_note': order.customer_note,
        'payment_method': (order.payment_method or 'Counter POS'),
        'order_date': order.order_date.isoformat() if order.order_date else '',
        'time_label': order.time_label,
        'created_at_iso': order.created_at.isoformat() if order.created_at else '',
        'subtotal': order.subtotal,
        'gst': order.gst,
        'total': order.total,
        'status': order.status,
        'tracker_step': step,
        'tracker_label': 'Cancelled & Refunded' if is_cancelled else current_obj['label'],
        'can_cancel': order.status == 'Preparing',
        'steps': steps,
        'items': items,
        'items_summary': ', '.join(f"{it['quantity']}× {it['frankie_name']}" for it in items),
        'customizations_summary': format_order_customizations_summary(items),
    }


def serialize_tracker_snapshot(limit=60):
    """Build lightweight authoritative order tracker snapshot for Firestore (`station_config/live_tracker`)."""
    meta = get_or_create_meta(for_update=False)
    epoch = meta.sync_epoch
    orders_qs = Order.objects.prefetch_related('items').order_by('-order_number')[:limit]
    safe_orders = []
    for order in orders_qs:
        s = serialize_order_for_customer(order)
        s.pop('customer_note', None)
        s.pop('customer_display', None)
        s['station_epoch'] = epoch
        safe_orders.append(s)
    return {
        'station_epoch': epoch,
        'orders': safe_orders,
    }


def _resolve_variety_for_entry(entry, all_varieties):
    by_id = {v.id: v for v in all_varieties}
    by_name = {v.name.strip().lower(): v for v in all_varieties}
    vid = entry.get('variety_id') or entry.get('menu_item_id')
    if vid is not None and str(vid).strip().isdigit():
        found = by_id.get(int(vid))
        if found:
            # If a name was also sent and doesn't match the ID at all (e.g. demo vs custom ID), check name match first
            req_name = str(entry.get('frankie_name') or entry.get('name') or '').strip().lower()
            if not req_name or found.name.strip().lower() == req_name:
                return found
            if req_name in by_name:
                return by_name[req_name]
            return found
    req_name = str(entry.get('frankie_name') or entry.get('name') or '').strip().lower()
    if req_name and req_name in by_name:
        return by_name[req_name]
    return None


def create_pos_order_atomic(
    items,
    order_type='Takeaway / Parcel',
    customer_note='',
    source='Counter POS',
    external_ref=None,
    log_suffix='',
    payment_method='Counter POS',
):
    """
    Create an Order atomically in POS DB, verifying BOM ingredient stock and deducting inventory.

    If `external_ref` already exists, returns `(existing_order, True)` without creating a duplicate.
    """
    if not items:
        raise OrderActionError('Please add at least one Frankie to your order.', code='empty_items', status_code=400)

    clean_type = (order_type or 'Takeaway / Parcel').strip()[:50]
    clean_note = (customer_note or '').strip()[:200]
    clean_ref = (external_ref or '').strip()[:120] or None
    clean_payment = (payment_method or 'Counter POS').strip()[:80] or 'Counter POS'

    with transaction.atomic():
        if clean_ref:
            existing = Order.objects.select_for_update().filter(external_ref=clean_ref).first()
            if existing:
                return existing, True

        meta = get_or_create_meta(for_update=True)
        max_order = Order.objects.order_by('-order_number').values_list('order_number', flat=True).first() or 100
        order_num = max(meta.next_order_number, max_order + 1)

        all_varieties = list(FrankieVariety.objects.prefetch_related('recipe_items__ingredient').all())
        required_by_id = {}
        ordered_ingredients = []
        order_lines = []
        subtotal = 0

        for entry in items:
            try:
                qty = int(entry.get('quantity') or 0)
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                continue
            variety = _resolve_variety_for_entry(entry, all_varieties)
            if not variety:
                raise OrderActionError('Selected Frankie item is no longer available.', code='invalid_item', status_code=400)
            line_total = int(variety.selling_price) * qty
            subtotal += line_total
            spice = str(entry.get('spice_level') or 'Medium').strip()[:30] or 'Medium'
            c_note = str(entry.get('custom_note') or '').strip()[:200]
            order_lines.append((variety, qty, line_total, spice, c_note))

            for ri in variety.recipe_items.all().order_by('display_order', 'id'):
                ing = ri.ingredient
                needed = float(ri.quantity) * qty
                iid = str(ing.id)
                if iid not in required_by_id:
                    required_by_id[iid] = 0.0
                    ordered_ingredients.append(ing)
                required_by_id[iid] += needed

        if not order_lines:
            raise OrderActionError('No valid items in order.', code='empty_items', status_code=400)

        ing_map = {}
        if required_by_id:
            ing_map = {
                str(ing.id): ing
                for ing in Ingredient.objects.select_for_update().filter(id__in=[int(k) for k in required_by_id.keys()])
            }
            insufficient = []
            for iid, needed in required_by_id.items():
                ing = ing_map.get(iid)
                if not ing or ing.current_stock + 1e-9 < needed:
                    have_amt = format_num(ing.current_stock) if ing else '0'
                    unit = ing.unit if ing else ''
                    name = ing.name if ing else f'Ingredient #{iid}'
                    insufficient.append(f'{name} (need {format_num(needed)}{unit}, have {have_amt}{unit})')
            if insufficient:
                raise OrderActionError(
                    'Insufficient stock for: ' + '; '.join(insufficient),
                    code='insufficient_stock',
                    status_code=400,
                )

        deducted_pairs = []
        for ing_ref in ordered_ingredients:
            iid = str(ing_ref.id)
            needed = required_by_id[iid]
            ing = ing_map[iid]
            ing.current_stock = max(0.0, round(ing.current_stock - needed, 4))
            ing.save(update_fields=['current_stock'])
            deducted_pairs.append((ing, needed))

        gst = round_half_up(subtotal * 0.05)
        total = subtotal + gst
        time_lbl = now_time_label()

        order = Order.objects.create(
            order_number=order_num,
            order_type=clean_type,
            customer_note=clean_note,
            order_date=timezone.localdate(),
            time_label=time_lbl,
            subtotal=subtotal,
            gst=gst,
            total=total,
            status='Preparing',
            tracker_step=1,
            source=(source or 'Counter POS')[:30],
            external_ref=clean_ref,
            payment_method=clean_payment,
            deducted_payload=required_by_id,
        )

        for variety, qty, line_total, spice, c_note in order_lines:
            OrderItem.objects.create(
                order=order,
                frankie=variety,
                frankie_name=variety.name,
                unit_price=variety.selling_price,
                quantity=qty,
                line_total=line_total,
                spice_level=spice,
                custom_note=c_note,
            )

        desc = build_deduction_text(deducted_pairs, 'Deducted') if deducted_pairs else 'No BOM ingredients mapped'
        StockLog.objects.create(
            log_type='Order',
            title=f'Order #{order_num} Placed{log_suffix}',
            description=desc,
            time_label=time_lbl,
            order_number=order_num,
            customer_label=order.customer_display_name,
        )

        meta.next_order_number = order_num + 1
        meta.save(update_fields=['next_order_number'])
        return order, False


def cancel_pos_order_atomic(order_number=None, external_ref=None, require_step_one=False, allow_completed=True, log_title=None):
    """Cancel an order atomically and record its consumed BOM ingredients under Wastage & Variance Loss."""
    with transaction.atomic():
        qs = Order.objects.select_for_update()
        order = None
        if external_ref:
            order = qs.filter(external_ref=external_ref).first()
        if order is None and order_number is not None:
            order = qs.filter(order_number=int(order_number)).first()
        if order is None:
            raise OrderActionError(f'Order #{order_number or ""} was not found.', code='not_found', status_code=404)

        if order.status == 'Cancelled':
            raise OrderActionError(
                f'Order #{order.order_number} is already cancelled.',
                code='already_cancelled',
                status_code=400,
                order=order,
            )

        if order.status == 'Cancelled':
            raise OrderActionError(
                'Order is already cancelled',
                code='already_cancelled',
                status_code=400,
                order=order,
            )
        if not allow_completed and order.status == 'Completed':
            raise OrderActionError(
                'Order is already completed',
                code='order_completed',
                status_code=409,
                order=order,
            )

        payload = order.deducted_payload or {}
        wasted_pairs = []
        loss_val = 0.0
        if payload:
            ing_ids = [int(k) for k in payload.keys()]
            ing_map = {str(ing.id): ing for ing in Ingredient.objects.select_for_update().filter(id__in=ing_ids)}
            for iid, amt in payload.items():
                ing = ing_map.get(iid)
                amt_float = float(amt or 0.0)
                if ing and amt_float > 0:
                    loss_val += amt_float * float(ing.cost_per_unit)
                    wasted_pairs.append((ing, amt_float))
        loss_val = round(loss_val, 4)

        if loss_val > 0:
            meta = get_or_create_meta(for_update=True)
            meta.wastage_loss = round(float(meta.wastage_loss) + loss_val, 4)
            meta.save(update_fields=['wastage_loss'])

        order.status = 'Cancelled'
        order.save(update_fields=['status'])

        desc = (
            f"{build_deduction_text(wasted_pairs, 'Wasted')} • Loss ₹{round_half_up(loss_val)}"
            if wasted_pairs
            else f'Cancelled Order #{order.order_number} (no BOM stock to record as waste)'
        )
        StockLog.objects.create(
            log_type='Waste',
            title=log_title or f'Order #{order.order_number} Cancelled (Wastage)',
            description=desc,
            time_label=now_time_label(),
            cost_impact=loss_val,
            order_number=order.order_number,
            customer_label=order.customer_display_name,
        )
        return order
