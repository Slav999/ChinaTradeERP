from django_otp.admin import OTPAdminSite


class PlatformAdminSite(OTPAdminSite):
    def __init__(self):
        super().__init__(name='admin')
