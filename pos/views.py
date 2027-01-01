import csv
import json
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .cloud_sync import (
    get_cloud_sync_status,
    push_menu_to_cloud,
    push_order_to_cloud,
    push_order_to_cloud_async,
    push_tracker_snapshot_to_cloud,
    reset_cloud_orders_for_new_epoch,
    sync_with_cloud,
)
from .decorators import (
    build_user_payload,
    is_user_admin,
    is_user_authorized,
    pos_admin_required,
    pos_login_required,
)
from .excel_export import build_payments_report_xlsx, build_sales_report_xlsx
from .receipt_pdf import render_order_receipt_pdf
from .whatsapp_service import (
    dispatch_customer_app_confirmation_async,
    is_whatsapp_cloud_api_configured,
    prewarm_receipt_media_async,
    send_whatsapp_order_confirmation_once,
    send_whatsapp_order_receipt_pdf_once,
)
from .firebase_auth import (
    FirebaseConfigError,
    FirebaseTokenError,
    get_firebase_setup_hint,
    is_firebase_web_configured,
    verify_firebase_token,
)
from .models import (
    CustomerFeedback,
    FrankieVariety,
    Ingredient,
    Order,
    OrderItem,
    RecipeItem,
    StaffProfile,
    StationMeta,
    StockLog,
    calc_can_make,
    format_num,
    round_half_up,
)
from .catalog_data import infer_dish_groups_from_categories
from .order_service import (
    OrderActionError,
    cancel_pos_order_atomic,
    create_pos_order_atomic,
    format_order_customizations_summary,
    image_name_for_variety,
    serialize_customer_menu,
    serialize_order_for_customer,
)
from .seed import build_deduction_text, seed_demo_data


def _now_time_label():
    now = timezone.localtime()
    return now.strftime('%I:%M %p').lower()


def _ensure_seeded():
    if not Ingredient.objects.exists() and not StationMeta.objects.exists():
        seed_demo_data(force=False)


def _get_or_create_meta(for_update=False):
    qs = StationMeta.objects.select_for_update() if for_update else StationMeta.objects
    meta, _ = qs.get_or_create(
        pk=1,
        defaults={
            'wastage_loss': 338.0,
            'next_order_number': 114,
            'base_revenue': 3581,
            'base_orders': 5,
            'base_frankies': 25,
            'base_bestseller_name': 'Franki Station Special',
            'base_bestseller_qty': 13,
        },
    )
    return meta


def _safe_next_url(request, raw_next=''):
    candidate = (raw_next or '').strip()
    if candidate and url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return '/'


def build_state_payload(user=None, sync_cloud=False):
    """Build complete authoritative state dictionary for the POS frontend."""
    _ensure_seeded()
    cloud_status = sync_with_cloud() if sync_cloud else get_cloud_sync_status()
    meta = _get_or_create_meta(for_update=False)

    ingredients_qs = list(
        Ingredient.objects.prefetch_related('recipe_usages__frankie')
        .all()
        .order_by('display_order', 'id')
    )
    varieties_qs = list(
        FrankieVariety.objects.prefetch_related('recipe_items__ingredient').order_by('display_order', 'id')
    )
    orders_qs = list(Order.objects.prefetch_related('items').order_by('-order_number'))
    logs_qs = list(StockLog.objects.all().order_by('-id'))

    ingredients_data = []
    total_stock_val_raw = 0.0
    below_target_count = 0
    below_target_est_raw = 0.0
    low_out_count = 0

    for ing in ingredients_qs:
        val_raw = ing.current_stock * ing.cost_per_unit
        total_stock_val_raw += val_raw
        is_below_target = ing.current_stock < ing.target_stock
        shortfall = max(0.0, ing.target_stock - ing.current_stock)
        shortfall_cost = shortfall * ing.cost_per_unit
        if is_below_target:
            below_target_count += 1
            below_target_est_raw += shortfall_cost
        if ing.current_stock <= ing.min_alert:
            low_out_count += 1

        used_cats = [
            ri.frankie.category
            for ri in ing.recipe_usages.all()
            if ri.frankie_id and ri.frankie
        ]
        dish_groups = infer_dish_groups_from_categories(used_cats)
        if not dish_groups:
            low_nm = f'{ing.name} {ing.category}'.lower()
            if 'tortilla' in low_nm:
                dish_groups = ['Quesadillas']
            elif 'burger' in low_nm or 'patty' in low_nm or 'bun' in low_nm:
                dish_groups = ['Burgers']
            elif 'fries' in low_nm or 'potato fries' in low_nm:
                dish_groups = ['Fries']
            else:
                dish_groups = ['Frankie']

        ingredients_data.append({
            'id': ing.id,
            'name': ing.name,
            'category': ing.category,
            'unit': ing.unit,
            'current_stock': round(ing.current_stock, 4),
            'target_stock': round(ing.target_stock, 4),
            'min_alert': round(ing.min_alert, 4),
            'cost_per_unit': round(ing.cost_per_unit, 4),
            'supplier': ing.supplier,
            'stock_value': round_half_up(val_raw),
            'status': ing.status,
            'is_below_target': is_below_target,
            'shortfall': round(shortfall, 4),
            'shortfall_cost': round_half_up(shortfall_cost),
            'dish_groups': dish_groups,
        })

    varieties_data = []
    available_to_serve = 0
    pure_veg_count = 0
    price_sum = 0

    for v in varieties_qs:
        recipe_list = []
        cost_raw = 0.0
        capacities = []
        for ri in v.recipe_items.all().order_by('display_order', 'id'):
            ing = ri.ingredient
            cost_raw += ri.quantity * ing.cost_per_unit
            if ri.quantity > 0:
                capacities.append(calc_can_make(ing.current_stock, ri.quantity))
            recipe_list.append({
                'id': ri.id,
                'ingredient_id': ing.id,
                'name': ing.name,
                'unit': ing.unit,
                'quantity': round(ri.quantity, 4),
                'current_stock': round(ing.current_stock, 4),
            })

        can_make = min(capacities) if capacities else 0
        if can_make > 0:
            available_to_serve += 1
        if v.category == 'Veg':
            pure_veg_count += 1
        price_sum += v.selling_price

        recipe_cost = round_half_up(cost_raw, 1)
        margin = round_half_up(v.selling_price - cost_raw)

        resolved_img = v.resolved_image or f'/static/pos/images/{image_name_for_variety(v.name, v.category)}'
        varieties_data.append({
            'id': v.id,
            'name': v.name,
            'category': v.category,
            'selling_price': v.selling_price,
            'image_url': resolved_img,
            'can_make': can_make,
            'recipe_cost': recipe_cost,
            'margin': margin,
            'ingredients': recipe_list,
            'ingredients_summary': ' • '.join(r['name'] for r in recipe_list),
        })

    avg_selling_price = round_half_up(price_sum / len(varieties_qs)) if varieties_qs else 0

    orders_data = []
    today_revenue = meta.base_revenue
    total_active_orders = meta.base_orders
    frankies_rolled = meta.base_frankies
    preparing_count = 0
    sold_by_frankie = defaultdict(int)
    if meta.base_bestseller_name and meta.base_bestseller_qty > 0:
        sold_by_frankie[meta.base_bestseller_name] += meta.base_bestseller_qty

    for o in orders_qs:
        items_list = [
            {
                'frankie_id': it.frankie_id,
                'frankie_name': it.frankie_name,
                'unit_price': it.unit_price,
                'quantity': it.quantity,
                'line_total': it.line_total,
                'spice_level': (it.spice_level or 'Medium'),
                'custom_note': (it.custom_note or ''),
            }
            for it in o.items.all()
        ]
        items_summary = ', '.join(f'{it["quantity"]}x {it["frankie_name"]}' for it in items_list)

        if o.status != 'Cancelled':
            today_revenue += o.total
            total_active_orders += 1
            for it in items_list:
                frankies_rolled += it['quantity']
                sold_by_frankie[it['frankie_name']] += it['quantity']
        if o.status == 'Preparing':
            preparing_count += 1

        orders_data.append({
            'id': o.id,
            'order_number': o.order_number,
            'order_type': o.order_type,
            'source': o.source or ('Customer App' if o.external_ref else 'Counter POS'),
            'customer_note': o.customer_note,
            'customer_display': o.customer_display_name,
            'payment_method': (o.payment_method or 'Counter POS'),
            'order_date': o.order_date.isoformat() if o.order_date else '',
            'time_label': o.time_label,
            'subtotal': o.subtotal,
            'gst': o.gst,
            'total': o.total,
            'status': o.status,
            'tracker_step': max(1, min(5, o.tracker_step or 1)),
            'items': items_list,
            'items_summary': items_summary,
            'customizations_summary': format_order_customizations_summary(items_list),
        })

    bestseller_name = '—'
    bestseller_qty = 0
    if sold_by_frankie:
        bestseller_name, bestseller_qty = max(sold_by_frankie.items(), key=lambda kv: kv[1])

    var_by_name = {v['name']: v for v in varieties_data}
    total_sold_qty = sum(sold_by_frankie.values())
    top_selling = []
    if total_sold_qty > 0:
        for fname, qty in sorted(sold_by_frankie.items(), key=lambda kv: (-kv[1], kv[0])):
            if qty <= 0:
                continue
            vm = var_by_name.get(fname)
            top_selling.append({
                'id': vm['id'] if vm else None,
                'name': fname,
                'sold_qty': qty,
                'percent': round_half_up((qty * 100.0) / total_sold_qty),
                'selling_price': vm['selling_price'] if vm else 0,
                'can_make': vm['can_make'] if vm else 0,
            })

    order_customer_map = {o['order_number']: o['customer_display'] for o in orders_data}
    logs_data = [
        {
            'id': lg.id,
            'log_type': lg.log_type,
            'title': lg.title,
            'description': lg.description,
            'time_label': lg.time_label,
            'cost_impact': round_half_up(lg.cost_impact),
            'order_number': lg.order_number,
            'customer_label': lg.customer_label or order_customer_map.get(lg.order_number, ''),
        }
        for lg in logs_qs
    ]

    max_existing_num = max((o.order_number for o in orders_qs), default=100)
    next_order_num = max(meta.next_order_number, max_existing_num + 1)

    feedback_qs = list(CustomerFeedback.objects.all().order_by('-id')[:100])
    feedback_list = [
        {
            'id': fb.id,
            'customer_name': fb.customer_name or 'Customer',
            'customer_phone': fb.customer_phone or '',
            'customer_email': fb.customer_email or '',
            'rating': max(1, min(5, int(fb.rating or 5))),
            'comment': fb.comment or '',
            'order_number': fb.order_number,
            'source': fb.source or 'Customer App',
            'date_label': fb.date_label or (
                timezone.localtime(fb.created_at).strftime('%d %b %Y, %I:%M %p').lstrip('0')
                if fb.created_at else ''
            ),
        }
        for fb in feedback_qs
    ]
    total_fb = CustomerFeedback.objects.count()
    if total_fb:
        all_ratings = list(CustomerFeedback.objects.values_list('rating', flat=True))
        avg_fb = round(sum(max(1, min(5, int(r or 5))) for r in all_ratings) / len(all_ratings), 1)
        five_star_cnt = sum(1 for r in all_ratings if int(r or 0) == 5)
        low_fb_cnt = sum(1 for r in all_ratings if int(r or 0) <= 3)
    else:
        avg_fb = 0.0
        five_star_cnt = 0
        low_fb_cnt = 0

    payload = {
        'ingredients': ingredients_data,
        'varieties': varieties_data,
        'orders': orders_data,
        'logs': logs_data,
        'feedbacks': feedback_list,
        'feedback_stats': {
            'total': total_fb,
            'avg_rating': avg_fb,
            'five_star_count': five_star_cnt,
            'low_rating_count': low_fb_cnt,
        },
        'top_selling': top_selling[:3],
        'tracker_steps': Order.TRACKER_STEPS,
        'cloud_sync': cloud_status,
        'whatsapp_cloud_configured': is_whatsapp_cloud_api_configured(),
        'upi_config': {
            'upi_id': (os.environ.get('SHOP_UPI_ID') or '').strip(),
            'upi_name': (os.environ.get('SHOP_UPI_NAME') or 'Frankie Station').strip() or 'Frankie Station',
        },
        'stats': {
            'today_revenue': today_revenue,
            'total_orders': total_active_orders,
            'total_order_history': len(orders_data),
            'frankies_rolled': frankies_rolled,
            'preparing_count': preparing_count,
            'low_out_of_stock_count': low_out_count,
            'bestseller_name': bestseller_name,
            'bestseller_qty': bestseller_qty,
            'total_varieties': len(varieties_data),
            'available_to_serve': available_to_serve,
            'avg_selling_price': avg_selling_price,
            'pure_veg_count': pure_veg_count,
            'total_stock_value': round_half_up(total_stock_val_raw),
            'below_target_count': below_target_count,
            'below_target_est_cost': round_half_up(below_target_est_raw),
            'wastage_loss': round_half_up(meta.wastage_loss),
            'next_order_number': next_order_num,
        },
    }
    if user is not None and user.is_authenticated:
        payload['current_user'] = build_user_payload(user)
    return payload


def _parse_iso_date(raw):
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _fmt_display_date(d):
    return d.strftime('%d %b %Y').lstrip('0')


def _resolve_order_filter_params(params=None):
    """Parse shared date period / range / status / search parameters for reports."""
    params = params or {}
    today = timezone.localdate()

    raw_date = _parse_iso_date(params.get('date'))
    raw_start = _parse_iso_date(params.get('start_date'))
    raw_end = _parse_iso_date(params.get('end_date'))
    period = (params.get('period') or ('date' if raw_date else 'today')).strip().lower()
    if period not in ('today', '3days', 'weekly', 'monthly', 'yearly', 'date', 'range', 'all'):
        period = 'today'

    status_filter = (params.get('status') or 'active').strip().lower()
    if status_filter not in ('active', 'completed', 'preparing', 'all'):
        status_filter = 'active'

    search_q = (params.get('q') or '').strip()
    search_q_lower = search_q.lower()

    start_d = None
    end_d = None
    if period == 'date':
        target_d = raw_date or today
        start_d = target_d
        end_d = target_d
        range_label = f'Date: {_fmt_display_date(target_d)}'
    elif period == 'range' and (raw_start or raw_end):
        start_d = raw_start or raw_end
        end_d = raw_end or raw_start
        if start_d and end_d and start_d > end_d:
            start_d, end_d = end_d, start_d
        range_label = f'Custom ({_fmt_display_date(start_d)} – {_fmt_display_date(end_d)})'
    elif period == '3days':
        start_d = today - timedelta(days=2)
        end_d = today
        range_label = f'Last 3 Days ({_fmt_display_date(start_d)} – {_fmt_display_date(end_d)})'
    elif period == 'weekly':
        start_d = today - timedelta(days=6)
        end_d = today
        range_label = f'Weekly ({_fmt_display_date(start_d)} – {_fmt_display_date(end_d)})'
    elif period == 'monthly':
        start_d = today - timedelta(days=29)
        end_d = today
        range_label = f'Monthly ({_fmt_display_date(start_d)} – {_fmt_display_date(end_d)})'
    elif period == 'yearly':
        start_d = today - timedelta(days=364)
        end_d = today
        range_label = f'Yearly ({_fmt_display_date(start_d)} – {_fmt_display_date(end_d)})'
    elif period == 'all':
        range_label = 'All Dates'
    else:
        period = 'today'
        start_d = today
        end_d = today
        range_label = f'Today ({_fmt_display_date(today)})'

    orders_qs = Order.objects.prefetch_related('items').order_by('-order_date', '-order_number')
    if start_d is not None and end_d is not None:
        orders_qs = orders_qs.filter(order_date__gte=start_d, order_date__lte=end_d)

    if status_filter == 'active':
        orders_qs = orders_qs.exclude(status='Cancelled')
    elif status_filter == 'completed':
        orders_qs = orders_qs.filter(status='Completed')
    elif status_filter == 'preparing':
        orders_qs = orders_qs.filter(status='Preparing')

    filters = {
        'period': period,
        'date': (raw_date.isoformat() if raw_date else (start_d.isoformat() if period == 'date' and start_d else '')),
        'start_date': start_d.isoformat() if start_d else '',
        'end_date': end_d.isoformat() if end_d else '',
        'today': today.isoformat(),
        'range_label': range_label,
        'q': search_q,
        'status': status_filter,
    }
    return orders_qs, filters, search_q_lower


def classify_payment_method(raw_method):
    """Map raw POS / Customer App payment strings into Card, Online Payments, or Cash on Delivery."""
    raw = (raw_method or 'Counter POS').strip() or 'Counter POS'
    low = raw.lower()
    if any(tok in low for tok in ('card', 'visa', 'mastercard', 'rupay')):
        if 'rupay' in low:
            channel = 'RuPay Card'
        elif 'mastercard' in low:
            channel = 'Mastercard'
        elif 'visa' in low:
            channel = 'Visa Card'
        else:
            channel = 'Credit / Debit Card'
        return 'card', 'Card', channel, raw

    if any(tok in low for tok in ('upi', 'gpay', 'google pay', 'paytm', 'phonepe', 'razorpay', 'online', 'bhim', 'amazon')):
        if 'gpay' in low or 'google pay' in low:
            channel = 'Google Pay'
        elif 'paytm' in low:
            channel = 'Paytm'
        elif 'phonepe' in low:
            channel = 'PhonePe'
        elif 'razorpay' in low:
            channel = 'Razorpay'
        else:
            channel = 'UPI / Online'
        return 'online', 'Online Payments', channel, raw

    channel = 'Counter Cash (POS)' if low == 'counter pos' else 'Cash on Delivery'
    return 'cod', 'Cash on Delivery', channel, raw


def build_sales_report_payload(params=None):
    """Build filtered Frankie Sales Report payload for Today / Weekly / Monthly / Yearly / Individual Date."""
    _ensure_seeded()
    orders_qs, filters, search_q_lower = _resolve_order_filter_params(params)

    rows = []
    active_order_nums = set()
    total_qty = 0
    total_subtotal = 0
    total_gst = 0
    total_sale = 0
    frankie_qty_map = defaultdict(int)

    for o in orders_qs:
        items = list(o.items.all())
        if not items:
            continue

        # Allocate order GST proportionally across line items so SUM(total_sale) == order.total
        gst_allocs = []
        if o.status == 'Cancelled':
            gst_allocs = [0] * len(items)
        elif len(items) == 1:
            gst_allocs = [o.gst]
        elif o.subtotal > 0:
            running_gst = 0
            for idx, it in enumerate(items):
                if idx == len(items) - 1:
                    gst_allocs.append(o.gst - running_gst)
                else:
                    part = round_half_up(o.gst * (it.line_total / o.subtotal))
                    gst_allocs.append(part)
                    running_gst += part
        else:
            gst_allocs = [0] * len(items)

        cust_name = o.customer_note.strip() or 'Walk-in Customer'
        order_date_str = o.order_date.isoformat() if o.order_date else ''
        order_date_disp = _fmt_display_date(o.order_date) if o.order_date else ''

        for it, gst_part in zip(items, gst_allocs):
            if search_q_lower:
                haystack = ' '.join([
                    it.frankie_name or '',
                    cust_name or '',
                    o.customer_note or '',
                    o.order_type or '',
                    f'#{o.order_number}',
                    order_date_str,
                    order_date_disp,
                ]).lower()
                if search_q_lower not in haystack:
                    continue

            is_cancelled = o.status == 'Cancelled'
            line_sub = 0 if is_cancelled else it.line_total
            line_total_sale = 0 if is_cancelled else (it.line_total + gst_part)

            rows.append({
                'order_number': o.order_number,
                'order_date': order_date_str,
                'order_date_display': order_date_disp,
                'time_label': o.time_label,
                'customer_name': cust_name,
                'order_type': o.order_type,
                'frankie_name': it.frankie_name,
                'quantity': it.quantity,
                'unit_price': it.unit_price,
                'line_subtotal': line_sub,
                'gst_share': gst_part,
                'total_sale': line_total_sale,
                'status': o.status,
            })

            if not is_cancelled:
                active_order_nums.add(o.order_number)
                total_qty += it.quantity
                total_subtotal += line_sub
                total_gst += gst_part
                total_sale += line_total_sale
                frankie_qty_map[it.frankie_name] += it.quantity

    top_frankie = '—'
    top_frankie_qty = 0
    if frankie_qty_map:
        top_frankie, top_frankie_qty = max(frankie_qty_map.items(), key=lambda kv: kv[1])

    order_count = len(active_order_nums)
    avg_order_value = round_half_up(total_sale / order_count) if order_count else 0

    now_local = timezone.localtime()
    return {
        'filters': filters,
        'rows': rows,
        'summary': {
            'row_count': len(rows),
            'order_count': order_count,
            'total_quantity': total_qty,
            'total_subtotal': total_subtotal,
            'total_gst': total_gst,
            'total_sale': total_sale,
            'avg_order_value': avg_order_value,
            'top_frankie': top_frankie,
            'top_frankie_qty': top_frankie_qty,
        },
        'generated_at': now_local.strftime('%d %b %Y, %I:%M %p').lstrip('0'),
    }


def build_payments_report_payload(params=None):
    """Build filtered customer Payments breakdown across Card, Cash on Delivery, and Online Payments."""
    _ensure_seeded()
    params = params or {}
    orders_qs, filters, search_q_lower = _resolve_order_filter_params(params)

    method_filter = (params.get('method') or 'all').strip().lower()
    if method_filter not in ('all', 'cod', 'online', 'card'):
        method_filter = 'all'
    filters['method'] = method_filter

    cat_totals = {'online': 0, 'cod': 0, 'card': 0}
    cat_counts = {'online': 0, 'cod': 0, 'card': 0}
    channel_stats = {}

    rows = []
    filtered_subtotal = 0
    filtered_gst = 0
    filtered_total = 0
    filtered_active_count = 0

    for o in orders_qs:
        items = list(o.items.all())
        items_summary = ', '.join(f'{it.quantity}× {it.frankie_name}' for it in items) if items else 'Frankie Order'
        cust_name = o.customer_note.strip() or 'Walk-in Customer'
        source_lbl = o.source or ('Customer App' if o.external_ref else 'Counter POS')
        cat_key, cat_label, channel_label, raw_method = classify_payment_method(o.payment_method)
        order_date_str = o.order_date.isoformat() if o.order_date else ''
        order_date_disp = _fmt_display_date(o.order_date) if o.order_date else ''

        if search_q_lower:
            haystack = ' '.join([
                cust_name,
                o.order_type or '',
                source_lbl,
                raw_method,
                cat_label,
                channel_label,
                items_summary,
                f'#{o.order_number}',
                order_date_str,
                order_date_disp,
            ]).lower()
            if search_q_lower not in haystack:
                continue

        is_cancelled = o.status == 'Cancelled'
        amt_paid = 0 if is_cancelled else o.total
        sub_paid = 0 if is_cancelled else o.subtotal
        gst_paid = 0 if is_cancelled else o.gst

        if not is_cancelled:
            cat_totals[cat_key] += amt_paid
            cat_counts[cat_key] += 1
            ch_entry = channel_stats.setdefault(
                (channel_label, cat_key),
                {'channel': channel_label, 'category': cat_key, 'count': 0, 'amount': 0},
            )
            ch_entry['count'] += 1
            ch_entry['amount'] += amt_paid

        if method_filter != 'all' and cat_key != method_filter:
            continue

        rows.append({
            'order_number': o.order_number,
            'order_date': order_date_str,
            'order_date_display': order_date_disp,
            'time_label': o.time_label,
            'customer_name': cust_name,
            'order_type': o.order_type,
            'source': source_lbl,
            'items_summary': items_summary,
            'payment_category': cat_key,
            'payment_category_label': cat_label,
            'payment_channel': channel_label,
            'payment_method': raw_method,
            'subtotal': sub_paid,
            'gst': gst_paid,
            'total': amt_paid,
            'raw_total': o.total,
            'status': o.status,
        })
        if not is_cancelled:
            filtered_subtotal += sub_paid
            filtered_gst += gst_paid
            filtered_total += amt_paid
            filtered_active_count += 1

    all_collected = cat_totals['online'] + cat_totals['cod'] + cat_totals['card']
    all_orders = cat_counts['online'] + cat_counts['cod'] + cat_counts['card']

    def _pct(part, whole):
        return round_half_up((part * 100.0) / whole) if whole > 0 else 0

    channels_list = sorted(channel_stats.values(), key=lambda c: (-c['amount'], -c['count'], c['channel']))
    for c in channels_list:
        c['percent'] = _pct(c['amount'], all_collected)

    now_local = timezone.localtime()
    return {
        'filters': filters,
        'rows': rows,
        'channels': channels_list,
        'summary': {
            'total_collected': all_collected,
            'total_orders': all_orders,
            'online_amount': cat_totals['online'],
            'online_count': cat_counts['online'],
            'online_pct': _pct(cat_totals['online'], all_collected),
            'cod_amount': cat_totals['cod'],
            'cod_count': cat_counts['cod'],
            'cod_pct': _pct(cat_totals['cod'], all_collected),
            'card_amount': cat_totals['card'],
            'card_count': cat_counts['card'],
            'card_pct': _pct(cat_totals['card'], all_collected),
            'filtered_count': filtered_active_count,
            'filtered_subtotal': filtered_subtotal,
            'filtered_gst': filtered_gst,
            'filtered_total': filtered_total,
        },
        'generated_at': now_local.strftime('%d %b %Y, %I:%M %p').lstrip('0'),
    }


def _parse_json_body(request):
    try:
        return json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return {}


# ==================== AUTHENTICATION VIEWS ====================
@ensure_csrf_cookie
@require_GET
def login_page(request):
    if is_user_authorized(request.user):
        return redirect(_safe_next_url(request, request.GET.get('next', '')))
    return render(
        request,
        'pos/login.html',
        {
            'firebase_web_config': settings.FIREBASE_WEB_CONFIG,
            'firebase_configured': is_firebase_web_configured(),
            'firebase_setup_hint': get_firebase_setup_hint(),
            'next_url': _safe_next_url(request, request.GET.get('next', '')),
        },
    )


@ensure_csrf_cookie
@require_GET
def signup_page(request):
    if is_user_authorized(request.user):
        return redirect('/')
    return render(
        request,
        'pos/signup.html',
        {
            'firebase_web_config': settings.FIREBASE_WEB_CONFIG,
            'firebase_configured': is_firebase_web_configured(),
            'firebase_setup_hint': get_firebase_setup_hint(),
            'next_url': '/',
        },
    )


@require_POST
def api_auth_session(request):
    """
    Exchange a verified Firebase ID token for a Django session.

    Strictly ignores any UID, email, name, or role passed outside the verified token.
    Verified users (including Google Sign-In) are approved automatically with zero
    waiting screen; the very first verified user receives Admin role if none exists yet.
    Admins can still suspend any account by unchecking StaffProfile.is_approved.
    """
    data = _parse_json_body(request)
    id_token = data.get('id_token') or ''
    next_url = _safe_next_url(request, data.get('next') or '')

    try:
        decoded = verify_firebase_token(id_token)
    except FirebaseConfigError as exc:
        return JsonResponse({'ok': False, 'error': str(exc), 'code': 'firebase_not_configured'}, status=500)
    except FirebaseTokenError as exc:
        return JsonResponse({'ok': False, 'error': str(exc), 'code': exc.code}, status=401)

    # Claims come exclusively from the server-verified Firebase ID token
    firebase_uid = str(decoded['uid']).strip()
    verified_email = str(decoded.get('email') or '').strip().lower()
    email_verified = bool(decoded.get('email_verified'))
    display_name = str(decoded.get('name') or '').strip()[:150]
    photo_url = str(decoded.get('picture') or '').strip()[:500]

    User = get_user_model()
    with transaction.atomic():
        profile = StaffProfile.objects.select_for_update().select_related('user').filter(
            firebase_uid=firebase_uid
        ).first()

        if profile is None:
            has_admin = StaffProfile.objects.filter(
                role=StaffProfile.ROLE_ADMIN,
                is_approved=True,
            ).exists()
            assigned_role = StaffProfile.ROLE_CASHIER if has_admin else StaffProfile.ROLE_ADMIN
            username = f'fb_{firebase_uid}'[:150]
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    'email': verified_email,
                    'first_name': display_name.split(' ', 1)[0][:150] if display_name else '',
                    'last_name': display_name.split(' ', 1)[1][:150] if ' ' in display_name else '',
                    'is_active': bool(email_verified),
                    'is_staff': not has_admin,
                    'is_superuser': not has_admin,
                },
            )
            if created:
                user.set_unusable_password()
                user.save(update_fields=['password'])

            profile = StaffProfile.objects.create(
                user=user,
                firebase_uid=firebase_uid,
                full_name=display_name,
                email=verified_email,
                photo_url=photo_url,
                role=assigned_role,
                email_verified=email_verified,
                is_approved=True,
            )
        else:
            user = profile.user
            user_changed = []
            if verified_email and user.email != verified_email:
                user.email = verified_email
                user_changed.append('email')
            if display_name:
                first = display_name.split(' ', 1)[0][:150]
                last = display_name.split(' ', 1)[1][:150] if ' ' in display_name else ''
                if user.first_name != first:
                    user.first_name = first
                    user_changed.append('first_name')
                if user.last_name != last:
                    user.last_name = last
                    user_changed.append('last_name')
            if user_changed:
                user.save(update_fields=user_changed)

            if verified_email:
                profile.email = verified_email
            if display_name:
                profile.full_name = display_name
            if photo_url:
                profile.photo_url = photo_url
            profile.email_verified = email_verified
            profile.save()

    # Enforce verified email before logging in
    if not profile.email_verified and not profile.user.is_superuser:
        logout(request)
        return JsonResponse(
            {
                'ok': False,
                'code': 'email_not_verified',
                'error': 'Please verify your email address from the link sent to your inbox, then sign in.',
            },
            status=403,
        )

    # Allow Admin to suspend a specific user via StaffProfile.is_approved=False
    if not (profile.is_approved or profile.user.is_superuser) or not profile.user.is_active:
        logout(request)
        return JsonResponse(
            {
                'ok': False,
                'code': 'account_disabled',
                'error': 'Your staff access has been disabled by an Admin.',
            },
            status=403,
        )

    # Create normal Django session
    login(request, profile.user, backend='django.contrib.auth.backends.ModelBackend')
    return JsonResponse(
        {
            'ok': True,
            'user': build_user_payload(profile.user),
            'redirect_url': next_url,
        }
    )


@require_POST
def api_auth_logout(request):
    logout(request)
    return JsonResponse({'ok': True, 'redirect_url': '/login/'})


# ==================== PROTECTED POS VIEWS ====================
@ensure_csrf_cookie
@pos_login_required(api=False)
def index(request):
    state = build_state_payload(user=request.user, sync_cloud=True)
    return render(
        request,
        'pos/index.html',
        {
            'initial_state': state,
            'initial_sales_report': build_sales_report_payload({'period': 'today'}),
            'initial_payments_report': build_payments_report_payload({'period': 'today'}),
            'initial_tracker_order': None,
            'current_user': build_user_payload(request.user),
            'is_admin': is_user_admin(request.user),
            'firebase_web_config': settings.FIREBASE_WEB_CONFIG,
            'firebase_configured': is_firebase_web_configured(),
        },
    )


@ensure_csrf_cookie
@require_GET
@pos_login_required(api=False)
def order_tracker(request, order_number):
    """Deep-link directly into the Live Order Tracker for a specific order."""
    state = build_state_payload(user=request.user)
    get_object_or_404(Order, order_number=order_number)
    return render(
        request,
        'pos/index.html',
        {
            'initial_state': state,
            'initial_sales_report': build_sales_report_payload({'period': 'today'}),
            'initial_payments_report': build_payments_report_payload({'period': 'today'}),
            'initial_tracker_order': order_number,
            'current_user': build_user_payload(request.user),
            'is_admin': is_user_admin(request.user),
            'firebase_web_config': settings.FIREBASE_WEB_CONFIG,
            'firebase_configured': is_firebase_web_configured(),
        },
    )


@require_GET
@pos_login_required(api=True)
def api_state(request):
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user, sync_cloud=True)})


@require_POST
@pos_login_required(api=True)
def api_cloud_sync_now(request):
    status_info = sync_with_cloud(force=True, force_menu=True)
    return JsonResponse({
        'ok': True,
        'cloud_sync': status_info,
        'state': build_state_payload(user=request.user, sync_cloud=False),
    })


@require_POST
@pos_login_required(api=True)
def api_place_order(request):
    data = _parse_json_body(request)
    items = data.get('items') or []
    order_type = (data.get('order_type') or 'Takeaway / Parcel').strip()
    customer_note = (data.get('customer_note') or '').strip()

    if not items:
        return JsonResponse({'ok': False, 'error': 'Your order tray is empty.'}, status=400)

    try:
        order, _ = create_pos_order_atomic(
            items=items,
            order_type=order_type,
            customer_note=customer_note,
            source='Counter POS',
            external_ref=None,
            log_suffix='',
            payment_method=(data.get('payment_method') or 'Counter POS').strip(),
        )
    except OrderActionError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=exc.status_code)

    push_order_to_cloud_async(order.id, sync_menu=True)
    state = build_state_payload(user=request.user)
    placed_order = next((o for o in state['orders'] if o['order_number'] == order.order_number), None)
    if placed_order:
        prewarm_receipt_media_async(placed_order, render_order_receipt_pdf)
    return JsonResponse({'ok': True, 'order': placed_order, 'state': state})


@require_POST
@pos_login_required(api=True)
def api_confirm_got_it(request):
    """
    Triggered when POS staff (Admin or Cashier) clicks 'Got It' on incoming Customer App order popup.

    Keeps new orders at Step 1 ('Order Received') so kitchen staff advance steps manually on the
    tracker, and dispatches WhatsApp order confirmation (via Meta Cloud API with `wa.me` fallback).
    """
    data = _parse_json_body(request)
    raw_nums = data.get('order_numbers') or []
    order_nums = []
    for x in raw_nums:
        try:
            n = int(x)
            if n > 0 and n not in order_nums:
                order_nums.append(n)
        except (TypeError, ValueError):
            continue

    if not order_nums:
        return JsonResponse({'ok': False, 'error': 'No order numbers provided.'}, status=400)

    target_orders = list(
        Order.objects.prefetch_related('items')
        .filter(order_number__in=order_nums)
        .exclude(status='Cancelled')
    )
    by_num = {o.order_number: serialize_order_for_customer(o) for o in target_orders}
    targets = [by_num[n] for n in order_nums if n in by_num]

    if len(targets) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
            results = list(pool.map(send_whatsapp_order_confirmation_once, targets))
    else:
        results = [send_whatsapp_order_confirmation_once(t) for t in targets]

    state = build_state_payload(user=request.user)
    any_sent = any(r.get('sent') for r in results)
    return JsonResponse({
        'ok': True,
        'state': state,
        'results': results,
        'any_auto_sent': any_sent,
        'whatsapp_cloud_configured': is_whatsapp_cloud_api_configured(),
    })


@require_GET
@pos_login_required(api=True)
def api_order_receipt_pdf(request, order_number):
    order = get_object_or_404(Order.objects.prefetch_related('items'), order_number=order_number)
    ord_payload = serialize_order_for_customer(order)
    pdf_bytes = render_order_receipt_pdf(ord_payload)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="Frankie_Station_Receipt_{order.order_number}.pdf"'
    return response


@require_POST
@pos_login_required(api=True)
def api_send_receipt_whatsapp(request, order_number):
    order = get_object_or_404(Order.objects.prefetch_related('items'), order_number=order_number)
    if order.status == 'Cancelled':
        return JsonResponse({'ok': False, 'error': 'Cannot send receipt for a cancelled order.'}, status=400)
    ord_payload = serialize_order_for_customer(order)
    result = send_whatsapp_order_receipt_pdf_once(ord_payload, render_order_receipt_pdf)
    return JsonResponse({
        'ok': True,
        'result': result,
        'pdf_url': f'/api/orders/{order.order_number}/receipt.pdf',
        'whatsapp_cloud_configured': is_whatsapp_cloud_api_configured(),
    })


@require_POST
@pos_login_required(api=True)
def api_mark_order_ready(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    if order.status == 'Preparing':
        order.status = 'Completed'
        order.tracker_step = 5
        order.save(update_fields=['status', 'tracker_step'])
        push_order_to_cloud_async(order.id)
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_login_required(api=True)
def api_cancel_order(request, order_number):
    order_obj = Order.objects.filter(order_number=order_number).first()
    if order_obj and not is_user_admin(request.user) and order_obj.status != 'Preparing':
        return JsonResponse(
            {'ok': False, 'error': 'Only Admins can cancel completed orders.'},
            status=403,
        )
    try:
        order = cancel_pos_order_atomic(
            order_number=order_number,
            require_step_one=False,
            log_title=f'Order #{order_number} Cancelled & Refunded',
        )
    except OrderActionError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=exc.status_code)

    push_order_to_cloud_async(order.id)
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_login_required(api=True)
def api_update_tracker_step(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    data = _parse_json_body(request)

    if order.status == 'Cancelled':
        return JsonResponse({'ok': False, 'error': 'Cannot update steps of a cancelled order.'}, status=400)

    updated_fields = []
    if 'customer_note' in data:
        order.customer_note = str(data.get('customer_note') or '').strip()
        updated_fields.append('customer_note')

    if 'tracker_step' in data:
        try:
            step = int(data.get('tracker_step'))
        except (TypeError, ValueError):
            return JsonResponse({'ok': False, 'error': 'Invalid tracker step.'}, status=400)
        if step < 1 or step > 5:
            return JsonResponse({'ok': False, 'error': 'Tracker step must be between 1 and 5.'}, status=400)
        order.tracker_step = step
        order.status = 'Completed' if step == 5 else 'Preparing'
        updated_fields.extend(['tracker_step', 'status'])

    if updated_fields:
        order.save(update_fields=list(dict.fromkeys(updated_fields)))
        push_order_to_cloud_async(order.id)

    state = build_state_payload(user=request.user)
    updated_order = next((o for o in state['orders'] if o['order_number'] == order.order_number), None)
    return JsonResponse({'ok': True, 'order': updated_order, 'state': state})


@require_GET
@pos_login_required(api=True)
def api_sales_report(request):
    report = build_sales_report_payload(request.GET)
    return JsonResponse({'ok': True, 'report': report})


@require_GET
@pos_login_required(api=True)
def api_export_sales_report_excel(request):
    report = build_sales_report_payload(request.GET)
    xlsx_bytes = build_sales_report_xlsx(report)
    period = report['filters'].get('period') or 'report'
    date_tag = report['filters'].get('date') or timezone.localdate().isoformat()
    filename = f'frankie-station-sales-{period}-{date_tag}.xlsx'
    response = HttpResponse(
        xlsx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@require_GET
@pos_login_required(api=True)
def api_payments_report(request):
    payments = build_payments_report_payload(request.GET)
    return JsonResponse({'ok': True, 'payments': payments})


@require_GET
@pos_login_required(api=True)
def api_export_payments_excel(request):
    payments = build_payments_report_payload(request.GET)
    xlsx_bytes = build_payments_report_xlsx(payments)
    period = payments['filters'].get('period') or 'report'
    date_tag = payments['filters'].get('date') or timezone.localdate().isoformat()
    filename = f'frankie-station-payments-{period}-{date_tag}.xlsx'
    response = HttpResponse(
        xlsx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@require_GET
@pos_admin_required
def api_export_orders_csv(request):
    _ensure_seeded()
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="frankie-station-orders.csv"'

    writer = csv.writer(response)
    writer.writerow(
        ['Order #', 'Time', 'Order Type', 'Customer / Note', 'Items', 'Subtotal (INR)', 'GST 5% (INR)', 'Total (INR)', 'Status']
    )

    for o in Order.objects.prefetch_related('items').order_by('-order_number'):
        items_str = ', '.join(f'{it.quantity}x {it.frankie_name}' for it in o.items.all())
        writer.writerow([
            f'#{o.order_number}',
            o.time_label,
            o.order_type,
            o.customer_note or o.order_type,
            items_str,
            o.subtotal,
            o.gst,
            o.total,
            o.status,
        ])
    return response


@require_POST
@pos_admin_required
def api_save_variety(request):
    variety_id = request.POST.get('id') or ''
    name = (request.POST.get('name') or '').strip()
    category = (request.POST.get('category') or 'Veg').strip()
    price_raw = request.POST.get('selling_price') or '110'
    image_url = (request.POST.get('image_url') or '').strip()
    clear_image = request.POST.get('clear_image') == 'true'
    ingredients_raw = request.POST.get('ingredient_ids') or '[]'

    if not name:
        return JsonResponse({'ok': False, 'error': 'Frankie name is required.'}, status=400)

    try:
        selling_price = max(1, int(float(price_raw)))
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Invalid selling price.'}, status=400)

    try:
        selected_ids = [int(x) for x in json.loads(ingredients_raw)]
    except (ValueError, TypeError):
        selected_ids = []

    with transaction.atomic():
        if variety_id:
            variety = get_object_or_404(FrankieVariety, pk=int(variety_id))
            variety.name = name
            variety.category = category
            variety.selling_price = selling_price
        else:
            max_order = FrankieVariety.objects.order_by('-display_order').values_list('display_order', flat=True).first() or 0
            variety = FrankieVariety(
                name=name,
                category=category,
                selling_price=selling_price,
                display_order=max_order + 1,
            )

        uploaded_file = request.FILES.get('image_file')
        if clear_image:
            variety.image_url = ''
            variety.image_file = None
        if uploaded_file:
            variety.image_file = uploaded_file
            variety.image_url = ''
        elif image_url:
            variety.image_url = image_url
            variety.image_file = None

        variety.save()

        existing_qty = {ri.ingredient_id: ri.quantity for ri in variety.recipe_items.all()}
        variety.recipe_items.all().delete()
        valid_ings = Ingredient.objects.in_bulk(selected_ids)
        for idx, iid in enumerate(selected_ids, start=1):
            ing = valid_ings.get(iid)
            if not ing:
                continue
            default_qty = existing_qty.get(iid, 0.02 if (ing.unit or '').lower() in ('kg', 'l') else 1.0)
            RecipeItem.objects.create(
                frankie=variety,
                ingredient=ing,
                quantity=default_qty,
                display_order=idx,
            )

    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'variety_id': variety.id, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_delete_variety(request, variety_id):
    variety = get_object_or_404(FrankieVariety, pk=variety_id)
    variety.delete()
    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_update_recipe_item(request, frankie_id):
    data = _parse_json_body(request)
    ingredient_id = data.get('ingredient_id')
    qty_raw = data.get('quantity')

    variety = get_object_or_404(FrankieVariety, pk=frankie_id)
    ingredient = get_object_or_404(Ingredient, pk=ingredient_id)
    try:
        qty = float(qty_raw)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Quantity must be a valid number.'}, status=400)

    if qty <= 0:
        return JsonResponse({'ok': False, 'error': 'Quantity must be greater than zero.'}, status=400)

    ri = RecipeItem.objects.filter(frankie=variety, ingredient=ingredient).first()
    if ri:
        ri.quantity = round(qty, 4)
        ri.save(update_fields=['quantity'])
    else:
        max_ord = variety.recipe_items.order_by('-display_order').values_list('display_order', flat=True).first() or 0
        RecipeItem.objects.create(
            frankie=variety,
            ingredient=ingredient,
            quantity=round(qty, 4),
            display_order=max_ord + 1,
        )

    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_remove_recipe_item(request, frankie_id):
    data = _parse_json_body(request)
    ingredient_id = data.get('ingredient_id')
    variety = get_object_or_404(FrankieVariety, pk=frankie_id)
    RecipeItem.objects.filter(frankie=variety, ingredient_id=ingredient_id).delete()
    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_create_ingredient(request):
    data = _parse_json_body(request)
    name = (data.get('name') or '').strip()
    category = (data.get('category') or 'Roti').strip()
    unit = (data.get('unit') or 'pcs').strip()
    supplier = (data.get('supplier') or 'Local Supplier').strip()

    if not name:
        return JsonResponse({'ok': False, 'error': 'Ingredient name is required.'}, status=400)

    try:
        current_stock = max(0.0, float(data.get('current_stock') or 0))
        target_stock = max(1.0, float(data.get('target_stock') or 100))
        min_alert = max(0.0, float(data.get('min_alert') or 10))
        cost_per_unit = max(0.0, float(data.get('cost_per_unit') or 0))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Invalid numeric stock values.'}, status=400)

    with transaction.atomic():
        max_ord = Ingredient.objects.order_by('-display_order').values_list('display_order', flat=True).first() or 0
        ing = Ingredient.objects.create(
            name=name,
            category=category,
            unit=unit,
            current_stock=round(current_stock, 4),
            target_stock=round(target_stock, 4),
            min_alert=round(min_alert, 4),
            cost_per_unit=round(cost_per_unit, 4),
            supplier=supplier,
            display_order=max_ord + 1,
        )
        StockLog.objects.create(
            log_type='Restock',
            title=f'Added New Ingredient: {ing.name}',
            description=f'Initial stock {format_num(ing.current_stock)}{ing.unit} from {ing.supplier or "Supplier"}',
            time_label=_now_time_label(),
        )

    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_adjust_ingredient(request, ingredient_id):
    data = _parse_json_body(request)
    action = data.get('action')
    note = (data.get('note') or '').strip()

    try:
        qty = float(data.get('quantity') or 0)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Invalid quantity.'}, status=400)

    with transaction.atomic():
        ing = get_object_or_404(Ingredient.objects.select_for_update(), pk=ingredient_id)
        meta = _get_or_create_meta(for_update=True)
        time_lbl = _now_time_label()

        if action == 'add':
            if qty <= 0:
                return JsonResponse({'ok': False, 'error': 'Restock quantity must be positive.'}, status=400)
            ing.current_stock = round(ing.current_stock + qty, 4)
            ing.save(update_fields=['current_stock'])
            StockLog.objects.create(
                log_type='Restock',
                title=f'Restocked {ing.name}',
                description=f'Added {format_num(qty)}{ing.unit} ({note or ing.supplier or "Vendor Delivery"})',
                time_label=time_lbl,
            )
        elif action == 'waste':
            if qty <= 0:
                return JsonResponse({'ok': False, 'error': 'Waste quantity must be positive.'}, status=400)
            actual_waste = min(qty, ing.current_stock)
            loss_val = actual_waste * ing.cost_per_unit
            ing.current_stock = max(0.0, round(ing.current_stock - actual_waste, 4))
            ing.save(update_fields=['current_stock'])
            meta.wastage_loss = round(meta.wastage_loss + loss_val, 4)
            meta.save(update_fields=['wastage_loss'])
            StockLog.objects.create(
                log_type='Waste',
                title=f'Wastage Logged: {ing.name}',
                description=f'Deducted {format_num(actual_waste)}{ing.unit} ({note or "Prep / Spoilage"}) • Loss ₹{round_half_up(loss_val)}',
                time_label=time_lbl,
                cost_impact=loss_val,
            )
        elif action == 'count':
            if qty < 0:
                return JsonResponse({'ok': False, 'error': 'Physical count cannot be negative.'}, status=400)
            diff = qty - ing.current_stock
            loss_val = max(0.0, -diff) * ing.cost_per_unit
            ing.current_stock = round(qty, 4)
            ing.save(update_fields=['current_stock'])
            if loss_val > 0:
                meta.wastage_loss = round(meta.wastage_loss + loss_val, 4)
                meta.save(update_fields=['wastage_loss'])
            sign = '+' if diff > 0 else ''
            StockLog.objects.create(
                log_type='Count',
                title=f'Shelf Count Reconciled: {ing.name}',
                description=(
                    f'Updated count to {format_num(qty)}{ing.unit} (Variance: {sign}{format_num(diff)}{ing.unit})'
                    + (f' • {note}' if note else '')
                ),
                time_label=time_lbl,
                cost_impact=loss_val,
            )
        else:
            return JsonResponse({'ok': False, 'error': 'Unsupported stock action.'}, status=400)

    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_restock_all_below_target(request):
    with transaction.atomic():
        items = list(Ingredient.objects.select_for_update().all())
        restocked = []
        for ing in items:
            if ing.current_stock < ing.target_stock:
                added = ing.target_stock - ing.current_stock
                ing.current_stock = ing.target_stock
                ing.save(update_fields=['current_stock'])
                restocked.append((ing, added))
        if restocked:
            StockLog.objects.create(
                log_type='Restock',
                title='Bulk Vendor Restock Completed',
                description=build_deduction_text(restocked, 'Restocked'),
                time_label=_now_time_label(),
            )
    push_menu_to_cloud()
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


@require_POST
@pos_admin_required
def api_reset_demo(request):
    seed_demo_data(force=True)
    reset_cloud_orders_for_new_epoch()
    push_menu_to_cloud()
    push_tracker_snapshot_to_cloud(force=True)
    return JsonResponse({'ok': True, 'state': build_state_payload(user=request.user)})


# ==================== DIRECT CUSTOMER APP API (WITH FIREBASE AUTH + CORS) ====================
def _cors_json(payload, status=200):
    resp = JsonResponse(payload, status=status)
    resp['Access-Control-Allow-Origin'] = '*'
    resp['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    resp['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    return resp


def _cors_preflight():
    resp = HttpResponse(status=204)
    resp['Access-Control-Allow-Origin'] = '*'
    resp['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    resp['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    resp['Access-Control-Max-Age'] = '600'
    return resp


def _authorize_customer_request(request):
    """
    Authorize a direct Customer App request either via existing authenticated Django session
    OR cryptographic Firebase Bearer ID token.
    """
    if request.user.is_authenticated:
        return {
            'uid': getattr(getattr(request.user, 'staff_profile', None), 'firebase_uid', str(request.user.id)),
            'email': request.user.email or '',
            'name': request.user.get_full_name() or request.user.username,
        }, None

    auth_header = (request.META.get('HTTP_AUTHORIZATION') or '').strip()
    if auth_header.lower().startswith('bearer '):
        token = auth_header[7:].strip()
        try:
            decoded = verify_firebase_token(token)
            return decoded, None
        except (FirebaseConfigError, FirebaseTokenError) as exc:
            return None, _cors_json({'ok': False, 'error': str(exc)}, status=401)

    return None, _cors_json({'ok': False, 'error': 'Customer authentication required.'}, status=401)


@csrf_exempt
@require_http_methods(['GET', 'OPTIONS'])
def customer_api_menu(request):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    _, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp
    _ensure_seeded()
    return _cors_json({'ok': True, 'menu': serialize_customer_menu()})


@csrf_exempt
@require_http_methods(['POST', 'OPTIONS'])
def customer_api_place_order(request):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    decoded, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp
    _ensure_seeded()

    data = _parse_json_body(request)
    cust_name = str(data.get('customer_name') or decoded.get('name') or '').strip()
    if not cust_name:
        return _cors_json({'ok': False, 'error': 'Please enter your name so we can call out your order token.'}, status=400)

    cust_phone = str(data.get('customer_phone') or '').strip()
    table_or_note = str(data.get('table_or_note') or '').strip()
    parts = [p for p in (cust_name, cust_phone, table_or_note) if p]
    combined_note = ' • '.join(parts)[:200]
    ext_ref = str(data.get('client_order_id') or '').strip()[:120] or None
    pay_method = str(data.get('payment_method') or 'Cash on Delivery').strip()[:80] or 'Cash on Delivery'

    try:
        order, _ = create_pos_order_atomic(
            items=data.get('items') or [],
            order_type=(data.get('order_type') or 'Takeaway / Parcel').strip(),
            customer_note=combined_note,
            source='Customer App',
            external_ref=ext_ref,
            log_suffix=' (Customer App)',
            payment_method=pay_method,
        )
    except OrderActionError as exc:
        return _cors_json({'ok': False, 'code': exc.code, 'error': str(exc)}, status=exc.status_code)

    push_order_to_cloud_async(order.id, sync_menu=True)
    dispatch_customer_app_confirmation_async(order.order_number)
    return _cors_json({
        'ok': True,
        'order': serialize_order_for_customer(order),
        'menu': serialize_customer_menu(),
    })


@csrf_exempt
@require_http_methods(['POST', 'OPTIONS'])
def customer_api_feedback(request):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    decoded, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp

    data = _parse_json_body(request)
    try:
        rating = max(1, min(5, int(float(data.get('rating') or 5))))
    except (TypeError, ValueError):
        rating = 5
    try:
        raw_ord = int(data.get('order_number') or 0)
    except (TypeError, ValueError):
        raw_ord = 0
    order_num = raw_ord if raw_ord > 0 else None

    ext_ref = str(data.get('client_feedback_id') or '').strip()[:120] or None
    cust_name = str(data.get('customer_name') or decoded.get('name') or 'Customer').strip()[:150] or 'Customer'
    cust_phone = str(data.get('customer_phone') or '').strip()[:40]
    cust_email = str(data.get('customer_email') or decoded.get('email') or '').strip()[:254]
    comment = str(data.get('comment') or '').strip()[:1000]
    source = str(data.get('source') or 'Customer App').strip()[:40] or 'Customer App'
    date_lbl = str(data.get('date_label') or '').strip()[:40] or timezone.localtime().strftime('%d %b %Y, %I:%M %p').lstrip('0')

    defaults = {
        'customer_name': cust_name,
        'customer_phone': cust_phone,
        'customer_email': cust_email,
        'rating': rating,
        'comment': comment,
        'order_number': order_num,
        'source': source,
        'date_label': date_lbl,
    }
    if ext_ref:
        fb, _ = CustomerFeedback.objects.get_or_create(external_ref=ext_ref, defaults=defaults)
    else:
        fb = CustomerFeedback.objects.create(**defaults)

    return _cors_json({
        'ok': True,
        'feedback': {
            'id': fb.id,
            'customer_name': fb.customer_name,
            'customer_phone': fb.customer_phone,
            'rating': fb.rating,
            'comment': fb.comment,
            'order_number': fb.order_number,
            'source': fb.source,
            'date_label': fb.date_label,
        },
    })


@csrf_exempt
@require_http_methods(['GET', 'OPTIONS'])
def customer_api_orders_lookup(request):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    decoded, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp
    _ensure_seeded()

    q = (request.GET.get('q') or '').strip()
    nums_raw = (request.GET.get('numbers') or '').strip()
    nums = []
    for tok in nums_raw.split(','):
        tok = tok.strip().lstrip('#')
        if tok.isdigit():
            nums.append(int(tok))

    qs = Order.objects.prefetch_related('items').order_by('-order_number')
    if q:
        q_clean = q.lstrip('#')
        if q_clean.isdigit():
            qs = qs.filter(order_number=int(q_clean))
        else:
            qs = qs.filter(customer_note__icontains=q)
    elif nums:
        qs = qs.filter(order_number__in=nums)
    else:
        user_email = str(decoded.get('email') or '').strip()
        qs = qs.filter(customer_note__icontains=user_email) if user_email else Order.objects.none()

    return _cors_json({
        'ok': True,
        'orders': [serialize_order_for_customer(o) for o in qs[:30]],
    })


@csrf_exempt
@require_http_methods(['GET', 'OPTIONS'])
def customer_api_order_detail(request, order_number):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    _, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp
    order = Order.objects.prefetch_related('items').filter(order_number=order_number).first()
    if not order:
        return _cors_json({'ok': False, 'error': f'Order #{order_number} was not found.'}, status=404)
    return _cors_json({'ok': True, 'order': serialize_order_for_customer(order)})


@csrf_exempt
@require_http_methods(['POST', 'OPTIONS'])
def customer_api_cancel_order(request, order_number):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    _, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp
    try:
        order = cancel_pos_order_atomic(
            order_number=order_number,
            allow_completed=False,
            log_title=f'Order #{order_number} Cancelled (Customer App)',
        )
    except OrderActionError as exc:
        payload = {'ok': False, 'code': exc.code, 'error': str(exc)}
        if exc.order is not None:
            payload['order'] = serialize_order_for_customer(exc.order)
        return _cors_json(payload, status=exc.status_code)

    push_order_to_cloud_async(order.id, sync_menu=True)
    dispatch_customer_app_confirmation_async(order.order_number)
    return _cors_json({
        'ok': True,
        'order': serialize_order_for_customer(order),
        'menu': serialize_customer_menu(),
    })


@csrf_exempt
@require_http_methods(['POST', 'OPTIONS'])
def customer_api_feedback(request):
    if request.method == 'OPTIONS':
        return _cors_preflight()
    decoded, err_resp = _authorize_customer_request(request)
    if err_resp:
        return err_resp

    data = _parse_json_body(request)
    try:
        rating = max(1, min(5, int(float(data.get('rating') or 5))))
    except (TypeError, ValueError):
        rating = 5
    try:
        raw_ord = int(data.get('order_number') or 0)
    except (TypeError, ValueError):
        raw_ord = 0
    order_num = raw_ord if raw_ord > 0 else None

    ext_ref = str(data.get('client_feedback_id') or '').strip()[:120] or None
    cust_name = str(data.get('customer_name') or decoded.get('name') or 'Customer').strip()[:150] or 'Customer'
    cust_phone = str(data.get('customer_phone') or '').strip()[:40]
    cust_email = str(data.get('customer_email') or decoded.get('email') or '').strip()[:254]
    comment = str(data.get('comment') or '').strip()[:1000]
    source = str(data.get('source') or 'Customer App').strip()[:40] or 'Customer App'
    date_lbl = str(data.get('date_label') or '').strip()[:40] or timezone.localtime().strftime('%d %b %Y, %I:%M %p').lstrip('0')

    defaults = {
        'customer_name': cust_name,
        'customer_phone': cust_phone,
        'customer_email': cust_email,
        'rating': rating,
        'comment': comment,
        'order_number': order_num,
        'source': source,
        'date_label': date_lbl,
    }
    if ext_ref:
        fb, _ = CustomerFeedback.objects.get_or_create(external_ref=ext_ref, defaults=defaults)
    else:
        fb = CustomerFeedback.objects.create(**defaults)

    return _cors_json({
        'ok': True,
        'feedback': {
            'id': fb.id,
            'customer_name': fb.customer_name,
            'customer_phone': fb.customer_phone,
            'rating': fb.rating,
            'comment': fb.comment,
            'order_number': fb.order_number,
            'source': fb.source,
            'date_label': fb.date_label,
        },
    })
