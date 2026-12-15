from django.contrib.admin.apps import AdminConfig


class SecureAdminConfig(AdminConfig):
    default_site = 'china_trade_erp.otp_site.PlatformAdminSite'
