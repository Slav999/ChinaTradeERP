"""Bounded, create-only XLSX imports. Validate again under a company lock at commit."""
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile

from django.core import signing
from django.db import transaction, IntegrityError
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.access import user_has_permission
from users.models import Company
from products.models import Product, Unit
from counterparties.models import Counterparty
from .models import ImportBatch
from .help import require_company

HEADERS = {
    'counterparties': [('Код','Название','Тип','Роль'),('Code','Name','Type','Role')],
    'products': [('Артикул','Название','Код поставщика','Единица'),('SKU','Name','Supplier code','Unit')],
    'supplier': [('Номер в файле','Код поставщика','Артикул','Количество'),('Reference','Supplier code','SKU','Quantity')],
    'customer': [('Номер в файле','Код покупателя','Артикул','Количество'),('Reference','Customer code','SKU','Quantity')],
}
PERMS = {'counterparties':'counterparties.manage','products':'products.manage',
         'customer':'orders.customer.manage','supplier':'orders.supplier.manage'}


def parse(upload,kind):
    if not upload or not upload.name.lower().endswith('.xlsx') or upload.size>2*1024*1024:
        raise ValidationError('Требуется XLSX до 2 МБ / XLSX up to 2 MB required')
    try:
        with ZipFile(upload) as archive:
            if len(archive.infolist())>100 or sum(i.file_size for i in archive.infolist())>8*1024*1024:
                raise ValidationError('Слишком большой файл / File too large')
        upload.seek(0)
        book = load_workbook(upload,read_only=True,keep_links=False)
        try:
            sheet = book.worksheets[0]
            if len(book.worksheets)!=1 or (sheet.max_column or 0)>4 or (sheet.max_row or 0)>501:
                raise ValidationError('Один лист, 4 столбца, до 500 строк / One sheet, 4 columns, up to 500 rows')
            sheet.reset_dimensions()
            rows=[]
            for n, cells in enumerate(sheet.iter_rows(max_col=5),1):
                if n>501 or cells[4].value is not None or any(c.data_type in ('f','e') for c in cells):
                    raise ValidationError(f'{n} · Проверьте формат, формулы запрещены / Check format, formulas disabled')
                row=tuple(str(c.value).strip() if c.value is not None else '' for c in cells[:4])
                if n==1:
                    if row not in HEADERS[kind]:
                        raise ValidationError('Используйте заголовки шаблона / Use template headers')
                elif any(row):
                    if not all(row) or any(len(v)>255 for v in row):
                        raise ValidationError(f'{n} · Заполните четыре поля / Fill all four fields')
                    rows.append((n,row))
        finally:
            book.close()
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError('Не удалось прочитать Excel / Invalid workbook') from exc
    if not rows:
        raise ValidationError('Нет данных / Empty workbook')
    return rows


def prepare(request,kind,rows):
    from products.views import ProductViewSet
    from counterparties.views import CounterpartyViewSet
    from supplier_orders.views import SupplierOrderViewSet
    from customer_orders.views import CustomerOrderViewSet
    view={'counterparties':CounterpartyViewSet,'products':ProductViewSet,
          'supplier':SupplierOrderViewSet,'customer':CustomerOrderViewSet}[kind]()
    view.action,view.request,view.kwargs,view.format_kwarg='create',request,{},None
    company=request.user.company
    if kind=='customer':
        from customer_orders.models import CustomerOrderStatus
        if not CustomerOrderStatus.objects.filter(company=company).exists():
            raise ValidationError('Настройте статусы заказов покупателей / Configure customer order statuses')
    if kind=='supplier':
        from supplier_orders.workflow import initial_supplier_status
        if not initial_supplier_status(company):
            raise ValidationError('Настройте статусы заказов поставщикам / Configure supplier order statuses')
    parties=Counterparty.objects.filter(company=company)
    products=Product.objects.filter(company=company)
    payloads={}
    for n,(ref,name,third,last) in rows:
        key=ref.casefold()
        def fail(reason):
            raise ValidationError(f'{n} · {reason}')
        def resolve(qs):
            found=list(qs[:2])
            if len(found)!=1:
                fail('Проверьте код, артикул или единицу / Check code, SKU or unit')
            return found[0]
        if kind=='counterparties':
            if key in payloads or parties.filter(unique_code__iexact=ref).exists():
                fail('Код уже есть / Duplicate code')
            role=last.lower()
            if third.lower() not in ('china','local') or role not in ('supplier','customer','both'):
                fail('china / local · supplier / customer / both')
            data=dict(unique_code=ref,name=name,type=third.lower(),is_supplier=role!='customer',is_customer=role!='supplier')
        elif kind=='products':
            if key in payloads or products.filter(sku__iexact=ref).exists():
                fail('Артикул уже есть / Duplicate SKU')
            supplier=resolve(parties.filter(unique_code=third,is_supplier=True))
            unit=resolve(Unit.objects.filter(company=company,name=last))
            data=dict(sku=ref,name=name,supplier_id=supplier.pk,unit_id=unit.pk)
        else:
            party=resolve(parties.filter(unique_code=name,**{'is_'+kind:True}))
            product=resolve(products.filter(sku=third,is_archived=False))
            if kind=='supplier' and product.supplier_id!=party.pk:
                fail('Другой поставщик товара / Wrong product supplier')
            try:
                qty=Decimal(last.replace(',','.'))
                if not qty.is_finite() or qty<=0 or qty>999999999 or qty.as_tuple().exponent < -2:
                    raise InvalidOperation
            except InvalidOperation:
                fail('Неверное количество / Invalid quantity')
            field=kind+'_id'
            data=payloads.get(key,(n,{field:party.pk,'items':[]}))[1]
            if kind=='supplier' and company.china_warehouse_address:
                data['shipping_address']=company.china_warehouse_address
            if data[field]!=party.pk or any(item['product_id']==product.pk for item in data['items']):
                fail('Повтор товара или другой контрагент / Duplicate item or mixed parties')
            data['items'].append({'product_id':product.pk,'quantity':str(qty)})
        payloads.setdefault(key,(n,data))
    prepared=[]
    for key,(line,data) in payloads.items():
        serializer=view.get_serializer(data=data)
        if kind in ('customer','supplier'):
            # The parent serializer assigns the order after it is created.
            serializer.fields['items'].child.fields.pop('order',None)
        if not serializer.is_valid():
            raise ValidationError({str(line):serializer.errors})
        prepared.append(serializer)
    return view,prepared,list(payloads)


class ImportView(APIView):
    permission_classes=[IsAuthenticated]

    def initial(self, request,*args,**kwargs):
        super().initial(request,*args,**kwargs)
        require_company(request.user)
        kind=kwargs['kind']
        if kind not in PERMS or not user_has_permission(request.user,PERMS[kind]):
            raise PermissionDenied

    def get(self,request,kind):
        book=Workbook()
        sheet=book.active
        sheet.append(HEADERS[kind][request.GET.get('lang')=='en'])
        for col in 'ABCD':
            sheet.column_dimensions[col].width=26
            sheet.column_dimensions[col].number_format='@'
        out=io.BytesIO()
        book.save(out)
        return HttpResponse(out.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                            headers={'Content-Disposition':f'attachment; filename="{kind}.xlsx"'})

    def post(self,request,kind):
        if set(request.FILES)!={'file'}:
            raise ValidationError('XLSX')
        rows=parse(request.FILES['file'],kind)
        digest=hashlib.sha256(json.dumps([r for _,r in rows]).encode()).hexdigest()
        stamp=[request.user.pk,request.user.company_id,kind,digest]
        token=request.data.get('confirmation')
        if token:
            try:
                if signing.loads(token,salt='xlsx',max_age=900)!=stamp:
                    raise PermissionDenied
            except signing.BadSignature:
                raise ValidationError('Повторите проверку / Validate again')
        try:
            with transaction.atomic():
                if token:
                    Company.objects.select_for_update().get(pk=request.user.company_id)
                view, prepared,refs=prepare(request,kind,rows)
                batches=ImportBatch.objects.filter(company=request.user.company,kind=kind)
                if batches.filter(digest=digest).exists() or (kind in ('customer','supplier') and
                        batches.filter(references__has_any_keys=refs).exists()):
                    raise ValidationError('Данные уже импортированы / Already imported')
                if not token:
                    return Response({'count':len(prepared),'rows':len(rows),'confirmation':signing.dumps(stamp,salt='xlsx')})
                for serializer in prepared:
                    view.perform_create(serializer)
                ImportBatch.objects.create(company=request.user.company,actor=request.user,kind=kind,digest=digest,
                                           count=len(prepared),references=refs)
        except IntegrityError as exc:
            raise ValidationError('Проверьте дубликаты / Check duplicates') from exc
        return Response({'count':len(prepared)},status=201)
