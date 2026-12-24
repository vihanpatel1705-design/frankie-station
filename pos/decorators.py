"""Authentication and role-based access control decorators for Frankie Station."""

from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect

from .models import StaffProfile


def get_user_profile(user):
    """Return the user's StaffProfile or None."""
    if not user or not user.is_authenticated:
        return None
    try:
        return user.staff_profile
    except StaffProfile.DoesNotExist:
        return None


def is_user_authorized(user):
    """
    True only when the user is signed in, active, and either:
    - a Django superuser, or
    - linked to a StaffProfile with both email_verified=True and is_approved=True.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    profile = get_user_profile(user)
    return bool(profile and profile.is_approved and profile.email_verified)


def get_user_role(user):
    """Return 'admin', 'cashier', or None for an unauthorized user."""
    if not is_user_authorized(user):
        return None
    if user.is_superuser:
        return StaffProfile.ROLE_ADMIN
    profile = get_user_profile(user)
    if profile:
        return profile.role
    return None


def is_user_admin(user):
    return get_user_role(user) == StaffProfile.ROLE_ADMIN


def build_user_payload(user):
    """Return safe serialized info about the signed-in staff member."""
    profile = get_user_profile(user)
    role = get_user_role(user) or StaffProfile.ROLE_CASHIER
    if profile:
        name = profile.display_name
        email = profile.email or user.email
        photo_url = profile.photo_url
    else:
        name = user.get_full_name().strip() or user.email or user.username
        email = user.email
        photo_url = ''
    return {
        'name': name,
        'email': email,
        'role': role,
        'role_label': 'Admin' if role == StaffProfile.ROLE_ADMIN else 'Cashier',
        'is_admin': role == StaffProfile.ROLE_ADMIN,
        'photo_url': photo_url,
    }


def _unauthenticated_response(request, api=False):
    if api:
        return JsonResponse(
            {'ok': False, 'error': 'Authentication required. Please sign in.', 'code': 'unauthenticated'},
            status=401,
        )
    next_url = request.get_full_path()
    query = urlencode({'next': next_url}) if next_url and next_url != '/' else ''
    target = f'/login/?{query}' if query else '/login/'
    return redirect(target)


def pos_login_required(api=False):
    """Protect pages (redirect to /login/) and API endpoints (401 JSON)."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not is_user_authorized(request.user):
                if request.user.is_authenticated:
                    # Drop stale session if user was deactivated, unapproved, or unverified
                    logout(request)
                return _unauthenticated_response(request, api=api)
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def pos_admin_required(view_func):
    """Protect Admin-only API endpoints (401 if unauthenticated, 403 if Cashier)."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_user_authorized(request.user):
            if request.user.is_authenticated:
                logout(request)
            return _unauthenticated_response(request, api=True)
        if not is_user_admin(request.user):
            return JsonResponse(
                {'ok': False, 'error': 'Admin access required for this action.', 'code': 'forbidden'},
                status=403,
            )
        return view_func(request, *args, **kwargs)

    return wrapper
