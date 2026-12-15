"""Route company work notifications to an authorised holiday substitute."""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from users.access import user_has_permission
from users.models import CompanyMembership


def eligible_actor(company_id, user_id, required):
    user = get_user_model().objects.filter(pk=user_id, is_active=True).select_related('access_role').first()
    if not user:
        return None
    member = CompanyMembership.objects.filter(company_id=company_id, user_id=user_id).select_related('access_role').first()
    if member:
        if member.status != 'active':
            return None
        actor = SimpleNamespace(is_authenticated=True, company_id=company_id, role=member.role,
            access_role=member.access_role, is_company_admin=member.is_company_admin, is_superuser=user.is_superuser)
    elif user.company_id == company_id:
        actor = user
    else:
        return None
    return user if all(user_has_permission(actor, code) for code in required) else None


def work_recipient(company_id, user_id, required):
    from chat.models import ChatAvailability
    original = eligible_actor(company_id, user_id, required)
    if not original:
        return None
    leave = ChatAvailability.objects.filter(company_id=company_id, user_id=user_id, on_leave=True).first()
    if leave and leave.substitute_id:
        substitute = eligible_actor(company_id, leave.substitute_id, required)
        if substitute and not ChatAvailability.objects.filter(company_id=company_id, user=substitute, on_leave=True).exists():
            return substitute
    # An unauthorised substitute must never gain access to private order data.
    return original
