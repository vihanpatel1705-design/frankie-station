"""Bidirectional Firebase Cloud Firestore sync between Frankie Station POS and Customer Apps."""

from datetime import datetime, timezone as dt_timezone
import hashlib
import json
import threading
import time

from django.conf import settings
from google.cloud.firestore_v1.base_query import FieldFilter

from .firebase_auth import FirebaseConfigError, _get_firebase_app, is_firebase_web_configured
from .models import Order
from .order_service import (
    OrderActionError,
    cancel_pos_order_atomic,
    create_pos_order_atomic,
    get_or_create_meta,
    serialize_customer_menu,
    serialize_order_for_customer,
    serialize_tracker_snapshot,
)

_SYNC_LOCK = threading.Lock()
_LAST_POLL_TS = 0.0
_MENU_PUSHED_ONCE = False
_LAST_TRACKER_HASH = None
_LAST_STATUS = {
    'enabled': False,
    'state': 'idle',
    'project_id': '',
    'message': 'Checking cloud sync status...',
}

FIRESTORE_RULES_SNIPPET = """rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /station_config/{docId} {
      allow read: if request.auth != null;
      allow write: if false;
    }
    match /customer_orders/{orderId} {
      allow create: if request.auth != null
        && request.resource.data.customer_uid == request.auth.uid
        && request.resource.data.pos_synced == false
        && request.resource.data.tracker_step == 1
        && request.resource.data.status == 'Preparing';
      allow read: if request.auth != null
        && resource.data.customer_uid == request.auth.uid;
      allow update: if request.auth != null
        && resource.data.customer_uid == request.auth.uid
        && request.resource.data.customer_uid == resource.data.customer_uid
        && request.resource.data.diff(resource.data).affectedKeys()
             .hasOnly(['cancel_requested', 'cancel_requested_at', 'status'])
        && resource.data.status == 'Preparing';
    }
  }
}"""


def _now_iso():
    return datetime.now(dt_timezone.utc).isoformat()


def is_cloud_sync_enabled():
    return bool(getattr(settings, 'ENABLE_CLOUD_SYNC', False) and is_firebase_web_configured())


def get_firestore_client():
    app = _get_firebase_app()
    from firebase_admin import firestore as fb_firestore

    return fb_firestore.client(app=app)


def get_cloud_sync_status():
    project_id = (getattr(settings, 'FIREBASE_WEB_CONFIG', {}) or {}).get('projectId', '')
    if not getattr(settings, 'ENABLE_CLOUD_SYNC', False):
        return {
            'enabled': False,
            'state': 'disabled',
            'project_id': project_id,
            'message': 'Cloud sync is paused in local/test configuration.',
            'rules_snippet': FIRESTORE_RULES_SNIPPET,
        }
    if not is_firebase_web_configured():
        return {
            'enabled': False,
            'state': 'not_configured',
            'project_id': project_id,
            'message': 'Add Firebase Web App config & service account JSON in .env to enable cloud sync.',
            'rules_snippet': FIRESTORE_RULES_SNIPPET,
        }
    return {
        **_LAST_STATUS,
        'project_id': project_id or _LAST_STATUS.get('project_id', ''),
        'rules_snippet': FIRESTORE_RULES_SNIPPET,
    }


def _classify_firestore_error(exc):
    txt = str(exc or '')
    low = txt.lower()
    if 'does not exist' in low or 'database (default)' in low or '404' in low or 'not_found' in low:
        return (
            'setup_needed',
            'Enable Cloud Firestore in Firebase Console (Database ID: (default)) to link live phone orders.',
        )
    if 'permission_denied' in low or 'api has not been used' in low or '403' in low:
        return (
            'setup_needed',
            'Firestore API/Database needs 1-click activation in Firebase Console for this project.',
        )
    return (
        'error',
        'Waiting for internet connection to Firebase Cloud Firestore.',
    )


def _format_online_customer_note(data):
    parts = []
    name = str(data.get('customer_name') or '').strip()
    phone = str(data.get('customer_phone') or '').strip()
    note = str(data.get('table_or_note') or '').strip()
    if name:
        parts.append(name)
    if phone:
        parts.append(phone)
    if note:
        parts.append(note)
    if not parts:
        parts.append('Online Customer')
    return ' • '.join(parts)[:200]


def _pull_pending_orders(db):
    snaps = list(
        db.collection('customer_orders')
        .where(filter=FieldFilter('pos_synced', '==', False))
        .limit(40)
        .stream()
    )
    if not snaps:
        return False

    snaps.sort(key=lambda s: str((s.to_dict() or {}).get('created_at_iso') or ''))
    current_epoch = get_or_create_meta(for_update=False).sync_epoch
    menu_changed = False

    for snap in snaps:
        doc_id = snap.id
        data = snap.to_dict() or {}
        doc_epoch = str(data.get('station_epoch') or '').strip()
        if doc_epoch and current_epoch and doc_epoch != current_epoch:
            snap.reference.set(
                {
                    'pos_synced': True,
                    'status': 'Cancelled',
                    'cancel_reason': 'Order expired after POS session reset.',
                    'synced_at_iso': _now_iso(),
                },
                merge=True,
            )
            continue

        was_pre_cancelled = data.get('status') == 'Cancelled'

        note_text = _format_online_customer_note(data)
        pay_method = str(data.get('payment_method') or 'Cash on Delivery').strip()[:80] or 'Cash on Delivery'
        try:
            order, already_existed = create_pos_order_atomic(
                items=data.get('items') or [],
                order_type=data.get('order_type') or 'Takeaway / Parcel',
                customer_note=note_text,
                source='Customer App',
                external_ref=doc_id,
                log_suffix=' (Customer App)',
                payment_method=pay_method,
            )
            if was_pre_cancelled and order.status != 'Cancelled':
                order = cancel_pos_order_atomic(
                    order_number=order.order_number,
                    external_ref=doc_id,
                    allow_completed=False,
                    log_title=f'Order #{order.order_number} Cancelled (Customer App)',
                )
            serialized = serialize_order_for_customer(order)
            cloud_patch = {
                'pos_synced': True,
                'station_epoch': current_epoch,
                'order_number': order.order_number,
                'status': order.status,
                'tracker_step': max(1, min(5, int(order.tracker_step or 1))),
                'payment_method': order.payment_method,
                'subtotal': order.subtotal,
                'gst': order.gst,
                'total': order.total,
                'items': serialized['items'],
                'customizations_summary': serialized.get('customizations_summary', ''),
                'synced_at_iso': _now_iso(),
            }
            if was_pre_cancelled:
                cloud_patch['cancel_requested'] = False
                cloud_patch['cancel_rejected'] = False
            snap.reference.set(cloud_patch, merge=True)
            if not already_existed:
                menu_changed = True
        except OrderActionError as exc:
            snap.reference.set(
                {
                    'pos_synced': True,
                    'status': 'Cancelled',
                    'tracker_step': 1,
                    'cancel_reason': str(exc),
                    'synced_at_iso': _now_iso(),
                },
                merge=True,
            )

    return menu_changed


def _process_cancel_requests(db):
    snaps = list(
        db.collection('customer_orders')
        .where(filter=FieldFilter('cancel_requested', '==', True))
        .limit(40)
        .stream()
    )
    if not snaps:
        return False

    menu_changed = False
    for snap in snaps:
        doc_id = snap.id
        data = snap.to_dict() or {}
        ord_num = data.get('order_number')
        try:
            order = cancel_pos_order_atomic(
                order_number=ord_num,
                external_ref=doc_id,
                allow_completed=False,
                log_title=f'Order #{ord_num or ""} Cancelled (Customer App)'.replace('  ', ' ').strip(),
            )
            snap.reference.set(
                {
                    'pos_synced': True,
                    'order_number': order.order_number,
                    'status': 'Cancelled',
                    'cancel_requested': False,
                    'cancel_rejected': False,
                    'updated_at_iso': _now_iso(),
                },
                merge=True,
            )
            menu_changed = True
        except OrderActionError as exc:
            if exc.code == 'already_cancelled':
                snap.reference.set(
                    {
                        'status': 'Cancelled',
                        'cancel_requested': False,
                        'cancel_rejected': False,
                        'updated_at_iso': _now_iso(),
                    },
                    merge=True,
                )
            elif exc.code in ('order_preparing', 'order_completed') and exc.order is not None:
                snap.reference.set(
                    {
                        'status': exc.order.status,
                        'tracker_step': max(1, min(5, int(exc.order.tracker_step or 5))),
                        'cancel_requested': False,
                        'cancel_rejected': True,
                        'updated_at_iso': _now_iso(),
                    },
                    merge=True,
                )
            elif exc.code == 'not_found':
                snap.reference.set({'cancel_requested': False}, merge=True)

    return menu_changed


def push_tracker_snapshot_to_cloud(db=None, force=False):
    """Push lightweight authoritative order tracker snapshot (`station_config/live_tracker`)."""
    global _LAST_TRACKER_HASH
    if not is_cloud_sync_enabled():
        return False
    try:
        client = db or get_firestore_client()
        payload = serialize_tracker_snapshot()
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
        ).hexdigest()
        if not force and digest == _LAST_TRACKER_HASH:
            return True
        payload['updated_at_iso'] = _now_iso()
        client.collection('station_config').document('live_tracker').set(payload)
        _LAST_TRACKER_HASH = digest
        return True
    except Exception:
        return False


def reset_cloud_orders_for_new_epoch():
    """Clear previous demo customer_orders in Firestore when POS Demo Data resets."""
    global _LAST_TRACKER_HASH, _MENU_PUSHED_ONCE
    _LAST_TRACKER_HASH = None
    _MENU_PUSHED_ONCE = False
    if not is_cloud_sync_enabled():
        return False
    try:
        client = get_firestore_client()
        col = client.collection('customer_orders')
        if hasattr(col, 'limit'):
            for snap in col.limit(200).stream():
                try:
                    snap.reference.delete()
                except Exception:
                    pass
        return True
    except Exception:
        return False


def push_menu_to_cloud(db=None):
    global _MENU_PUSHED_ONCE, _LAST_STATUS
    if not is_cloud_sync_enabled():
        return False
    project_id = (getattr(settings, 'FIREBASE_WEB_CONFIG', {}) or {}).get('projectId', '')
    try:
        client = db or get_firestore_client()
        payload = serialize_customer_menu()
        payload['updated_at_iso'] = _now_iso()
        client.collection('station_config').document('live_menu').set(payload)
        push_tracker_snapshot_to_cloud(db=client)
        _MENU_PUSHED_ONCE = True
        _LAST_STATUS = {
            'enabled': True,
            'state': 'active',
            'project_id': project_id,
            'message': 'Live synced with Customer App (Firestore)',
            'last_synced_at': payload['updated_at_iso'],
        }
        return True
    except FirebaseConfigError as exc:
        _LAST_STATUS = {
            'enabled': False,
            'state': 'not_configured',
            'project_id': project_id,
            'message': str(exc),
        }
        return False
    except Exception as exc:
        st, msg = _classify_firestore_error(exc)
        _LAST_STATUS = {
            'enabled': False,
            'state': st,
            'project_id': project_id,
            'message': msg,
        }
        return False


def push_order_to_cloud(order):
    """Push tracker step, Ready, or Cancelled updates from POS back to Customer App."""
    if not order or not is_cloud_sync_enabled():
        return False
    try:
        client = get_firestore_client()
        current_epoch = get_or_create_meta(for_update=False).sync_epoch
        step = 5 if order.status == 'Completed' else max(1, min(5, int(order.tracker_step or 1)))
        if order.external_ref:
            client.collection('customer_orders').document(order.external_ref).set(
                {
                    'pos_synced': True,
                    'station_epoch': current_epoch,
                    'order_number': order.order_number,
                    'status': order.status,
                    'tracker_step': step,
                    'cancel_requested': False,
                    'updated_at_iso': _now_iso(),
                },
                merge=True,
            )
        push_tracker_snapshot_to_cloud(db=client, force=True)
        return True
    except Exception:
        return False


def sync_with_cloud(force=False, force_menu=False, min_poll_interval=1.8):
    """
    Bidirectional sync step: pull unsynced customer orders & cancel requests, then update live menu.

    Non-blocking / non-crashing: stores human-friendly health in `_LAST_STATUS`.
    """
    global _LAST_POLL_TS, _MENU_PUSHED_ONCE, _LAST_STATUS
    project_id = (getattr(settings, 'FIREBASE_WEB_CONFIG', {}) or {}).get('projectId', '')

    if not is_cloud_sync_enabled():
        return get_cloud_sync_status()

    now = time.monotonic()
    backoff = 12.0 if _LAST_STATUS.get('state') in ('setup_needed', 'error') else float(min_poll_interval)
    if not force and not force_menu and (now - _LAST_POLL_TS) < backoff:
        return get_cloud_sync_status()

    if not _SYNC_LOCK.acquire(blocking=False):
        return get_cloud_sync_status()

    try:
        _LAST_POLL_TS = time.monotonic()
        db = get_firestore_client()
        orders_changed = _pull_pending_orders(db)
        cancels_changed = _process_cancel_requests(db)
        if force_menu or orders_changed or cancels_changed or not _MENU_PUSHED_ONCE:
            push_menu_to_cloud(db=db)
        else:
            push_tracker_snapshot_to_cloud(db=db, force=False)
            _LAST_STATUS = {
                'enabled': True,
                'state': 'active',
                'project_id': project_id,
                'message': 'Live synced with Customer App (Firestore)',
                'last_synced_at': _now_iso(),
            }
    except FirebaseConfigError as exc:
        _LAST_STATUS = {
            'enabled': False,
            'state': 'not_configured',
            'project_id': project_id,
            'message': str(exc),
        }
    except Exception as exc:
        st, msg = _classify_firestore_error(exc)
        _LAST_STATUS = {
            'enabled': False,
            'state': st,
            'project_id': project_id,
            'message': msg,
        }
    finally:
        _SYNC_LOCK.release()

    return get_cloud_sync_status()
