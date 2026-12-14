from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone, translation
from django_countries import countries
from rest_framework import generics, permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .access import access_role_account_flags, ensure_default_access_structure
from .cookies import clear_auth_cookies, set_auth_cookies
from .models import AccessRole, Company, CompanyMembership, Department, Invitation
from .serializers import (
    AcceptInvitationSerializer,
    AccessRoleSerializer,
    CompanyMembershipSerializer,
    CustomTokenObtainPairSerializer,
    DepartmentSerializer,
    EmployeeMembershipSerializer,
    EmployeeAccessRoleUpdateSerializer,
    InvitationPreviewSerializer,
    InvitationSerializer,
    InviteUserSerializer,
    RegisterSerializer,
    SwitchCompanySerializer,
    UserSerializer,
    code_matches,
    generate_numeric_code,
    hash_code,
    validate_password_strength,
)
from .throttles import (
    EmailCodeThrottle,
    InvitationAcceptThrottle,
    InvitationManageThrottle,
    LoginThrottle,
    PasswordResetThrottle,
    RegisterThrottle,
)

User = get_user_model()


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RegisterThrottle]

    def perform_create(self, serializer):
        email = serializer.validated_data.get('email', '').lower()
        serializer.save(email=email)


class BusinessCountryListView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        requested_language = request.query_params.get('language')
        if not requested_language and request.user.is_authenticated:
            requested_language = request.user.notification_language
        language = 'en' if requested_language == 'en' else 'ru'
        with translation.override(language):
            result = [
                {'code': code, 'name': str(name)}
                for code, name in countries
            ]
        return Response(result)


class InviteUserView(generics.CreateAPIView):
    serializer_class = InviteUserSerializer
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [InvitationManageThrottle]


class InvitationListCreateView(generics.ListCreateAPIView):
    serializer_class = InvitationSerializer
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [InvitationManageThrottle]

    def get_queryset(self):
        if not self.request.user.is_company_admin:
            return Invitation.objects.none()
        Invitation.objects.filter(
            company=self.request.user.company,
            status=Invitation.STATUS_PENDING,
            expires_at__lte=timezone.now(),
        ).update(status=Invitation.STATUS_EXPIRED)
        return Invitation.objects.select_related(
            'company', 'department', 'access_role', 'invited_by'
        ).filter(
            company=self.request.user.company,
            status=Invitation.STATUS_PENDING,
            expires_at__gt=timezone.now(),
        )


class InvitationPreviewView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [InvitationAcceptThrottle]

    def get(self, request, token):
        invitation = self.get_invitation(token)
        if not invitation:
            return Response({"detail": "Invitation is invalid or expired."}, status=status.HTTP_404_NOT_FOUND)
        return Response(InvitationPreviewSerializer(invitation).data)

    def get_invitation(self, token):
        try:
            invitation = Invitation.objects.select_related(
                'company', 'department', 'access_role'
            ).get(token_hash=Invitation.hash_token(token))
        except Invitation.DoesNotExist:
            return None
        invitation.mark_expired_if_needed()
        if invitation.status != Invitation.STATUS_PENDING:
            return None
        return invitation


class AcceptInvitationView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [InvitationAcceptThrottle]

    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "Invitation accepted."}, status=status.HTTP_201_CREATED)


class DepartmentListView(generics.ListCreateAPIView):
    serializer_class = DepartmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Department.objects.filter(company=self.request.user.company)
        if not (self.request.user.is_company_admin and self.request.query_params.get('include_archived') == 'true'):
            queryset = queryset.filter(is_archived=False)
        return queryset

    def perform_create(self, serializer):
        if not self.request.user.is_company_admin or not self.request.user.company_id:
            raise PermissionDenied('Only company admins can manage departments.')
        serializer.save(company=self.request.user.company)


class DepartmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = DepartmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        if not self.request.user.is_company_admin:
            raise PermissionDenied('Only company admins can manage departments.')
        return Department.objects.filter(company=self.request.user.company)

    @transaction.atomic
    def perform_update(self, serializer):
        department = serializer.save()
        User.objects.filter(department_ref=department).update(department=department.name)

    def perform_destroy(self, instance):
        instance.is_archived = True
        instance.save(update_fields=['is_archived'])


class InvitationActionView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [InvitationManageThrottle]

    @transaction.atomic
    def post(self, request, pk, action):
        if not request.user.is_company_admin or not request.user.company_id:
            raise PermissionDenied('Only company admins can manage invitations.')
        Company.objects.select_for_update().get(pk=request.user.company_id)
        invitation = get_object_or_404(
            Invitation.objects.select_for_update(), pk=pk, company=request.user.company,
        )
        if invitation.status != Invitation.STATUS_PENDING or invitation.is_expired:
            raise ValidationError('Invitation is invalid or expired.')
        if action == 'revoke':
            invitation.status = Invitation.STATUS_REVOKED
            invitation.save(update_fields=['status'])
            return Response(status=status.HTTP_204_NO_CONTENT)
        serializer = InvitationSerializer(data={
            'email': invitation.email, 'first_name': invitation.first_name,
            'last_name': invitation.last_name, 'position': invitation.position,
            'department': invitation.department_id, 'access_role': invitation.access_role_id,
        }, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AccessRoleListView(generics.ListAPIView):
    serializer_class = AccessRoleSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if self.request.user.company_id:
            ensure_default_access_structure(self.request.user.company)
        return AccessRole.objects.prefetch_related('permissions').filter(company=self.request.user.company)


class CompanyMembershipListView(generics.ListAPIView):
    serializer_class = CompanyMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return self.request.user.company_memberships.select_related(
            'company', 'department', 'access_role'
        ).filter(status='active')


class EmployeeListView(generics.ListAPIView):
    serializer_class = EmployeeMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_company_admin:
            return self.request.user.company_memberships.none()

        employee_status = self.request.query_params.get('status')
        queryset = self.request.user.company.memberships.select_related(
            'user', 'company', 'company__created_by', 'department', 'access_role', 'disabled_by'
        ).order_by('status', 'user__last_name', 'user__first_name', 'user__email')

        if employee_status in {CompanyMembership.STATUS_ACTIVE, CompanyMembership.STATUS_DISABLED}:
            queryset = queryset.filter(status=employee_status)

        return queryset


class DismissEmployeeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not request.user.is_company_admin:
            return Response({"detail": "Only company admins can dismiss employees."}, status=status.HTTP_403_FORBIDDEN)

        try:
            membership = request.user.company.memberships.select_related(
                'user', 'company', 'company__created_by', 'department', 'access_role'
            ).get(pk=pk)
        except CompanyMembership.DoesNotExist:
            return Response({"detail": "Employee was not found."}, status=status.HTTP_404_NOT_FOUND)

        if membership.user_id == request.user.id:
            return Response({"detail": "You cannot dismiss yourself."}, status=status.HTTP_400_BAD_REQUEST)

        if (
            membership.is_company_admin
            and membership.user_id != request.user.id
            and membership.company.created_by_id != request.user.id
        ):
            return Response(
                {"detail": "Only the company creator can dismiss company admins."},
                status=status.HTTP_403_FORBIDDEN,
            )

        membership.status = CompanyMembership.STATUS_DISABLED
        membership.disabled_at = timezone.now()
        membership.disabled_by = request.user
        membership.disable_reason = request.data.get('reason', '').strip()
        membership.is_company_admin = False
        membership.save(update_fields=[
            'status', 'disabled_at', 'disabled_by',
            'disable_reason', 'is_company_admin',
        ])

        if membership.user.company_id == membership.company_id:
            next_membership = membership.user.company_memberships.select_related(
                'company', 'department', 'access_role'
            ).filter(status=CompanyMembership.STATUS_ACTIVE).exclude(pk=membership.pk).first()
            if next_membership:
                next_membership.apply_to_user()
            else:
                membership.user.company = None
                membership.user.role = 'viewer'
                membership.user.department_ref = None
                membership.user.department = ''
                membership.user.access_role = None
                membership.user.position = ''
                membership.user.is_company_admin = False
                membership.user.save(update_fields=[
                    'company', 'role', 'department_ref', 'department',
                    'access_role', 'position', 'is_company_admin',
                ])

        return Response(EmployeeMembershipSerializer(membership).data)


class EmployeeAccessRoleUpdateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def patch(self, request, pk):
        if not request.user.is_company_admin:
            return Response(
                {'detail': 'Only company admins can change employee access roles.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            membership = request.user.company.memberships.select_related(
                'user', 'company', 'company__created_by', 'department', 'access_role'
            ).get(pk=pk, status=CompanyMembership.STATUS_ACTIVE)
        except CompanyMembership.DoesNotExist:
            return Response({'detail': 'Employee was not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = EmployeeAccessRoleUpdateSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        access_role = serializer.validated_data['access_role']
        legacy_role, is_company_admin = access_role_account_flags(access_role)

        if membership.is_company_admin and membership.company.created_by_id != request.user.id:
            return Response(
                {'detail': 'Only the company creator can change company administrator access.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if membership.company.created_by_id == membership.user_id and not is_company_admin:
            return Response(
                {'detail': 'The company creator must remain a company administrator.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if membership.user_id == request.user.id and membership.is_company_admin and not is_company_admin:
            return Response(
                {'detail': 'You cannot remove your own company administrator access.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if (
            is_company_admin
            and not membership.is_company_admin
            and membership.company.created_by_id != request.user.id
        ):
            return Response(
                {'detail': 'Only the company creator can grant company administrator access.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        membership.access_role = access_role
        membership.role = legacy_role
        membership.is_company_admin = is_company_admin
        membership.save(update_fields=['access_role', 'role', 'is_company_admin'])

        if membership.user.company_id == membership.company_id:
            membership.apply_to_user()

        return Response(EmployeeMembershipSerializer(
            membership,
            context={'request': request},
        ).data)


class SwitchCompanyView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = SwitchCompanySerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        request.user.refresh_from_db()
        return Response(UserSerializer(request.user).data)


class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [LoginThrottle]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        access_token = response.data.get('access')
        refresh_token = response.data.get('refresh')
        available = response.data.get('available_companies')
        response.data = {'detail': 'Login successful.'}
        if available is not None:
            response.data['available_companies'] = available
        set_auth_cookies(response, access_token, refresh_token, request=request)
        return response


class SessionRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        from core.models import AppSession
        from datetime import datetime, timezone as dt_timezone
        token = self.token_class(attrs['refresh'])
        session = token.get('app_session')
        if session is None:
            return super().validate(attrs)
        active = AppSession.objects.filter(pk=session, user_id=token['user_id'], revoked=False)
        if not active.exists():
            raise InvalidToken('Session ended.')
        data = super().validate(attrs)
        if 'refresh' in data:
            expires = self.token_class(data['refresh'])['exp']
            active.update(expires=datetime.fromtimestamp(expires, dt_timezone.utc))
        return data


class CookieTokenRefreshView(TokenRefreshView):
    serializer_class = SessionRefreshSerializer
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        refresh_token = request.data.get('refresh') or request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if not refresh_token:
            response = Response({"detail": "Refresh token is missing."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_auth_cookies(response)
            return response

        serializer = self.get_serializer(data={'refresh': refresh_token})
        try:
            serializer.is_valid(raise_exception=True)
        except (InvalidToken, TokenError):
            response = Response({"detail": "Refresh token is invalid or expired."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_auth_cookies(response)
            return response

        data = serializer.validated_data
        response = Response({"detail": "Token refreshed."}, status=status.HTTP_200_OK)
        set_auth_cookies(response, data.get('access'), data.get('refresh'), request=request)
        return response


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_object(self):
        return self.request.user


class SessionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        refresh_token = request.data.get("refresh") or request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if refresh_token:
            try:
                token = RefreshToken(refresh_token)
                token.blacklist()
                if token.get('app_session'):
                    from core.models import AppSession
                    AppSession.objects.filter(pk=token['app_session'], user_id=token['user_id']).update(revoked=True)
            except Exception:
                pass

        response = Response(status=status.HTTP_205_RESET_CONTENT)
        clear_auth_cookies(response)
        return response


class VerifyEmailView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [EmailCodeThrottle]

    def post(self, request):
        email = request.data.get("email")
        code = request.data.get("code")
        if not email or not code:
            return Response({"error": "Email and code are required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(email=email.lower())
        except User.DoesNotExist:
            return Response({"error": "Invalid code."}, status=status.HTTP_400_BAD_REQUEST)

        code_is_valid = code_matches(user.verification_code, code)
        code_not_expired = (
            not user.verification_code_expires_at
            or user.verification_code_expires_at >= timezone.now()
        )
        if not (code_is_valid and code_not_expired):
            return Response({"error": "Invalid code."}, status=status.HTTP_400_BAD_REQUEST)

        user.is_email_verified = True
        user.verification_code = ""
        user.verification_code_expires_at = None
        user.save(update_fields=['is_email_verified', 'verification_code', 'verification_code_expires_at'])
        return Response({"message": "Email verified."}, status=status.HTTP_200_OK)


class ForgotPasswordView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        ip = request.META.get('REMOTE_ADDR')
        key = f"forgot_password:{ip}"
        attempts = cache.get(key, 0)

        if attempts >= 5:
            return Response({"detail": "Too many attempts. Please wait."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        cache.set(key, attempts + 1, timeout=60)

        email = request.data.get('email')
        if not email:
            return Response({"detail": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(email=email.lower())
            code = generate_numeric_code()
            user.reset_code = hash_code(code)
            user.reset_code_expires_at = timezone.now() + timezone.timedelta(minutes=15)
            user.save(update_fields=['reset_code', 'reset_code_expires_at'])

            send_mail(
                subject='Password reset code',
                message=f'Your code: {code}',
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
            )
        except User.DoesNotExist:
            pass

        return Response({"detail": "If the email exists, a reset code will be sent."})


class ResetPasswordView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        ip = request.META.get('REMOTE_ADDR')
        key = f"reset_password:{ip}"
        attempts = cache.get(key, 0)

        if attempts >= 5:
            return Response({"detail": "Too many attempts. Please wait."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        cache.set(key, attempts + 1, timeout=60)

        email = request.data.get('email')
        code = request.data.get('code')
        new_password = request.data.get('new_password')

        if not all([email, code, new_password]):
            return Response({"detail": "All fields are required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password_strength(new_password)
        except Exception as exc:
            detail = exc.detail[0] if hasattr(exc, 'detail') else str(exc)
            return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(email=email.lower())
        except User.DoesNotExist:
            return Response({"detail": "Invalid code."}, status=status.HTTP_400_BAD_REQUEST)

        code_is_valid = code_matches(user.reset_code, code)
        code_not_expired = user.reset_code_expires_at and user.reset_code_expires_at >= timezone.now()
        if not (code_is_valid and code_not_expired):
            return Response({"detail": "Invalid code."}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.reset_code = ''
        user.reset_code_expires_at = None
        user.save()

        return Response({"detail": "Password updated."}, status=status.HTTP_200_OK)
