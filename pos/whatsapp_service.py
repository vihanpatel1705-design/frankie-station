"""WhatsApp Order Confirmation & Receipt PDF dispatch helpers for POS."""

import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

try:
    import requests as _requests
except ImportError:  # pragma: no cover
    _requests = None

logger = logging.getLogger(__name__)

_ORIG_URLOPEN = urllib.request.urlopen
_SESSION_LOCK = threading.Lock()
_HTTP_SESSION = None
_UNAVAILABLE_TPL_LOCK = threading.Lock()
_UNAVAILABLE_TPL_UNTIL = {}
_TPL_COOLDOWN_SEC = 45.0
_MEDIA_CACHE_LOCK = threading.Lock()
_MEDIA_ID_CACHE = {}
_MEDIA_CACHE_TTL = 240.0
_DISPATCH_LOCKS_GUARD = threading.Lock()
_DISPATCH_LOCKS = {}


def _get_dispatch_lock(kind, order_number):
    key = (str(kind), int(order_number or 0))
    with _DISPATCH_LOCKS_GUARD:
        lock = _DISPATCH_LOCKS.get(key)
        if lock is None:
            if len(_DISPATCH_LOCKS) > 512:
                _DISPATCH_LOCKS.clear()
            lock = threading.Lock()
            _DISPATCH_LOCKS[key] = lock
        return lock


def _get_cached_media_id(order_number, pdf_len):
    if 'test' in sys.argv or urllib.request.urlopen is not _ORIG_URLOPEN:
        return ''
    key = (int(order_number or 0), int(pdf_len or 0))
    now = time.monotonic()
    with _MEDIA_CACHE_LOCK:
        entry = _MEDIA_ID_CACHE.get(key)
        if entry and entry[1] > now:
            return entry[0]
        _MEDIA_ID_CACHE.pop(key, None)
    return ''


def _set_cached_media_id(order_number, pdf_len, media_id):
    if 'test' in sys.argv or urllib.request.urlopen is not _ORIG_URLOPEN or not media_id:
        return
    key = (int(order_number or 0), int(pdf_len or 0))
    with _MEDIA_CACHE_LOCK:
        if len(_MEDIA_ID_CACHE) > 24:
            _MEDIA_ID_CACHE.clear()
        _MEDIA_ID_CACHE[key] = (str(media_id), time.monotonic() + _MEDIA_CACHE_TTL)


def _get_keepalive_session():
    global _HTTP_SESSION
    if _requests is None or 'test' in sys.argv:
        return None
    if urllib.request.urlopen is not _ORIG_URLOPEN:
        return None
    if _HTTP_SESSION is None:
        with _SESSION_LOCK:
            if _HTTP_SESSION is None:
                _HTTP_SESSION = _requests.Session()
    return _HTTP_SESSION


def _is_tpl_on_cooldown(tpl_name):
    if 'test' in sys.argv or urllib.request.urlopen is not _ORIG_URLOPEN or not tpl_name:
        return False
    with _UNAVAILABLE_TPL_LOCK:
        exp = _UNAVAILABLE_TPL_UNTIL.get(tpl_name, 0.0)
        return time.monotonic() < exp


def _mark_tpl_cooldown(tpl_name):
    if 'test' in sys.argv or urllib.request.urlopen is not _ORIG_URLOPEN or not tpl_name:
        return
    with _UNAVAILABLE_TPL_LOCK:
        _UNAVAILABLE_TPL_UNTIL[tpl_name] = time.monotonic() + _TPL_COOLDOWN_SEC


def _clear_tpl_cooldown(tpl_name):
    if not tpl_name:
        return
    with _UNAVAILABLE_TPL_LOCK:
        _UNAVAILABLE_TPL_UNTIL.pop(tpl_name, None)

DEFAULT_CUSTOMER_APP_BASE_URL = 'https://frankie-station-dc4a1.web.app'


def get_customer_app_base_url():
    base = (os.environ.get('CUSTOMER_APP_BASE_URL') or DEFAULT_CUSTOMER_APP_BASE_URL).strip()
    return base.rstrip('/') or DEFAULT_CUSTOMER_APP_BASE_URL


def build_track_url(order_number):
    return f'{get_customer_app_base_url()}/orders/{int(order_number)}/track/'


def extract_indian_mobile(raw_text):
    """Extract normalized 12-digit India WhatsApp number ('91XXXXXXXXXX') or ''."""
    text = str(raw_text or '')
    for m in re.finditer(r'(?<!\d)(?:\+?91[\s-]*)?([6-9]\d{9})(?!\d)', text):
        return '91' + m.group(1)
    for m in re.finditer(r'(?<!\d)(?:\+?91[\s-]*)?(\d{10})(?!\d)', text):
        return '91' + m.group(1)
    digits = re.sub(r'\D+', '', text)
    if len(digits) == 10:
        return '91' + digits
    if len(digits) == 12 and digits.startswith('91'):
        return digits
    return ''


def _extract_customer_name(order):
    note = str(order.get('customer_note') or order.get('customer_display') or '').strip()
    if note:
        first = note.split('•', 1)[0].strip()
        if first and not re.match(r'^(\+?91[\s-]*)?\d{10}$', first):
            return first
    name = str(order.get('customer_name') or '').strip()
    return name or 'Customer'


def _format_items_summary(order):
    items = order.get('items') or []
    parts = []
    for it in items:
        qty = int(it.get('quantity') or 1)
        fname = str(it.get('frankie_name') or 'Frankie').strip()
        spice = str(it.get('spice_level') or 'Medium').strip()
        cnote = str(it.get('custom_note') or '').strip()
        extra = ', '.join(p for p in (spice if spice and spice != 'Medium' else '', cnote) if p)
        parts.append(f'{qty}x {fname} ({extra})' if extra else f'{qty}x {fname}')
    return ', '.join(parts) or str(order.get('items_summary') or 'Fresh Frankie Order')


def build_whatsapp_confirmation_text(order, include_track_url=False):
    order_number = int(order.get('order_number') or 0)
    cust_name = _extract_customer_name(order)
    order_type = str(order.get('order_type') or 'Takeaway / Parcel').strip() or 'Takeaway / Parcel'
    total = int(order.get('total') or 0)
    items_str = _format_items_summary(order)
    lines = [
        f'Namaste {cust_name} 🙏,',
        '',
        "We're excited to let you know that your order is received & confirmed! 🎉",
        '',
        f'• Order ID: #{order_number} • {order_type}',
        f'• Items: {items_str} • Total: ₹{total}',
        '',
        'Frankie Station assures you that you will get the best, freshest food! 🌯🔥',
        '',
        'If you have any questions, feel free to reach out to us anytime. 😊',
    ]
    if include_track_url:
        lines.extend([
            '',
            'Track Order:',
            build_track_url(order_number),
        ])
    lines.extend([
        '',
        'With care and warmth,',
        'Frankie Station',
    ])
    return '\n'.join(lines)


def build_wa_me_url(order):
    phone_91 = extract_indian_mobile(order.get('customer_phone') or order.get('customer_note') or order.get('customer_display') or '')
    prefix = f'https://wa.me/{phone_91}' if phone_91 else 'https://wa.me/'
    return f'{prefix}?text={urllib.parse.quote(build_whatsapp_confirmation_text(order, include_track_url=False), safe="")}'


def build_whatsapp_receipt_caption(order):
    """Order-received WhatsApp message paired with Receipt PDF (never includes Track Order link)."""
    order_number = int(order.get('order_number') or 0)
    cust_name = _extract_customer_name(order)
    order_type = str(order.get('order_type') or 'Takeaway / Parcel').strip() or 'Takeaway / Parcel'
    total = int(order.get('total') or 0)
    items_str = _format_items_summary(order)
    if len(items_str) > 220:
        items_str = items_str[:217].rstrip() + '...'
    lines = [
        f'Namaste {cust_name} 🙏,',
        '',
        "We're excited to let you know that your order is received & confirmed! 🎉",
        '',
        f'• Order ID: #{order_number} • {order_type}',
        f'• Items: {items_str} • Total: ₹{total}',
        '',
        'Frankie Station assures you that you will get the best, freshest food! 🌯🔥',
        '',
        'Please find your official Receipt PDF attached with this message. 🧾',
        'If you have any questions, feel free to reach out to us anytime. 😊',
        '',
        'With care and warmth,',
        'Frankie Station',
    ]
    return '\n'.join(lines)


def build_wa_me_receipt_url(order):
    phone_91 = extract_indian_mobile(order.get('customer_phone') or order.get('customer_note') or order.get('customer_display') or '')
    prefix = f'https://wa.me/{phone_91}' if phone_91 else 'https://wa.me/'
    return f'{prefix}?text={urllib.parse.quote(build_whatsapp_receipt_caption(order), safe="")}'


def is_whatsapp_cloud_api_configured():
    phone_id = (os.environ.get('WHATSAPP_PHONE_NUMBER_ID') or '').strip()
    token = (os.environ.get('WHATSAPP_ACCESS_TOKEN') or '').strip()
    return bool(phone_id and token)


def _extract_meta_http_error(exc):
    err_msg = f'Meta API HTTP {exc.code}'
    try:
        err_body = json.loads(exc.read().decode('utf-8') or '{}')
        meta_err = (err_body.get('error') or {}) if isinstance(err_body, dict) else {}
        if isinstance(meta_err, dict) and meta_err.get('message'):
            err_msg = str(meta_err.get('message'))[:180]
    except Exception:
        pass
    return err_msg


def _post_graph_json(phone_id, token, payload, order_number, phone_91, wa_url):
    url = f'https://graph.facebook.com/v20.0/{urllib.parse.quote(phone_id)}/messages'
    raw_bytes = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
    }
    sess = _get_keepalive_session()
    if sess is not None:
        try:
            resp = sess.post(url, data=raw_bytes, headers=headers, timeout=6)
            if 200 <= resp.status_code < 300:
                body = resp.json() if resp.content else {}
                return {
                    'order_number': order_number,
                    'sent': True,
                    'status': 'sent',
                    'reason': 'sent',
                    'phone': phone_91,
                    'wa_url': wa_url,
                    'response': body,
                }
            err_msg = f'Meta API HTTP {resp.status_code}'
            try:
                meta_err = (resp.json().get('error') or {})
                if isinstance(meta_err, dict) and meta_err.get('message'):
                    err_msg = str(meta_err.get('message'))[:180]
            except Exception:
                pass
            logger.warning('WhatsApp Cloud API HTTP error %s for order #%s: %s', resp.status_code, order_number, err_msg)
            return {
                'order_number': order_number,
                'sent': False,
                'status': 'error',
                'reason': f'http_{resp.status_code}',
                'detail': err_msg,
                'phone': phone_91,
                'wa_url': wa_url,
            }
        except Exception as exc:
            logger.warning('WhatsApp Cloud API error for order #%s: %s', order_number, exc)
            return {
                'order_number': order_number,
                'sent': False,
                'status': 'error',
                'reason': str(exc),
                'detail': str(exc)[:180],
                'phone': phone_91,
                'wa_url': wa_url,
            }

    req = urllib.request.Request(url, data=raw_bytes, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = json.loads(resp.read().decode('utf-8') or '{}')
            return {
                'order_number': order_number,
                'sent': True,
                'status': 'sent',
                'reason': 'sent',
                'phone': phone_91,
                'wa_url': wa_url,
                'response': body,
            }
    except urllib.error.HTTPError as exc:
        err_msg = _extract_meta_http_error(exc)
        logger.warning('WhatsApp Cloud API HTTP error %s for order #%s: %s', exc.code, order_number, err_msg)
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'error',
            'reason': f'http_{exc.code}',
            'detail': err_msg,
            'phone': phone_91,
            'wa_url': wa_url,
        }
    except Exception as exc:
        logger.warning('WhatsApp Cloud API error for order #%s: %s', order_number, exc)
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'error',
            'reason': str(exc),
            'detail': str(exc)[:180],
            'phone': phone_91,
            'wa_url': wa_url,
        }


def _encode_multipart_form(fields, files):
    boundary = f'----FrankieStationBoundary{uuid.uuid4().hex}'
    parts = []
    for name, value in fields:
        parts.append(f'--{boundary}\r\n'.encode('ascii'))
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode('utf-8'))
        parts.append(f'{value}\r\n'.encode('utf-8'))
    for name, filename, content_type, data in files:
        parts.append(f'--{boundary}\r\n'.encode('ascii'))
        parts.append(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f'Content-Type: {content_type}\r\n\r\n'.encode('utf-8')
        )
        parts.append(data)
        parts.append(b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode('ascii'))
    return boundary, b''.join(parts)


def _upload_whatsapp_media_pdf(phone_id, token, pdf_bytes, filename, order_number):
    """Upload receipt PDF to Meta Cloud Media API and return (media_id, err_info)."""
    url = f'https://graph.facebook.com/v20.0/{urllib.parse.quote(phone_id)}/media'
    sess = _get_keepalive_session()
    if sess is not None:
        try:
            resp = sess.post(
                url,
                data={'messaging_product': 'whatsapp', 'type': 'application/pdf'},
                files={'file': (filename, pdf_bytes, 'application/pdf')},
                headers={'Authorization': f'Bearer {token}'},
                timeout=10,
            )
            if 200 <= resp.status_code < 300:
                parsed = resp.json() if resp.content else {}
                media_id = str(parsed.get('id') or '').strip()
                if not media_id:
                    return '', {'reason': 'missing_media_id', 'detail': 'Meta /media did not return an ID.'}
                return media_id, None
            err_msg = f'Meta API HTTP {resp.status_code}'
            try:
                meta_err = (resp.json().get('error') or {})
                if isinstance(meta_err, dict) and meta_err.get('message'):
                    err_msg = str(meta_err.get('message'))[:180]
            except Exception:
                pass
            logger.warning('WhatsApp Media upload HTTP error %s for order #%s: %s', resp.status_code, order_number, err_msg)
            return '', {'reason': f'media_http_{resp.status_code}', 'detail': err_msg}
        except Exception as exc:
            logger.warning('WhatsApp Media upload error for order #%s: %s', order_number, exc)
            return '', {'reason': 'media_upload_failed', 'detail': str(exc)[:180]}

    boundary, body = _encode_multipart_form(
        fields=[('messaging_product', 'whatsapp'), ('type', 'application/pdf')],
        files=[('file', filename, 'application/pdf', pdf_bytes)],
    )
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': f'multipart/form-data; boundary={boundary}',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            parsed = json.loads(resp.read().decode('utf-8') or '{}')
            media_id = str(parsed.get('id') or '').strip()
            if not media_id:
                return '', {'reason': 'missing_media_id', 'detail': 'Meta /media did not return an ID.'}
            return media_id, None
    except urllib.error.HTTPError as exc:
        err_msg = _extract_meta_http_error(exc)
        logger.warning('WhatsApp Media upload HTTP error %s for order #%s: %s', exc.code, order_number, err_msg)
        return '', {'reason': f'media_http_{exc.code}', 'detail': err_msg}
    except Exception as exc:
        logger.warning('WhatsApp Media upload error for order #%s: %s', order_number, exc)
        return '', {'reason': 'media_upload_failed', 'detail': str(exc)[:180]}


def prewarm_receipt_media_async(order, pdf_fn):
    """Pre-render PDF and pre-upload to Meta /media in background while cashier views receipt."""
    if not order or 'test' in sys.argv:
        return
    phone_91 = extract_indian_mobile(order.get('customer_phone') or order.get('customer_note') or order.get('customer_display') or '')
    phone_id = (os.environ.get('WHATSAPP_PHONE_NUMBER_ID') or '').strip()
    token = (os.environ.get('WHATSAPP_ACCESS_TOKEN') or '').strip()
    if not phone_91 or not phone_id or not token:
        threading.Thread(target=lambda: pdf_fn(order), daemon=True).start()
        return

    def _worker():
        try:
            pdf_bytes = pdf_fn(order)
            order_number = int(order.get('order_number') or 0)
            if _get_cached_media_id(order_number, len(pdf_bytes)):
                return
            filename = f'Frankie_Station_Receipt_{order_number}.pdf'
            media_id, _ = _upload_whatsapp_media_pdf(phone_id, token, pdf_bytes, filename, order_number)
            if media_id:
                _set_cached_media_id(order_number, len(pdf_bytes), media_id)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def send_whatsapp_order_confirmation(order):
    """
    Send order confirmation from Frankie Station using Meta WhatsApp Business Cloud API when configured.

    Sends the order confirmation message WITHOUT any 'Track Order' button or link:
    - Uses optional buttonless `WHATSAPP_CONFIRM_TEMPLATE_NAME` when set, OR
    - Sends a clean plain-text Cloud API WhatsApp confirmation message.
    Never raises; returns dict summarizing dispatch result (`sent`, `status`, `reason`, `phone`, `wa_url`).
    """
    phone_91 = extract_indian_mobile(order.get('customer_phone') or order.get('customer_note') or order.get('customer_display') or '')
    wa_url = build_wa_me_url(order)
    order_number = int(order.get('order_number') or 0)
    if not phone_91:
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'skipped',
            'reason': 'no_customer_phone',
            'phone': '',
            'wa_url': wa_url,
        }

    phone_id = (os.environ.get('WHATSAPP_PHONE_NUMBER_ID') or '').strip()
    token = (os.environ.get('WHATSAPP_ACCESS_TOKEN') or '').strip()
    if not phone_id or not token:
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'skipped',
            'reason': 'whatsapp_api_not_configured',
            'phone': phone_91,
            'wa_url': wa_url,
        }

    cust_name = _extract_customer_name(order)
    total = int(order.get('total') or 0)
    items_str = _format_items_summary(order)
    if len(items_str) > 220:
        items_str = items_str[:217].rstrip() + '...'
    template_name = (os.environ.get('WHATSAPP_CONFIRM_TEMPLATE_NAME') or '').strip()
    template_lang = (os.environ.get('WHATSAPP_TEMPLATE_LANG') or 'en').strip() or 'en'

    def _build_text_payload():
        return {
            'messaging_product': 'whatsapp',
            'recipient_type': 'individual',
            'to': phone_91,
            'type': 'text',
            'text': {
                'preview_url': False,
                'body': build_whatsapp_confirmation_text(order, include_track_url=False),
            },
        }

    def _post_graph(payload):
        return _post_graph_json(phone_id, token, payload, order_number, phone_91, wa_url)

    if template_name and not _is_tpl_on_cooldown(template_name):
        components = [
            {
                'type': 'body',
                'parameters': [
                    {'type': 'text', 'text': cust_name},
                    {'type': 'text', 'text': f'#{order_number}'},
                    {'type': 'text', 'text': f'{items_str} • Total ₹{total}'},
                ],
            }
        ]
        tpl_payload = {
            'messaging_product': 'whatsapp',
            'to': phone_91,
            'type': 'template',
            'template': {
                'name': template_name,
                'language': {'code': template_lang},
                'components': components,
            },
        }
        primary = _post_graph(tpl_payload)
        if primary['sent']:
            _clear_tpl_cooldown(template_name)
            return primary
        if 'template' in (primary.get('detail') or '').lower():
            _mark_tpl_cooldown(template_name)
            fallback = _post_graph(_build_text_payload())
            if fallback['sent']:
                return fallback
        return primary

    return _post_graph(_build_text_payload())


def send_whatsapp_order_receipt_pdf(order, pdf_bytes):
    """
    Send POS order-received WhatsApp confirmation + Receipt PDF (WITHOUT Track Order button).

    Uploads the generated Receipt PDF to Meta Media API and dispatches it either:
    - via optional `WHATSAPP_RECEIPT_TEMPLATE_NAME` (DOCUMENT header, no URL button), OR
    - via native `document` message containing order-received caption + attached PDF.
    Never raises; returns dict summarizing dispatch result.
    """
    phone_91 = extract_indian_mobile(order.get('customer_phone') or order.get('customer_note') or order.get('customer_display') or '')
    wa_url = build_wa_me_receipt_url(order)
    order_number = int(order.get('order_number') or 0)
    if not phone_91:
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'skipped',
            'reason': 'no_customer_phone',
            'phone': '',
            'wa_url': wa_url,
        }

    phone_id = (os.environ.get('WHATSAPP_PHONE_NUMBER_ID') or '').strip()
    token = (os.environ.get('WHATSAPP_ACCESS_TOKEN') or '').strip()
    if not phone_id or not token:
        return {
            'order_number': order_number,
            'sent': False,
            'status': 'skipped',
            'reason': 'whatsapp_api_not_configured',
            'phone': phone_91,
            'wa_url': wa_url,
        }

    filename = f'Frankie_Station_Receipt_{order_number}.pdf'
    media_id = _get_cached_media_id(order_number, len(pdf_bytes))
    if not media_id:
        media_id, media_err = _upload_whatsapp_media_pdf(phone_id, token, pdf_bytes, filename, order_number)
        if not media_id:
            return {
                'order_number': order_number,
                'sent': False,
                'status': 'error',
                'reason': (media_err or {}).get('reason') or 'media_upload_failed',
                'detail': (media_err or {}).get('detail') or 'Receipt PDF upload failed.',
                'phone': phone_91,
                'wa_url': wa_url,
            }
        _set_cached_media_id(order_number, len(pdf_bytes), media_id)

    doc_payload = {
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        'to': phone_91,
        'type': 'document',
        'document': {
            'id': media_id,
            'filename': filename,
            'caption': build_whatsapp_receipt_caption(order),
        },
    }

    receipt_tpl = (os.environ.get('WHATSAPP_RECEIPT_TEMPLATE_NAME') or '').strip()
    if receipt_tpl and not _is_tpl_on_cooldown(receipt_tpl):
        cust_name = _extract_customer_name(order)
        total = int(order.get('total') or 0)
        items_str = _format_items_summary(order)
        if len(items_str) > 220:
            items_str = items_str[:217].rstrip() + '...'
        tpl_lang = (os.environ.get('WHATSAPP_TEMPLATE_LANG') or 'en').strip() or 'en'
        tpl_payload = {
            'messaging_product': 'whatsapp',
            'to': phone_91,
            'type': 'template',
            'template': {
                'name': receipt_tpl,
                'language': {'code': tpl_lang},
                'components': [
                    {
                        'type': 'header',
                        'parameters': [
                            {'type': 'document', 'document': {'id': media_id, 'filename': filename}},
                        ],
                    },
                    {
                        'type': 'body',
                        'parameters': [
                            {'type': 'text', 'text': cust_name},
                            {'type': 'text', 'text': f'#{order_number}'},
                            {'type': 'text', 'text': f'{items_str} • Total ₹{total}'},
                        ],
                    },
                ],
            },
        }
        primary = _post_graph_json(phone_id, token, tpl_payload, order_number, phone_91, wa_url)
        if primary['sent']:
            _clear_tpl_cooldown(receipt_tpl)
            return primary
        if 'template' in (primary.get('detail') or '').lower():
            _mark_tpl_cooldown(receipt_tpl)
            fallback = _post_graph_json(phone_id, token, doc_payload, order_number, phone_91, wa_url)
            if fallback['sent']:
                return fallback
        return primary

    return _post_graph_json(phone_id, token, doc_payload, order_number, phone_91, wa_url)


def send_whatsapp_order_confirmation_once(order_payload):
    """
    Atomically send Track Order WhatsApp confirmation at most once per order.

    Prevents double messages when Customer App auto-dispatch, multiple browser tabs,
    or rapid 'Got It' clicks fire for the same order_number.
    """
    from .models import Order

    order_number = int((order_payload or {}).get('order_number') or 0)
    if not order_number:
        return send_whatsapp_order_confirmation(order_payload or {})

    phone_91 = extract_indian_mobile(
        order_payload.get('customer_phone') or order_payload.get('customer_note') or order_payload.get('customer_display') or ''
    )
    wa_url = build_wa_me_url(order_payload)
    lock = _get_dispatch_lock('confirm', order_number)
    with lock:
        row = Order.objects.filter(order_number=order_number).values('status', 'whatsapp_confirm_sent').first()
        if row:
            if row.get('status') == 'Cancelled':
                return {
                    'order_number': order_number,
                    'sent': False,
                    'status': 'skipped',
                    'reason': 'cancelled',
                    'phone': phone_91,
                    'wa_url': wa_url,
                }
            if row.get('whatsapp_confirm_sent'):
                return {
                    'order_number': order_number,
                    'sent': True,
                    'already_sent': True,
                    'status': 'already_sent',
                    'reason': 'already_sent',
                    'phone': phone_91,
                    'wa_url': wa_url,
                }

        res = send_whatsapp_order_confirmation(order_payload)
        if res.get('sent'):
            Order.objects.filter(order_number=order_number).update(whatsapp_confirm_sent=True)
        return res


def send_whatsapp_order_receipt_pdf_once(order_payload, pdf_bytes_fn):
    """Atomically send counter Receipt PDF WhatsApp message at most once per order."""
    from .models import Order

    order_number = int((order_payload or {}).get('order_number') or 0)
    phone_91 = extract_indian_mobile(
        (order_payload or {}).get('customer_phone')
        or (order_payload or {}).get('customer_note')
        or (order_payload or {}).get('customer_display')
        or ''
    )
    wa_url = build_wa_me_receipt_url(order_payload or {})
    if not order_number:
        return send_whatsapp_order_receipt_pdf(order_payload or {}, pdf_bytes_fn(order_payload or {}))

    lock = _get_dispatch_lock('receipt', order_number)
    with lock:
        row = Order.objects.filter(order_number=order_number).values('status', 'whatsapp_receipt_sent').first()
        if row:
            if row.get('status') == 'Cancelled':
                return {
                    'order_number': order_number,
                    'sent': False,
                    'status': 'skipped',
                    'reason': 'cancelled',
                    'phone': phone_91,
                    'wa_url': wa_url,
                }
            if row.get('whatsapp_receipt_sent'):
                return {
                    'order_number': order_number,
                    'sent': True,
                    'already_sent': True,
                    'status': 'already_sent',
                    'reason': 'already_sent',
                    'phone': phone_91,
                    'wa_url': wa_url,
                }

        pdf_bytes = pdf_bytes_fn(order_payload)
        res = send_whatsapp_order_receipt_pdf(order_payload, pdf_bytes)
        if res.get('sent'):
            Order.objects.filter(order_number=order_number).update(whatsapp_receipt_sent=True)
        return res


def dispatch_customer_app_confirmation_sync(order_number):
    """Load Customer App order cleanly and dispatch Track Order WhatsApp confirmation once."""
    from .models import Order
    from .order_service import serialize_order_for_customer

    ord_obj = Order.objects.prefetch_related('items').filter(order_number=order_number).first()
    if not ord_obj or ord_obj.status == 'Cancelled':
        return {'order_number': int(order_number or 0), 'sent': False, 'status': 'skipped', 'reason': 'not_found'}
    if ord_obj.whatsapp_confirm_sent:
        payload = serialize_order_for_customer(ord_obj)
        return {
            'order_number': ord_obj.order_number,
            'sent': True,
            'already_sent': True,
            'status': 'already_sent',
            'reason': 'already_sent',
            'phone': extract_indian_mobile(payload.get('customer_note') or ''),
            'wa_url': build_wa_me_url(payload),
        }
    return send_whatsapp_order_confirmation_once(serialize_order_for_customer(ord_obj))


def dispatch_customer_app_confirmation_async(order_number):
    """Immediately send Customer App Track Order confirmation in background thread."""
    if not order_number or 'test' in sys.argv:
        return False
    if not is_whatsapp_cloud_api_configured():
        return False

    def _worker():
        from django.db import close_old_connections

        close_old_connections()
        try:
            dispatch_customer_app_confirmation_sync(int(order_number))
        except Exception:
            pass
        finally:
            close_old_connections()

    threading.Thread(target=_worker, daemon=True).start()
    return True
