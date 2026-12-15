"""Owner-approved projection. No impersonation, customer cookies or write endpoints."""
from datetime import timedelta

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.models import Company
from warehouse.models import WarehouseStock
from customer_orders.models import CustomerOrder
from supplier_orders.models import SupplierOrder
from .help import require_company
from .models import Assistance, PlatformEvent



def audit(user, grant, event):
    PlatformEvent.objects.create(actor=user, kind=event, detail=f'company={grant.company_id} request={grant.pk}')


def active():
    return Assistance.objects.filter(ended=None, expires__gt=timezone.now())


class OwnerRequests(APIView):
    permission_classes = [IsAuthenticated]

    def grants(self, user):
        require_company(user)
        if user.company.created_by_id != user.pk:
            raise PermissionDenied
        return active().filter(company=user.company, owner=user)

    def get(self, request):
        rows = self.grants(request.user).select_related('specialist')
        return Response([{'id':g.pk, 'name':g.specialist.get_full_name() or g.specialist.username,
                          'reason':g.reason, 'expires':g.expires, 'approved':bool(g.approved)} for g in rows])

    @transaction.atomic
    def post(self, request):
        pk = str(request.data.get('id', ''))
        if not pk.isascii() or not pk.isdigit() or len(pk) > 18:
            return Response(status=400)
        g = get_object_or_404(self.grants(request.user).select_for_update(), pk=int(pk))
        now = timezone.now()
        if request.data.get('action')=='allow' and not g.approved:
            g.approved, g.expires = now, now + timedelta(minutes=30)
            event = 'Разрешён просмотр'
        elif request.data.get('action')=='end':
            g.ended = now
            event = 'Просмотр отозван' if g.approved else 'Запрос отклонён'
        else:
            return Response(status=400)
        g.save()
        audit(request.user,g,event)
        return Response(status=204)


@admin.site.admin_view
@transaction.atomic
def ask_owner(request, pk):
    if not request.user.has_perm('core.diagnose_company'):
        raise PermissionDenied
    from .models import SupportThread
    if not request.user.is_superuser and not SupportThread.objects.filter(
            company_id=pk,assigned=request.user,state__in=['working','waiting']).exists():
        raise PermissionDenied
    company = get_object_or_404(Company.objects.select_for_update(),pk=pk,created_by__isnull=False)
    existing = active().filter(company=company,specialist=request.user,owner_id=company.created_by_id).first()
    if request.method=='POST' and not existing:
        reason = request.POST.get('reason','').strip()
        if not 1 <= len(reason) <= 240:
            return redirect(request.path)
        existing = Assistance.objects.create(company=company,specialist=request.user,owner_id=company.created_by_id,
                                             reason=reason,expires=timezone.now()+timedelta(hours=1))
        audit(request.user,existing,'Запрос доступа')
        return redirect(request.path)
    return TemplateResponse(request,'admin/access.html',{**admin.site.each_context(request),
        'title':company.name,'grant':existing,'ask':True})


@admin.site.admin_view
@transaction.atomic
def diagnostic(request, pk):
    if not request.user.has_perm('core.diagnose_company'):
        raise PermissionDenied
    grant = get_object_or_404(active().select_for_update(),pk=pk,specialist=request.user)
    from .models import SupportThread
    if not request.user.is_superuser and not SupportThread.objects.filter(
            company_id=grant.company_id,assigned=request.user,state__in=['working','waiting']).exists():
        raise PermissionDenied
    if grant.company.created_by_id != grant.owner_id:
        raise PermissionDenied
    if request.method=='POST':
        grant.ended=timezone.now()
        grant.save()
        audit(request.user,grant,'Специалист завершил просмотр')
        return redirect('admin:index')
    if not grant.approved:
        raise PermissionDenied
    if request.GET.get('check'):
        from django.http import HttpResponse
        return HttpResponse(status=204)
    term = request.GET.get('q','').strip()[:80]
    stock = WarehouseStock.objects.filter(company=grant.company, product__company=grant.company)
    sales = CustomerOrder.objects.filter(company=grant.company)
    purchases = SupplierOrder.objects.filter(company=grant.company)
    if term:
        stock = stock.filter(Q(product__sku__icontains=term)|Q(product__name__icontains=term))
        sales = sales.filter(order_number__icontains=term)
        purchases = purchases.filter(order_number__icontains=term)
    audit(request.user,grant,'Просмотр данных')
    return TemplateResponse(request,'admin/access.html',{**admin.site.each_context(request),
        'grant':grant,'title':grant.company.name,'q':term,
        'stock':stock.order_by('-pk').values_list('product__sku','product__name','quantity_on_hand','quantity_reserved','quantity_defective')[:30],
        'sales':sales.order_by('-pk').values_list('order_number','status__name')[:30],
        'purchases':purchases.order_by('-pk').values_list('order_number','status__name')[:30]})
