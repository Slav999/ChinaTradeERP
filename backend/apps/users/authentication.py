from django.conf import settings
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import CompanyMembership


class CookieJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        from core.models import AppSession
        user = super().get_user(validated_token)
        session = validated_token.get('app_session')
        if session is not None and not AppSession.objects.filter(pk=session, user=user, revoked=False).exists():
            raise AuthenticationFailed('Session ended.')
        return user

    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            auth_result = super().authenticate(request)
            if auth_result is not None:
                self.validate_active_company(auth_result[0], request)
            return auth_result

        raw_token = request.COOKIES.get(settings.JWT_ACCESS_COOKIE_NAME)
        if raw_token is None:
            return None

        self.enforce_csrf(request)
        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        self.validate_active_company(user, request)
        return user, validated_token

    def validate_active_company(self, user, request=None):
        if not user.company_id:
            return
        membership = CompanyMembership.objects.filter(
            user=user,
            company_id=user.company_id,
            status=CompanyMembership.STATUS_ACTIVE,
        )
        from core.plans import blocked
        from core.models import Subscription
        if getattr(request, 'path', '') not in ('/api/auth/memberships/', '/api/auth/switch-company/', '/api/auth/logout/'):
            if blocked(Subscription.objects.filter(company_id=user.company_id).first()):
                raise AuthenticationFailed('Company access suspended.')
        if not membership.exists():
            raise AuthenticationFailed('Your access to this company is disabled.')

    def enforce_csrf(self, request):
        if request.method in ('GET', 'HEAD', 'OPTIONS', 'TRACE'):
            return

        django_request = getattr(request, '_request', request)

        def dummy_get_response(_request):
            return None

        check = CSRFCheck(dummy_get_response)
        check.process_request(django_request)
        reason = check.process_view(django_request, None, (), {})
        if reason:
            raise exceptions.PermissionDenied(f'CSRF Failed: {reason}')
