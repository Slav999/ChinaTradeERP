"""Isolated PostgreSQL test suite. Do not use as application settings."""
import sys
if 'test' not in sys.argv:
    raise RuntimeError('Only for manage.py test')
from .settings import *  # noqa: F403
DATABASES['default']['TEST'] = {'NAME': 'test_ct_platform_checks'}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
