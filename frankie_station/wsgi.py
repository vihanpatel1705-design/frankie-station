"""WSGI config for frankie_station project."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'frankie_station.settings')

application = get_wsgi_application()
