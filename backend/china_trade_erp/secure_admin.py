"""Optional two-factor configuration. Enrol staff before serving with this module."""
from .settings import *  # noqa: F403

INSTALLED_APPS = [
    'china_trade_erp.otp_config.SecureAdminConfig' if app == 'django.contrib.admin' else app
    for app in INSTALLED_APPS
] + ['django_otp', 'django_otp.plugins.otp_totp', 'django_otp.plugins.otp_static']
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(MIDDLEWARE.index('django.contrib.auth.middleware.AuthenticationMiddleware') + 1,
                  'django_otp.middleware.OTPMiddleware')
OTP_TOTP_ISSUER = 'ChinaTradeERP'
