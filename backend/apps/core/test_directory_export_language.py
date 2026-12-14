from io import BytesIO
from urllib.parse import unquote
from openpyxl import load_workbook
from rest_framework.test import APITestCase
from users.models import Company, CustomUser
from products.models import Product, ProductCategory, Unit
from counterparties.models import Counterparty, CounterpartyStatus


class DirectoryExportLanguageTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Export language company',language_code='en',base_currency_code='RUB')
        self.user = CustomUser.objects.create_user(username='language-export-admin',company=self.company,is_company_admin=True,notification_language='ru')
        self.client.force_authenticate(self.user)
        self.status = CounterpartyStatus.objects.create(company=self.company,name='Active',code='active',translations={'ru':'Активный','en':'Active'})
        self.party = Counterparty.objects.create(company=self.company,name='Active',type='local',is_supplier=True,is_customer=True,status=self.status,email='partner@example.com')
        self.category = ProductCategory.objects.create(company=self.company,name='Custom category')
        self.unit = Unit.objects.create(company=self.company,name='custom unit')
        self.product = Product.objects.create(company=self.company,supplier=self.party,name='Original product',sku='LANG',category=self.category,unit=self.unit,is_archived=True)

    def workbook(self, kind, params):
        response = self.client.get(f'/api/{kind}/export/',params)
        self.assertEqual(response.status_code,200,getattr(response,'data',None))
        sheet = load_workbook(BytesIO(b''.join(response.streaming_content))).active
        return sheet, unquote(response['Content-Disposition'])

    def use_english(self):
        self.company.language_code='ru';self.company.save()
        self.user.notification_language='en';self.user.save()
        self.client.force_authenticate(self.user)

    def test_russian_product_export_translates_headers_filters_and_filename(self):
        sheet, filename = self.workbook('products',{'archive_status':'archived','category_query':'Custom category','supplier_query':'Active','page':5,'page_size':1})
        self.assertEqual(sheet['A1'].value,'Экспорт товаров')
        self.assertIn('Товары.xlsx',filename)
        self.assertIn('Архив: В архиве',sheet['B3'].value)
        self.assertIn('Категория: Custom category',sheet['B3'].value)
        self.assertIn('Поставщик: Active',sheet['B3'].value)
        for raw in ['archive_status','category_query','supplier_query','page_size']:
            self.assertNotIn(raw,sheet['B3'].value)
        self.assertEqual(sheet['A6'].value,'Название')
        text = [cell.value for row in sheet.iter_rows(min_row=7) for cell in row]
        for original in ['Original product','Custom category','custom unit','Active']:
            self.assertIn(original,text)
        self.assertIn('Да',text)

    def test_english_product_export_uses_user_language_even_in_russian_company(self):
        self.use_english()
        sheet, filename = self.workbook('products',{'archive_status':'archived','category':self.category.pk})
        self.assertEqual(sheet['A1'].value,'Products export')
        self.assertIn('Products.xlsx',filename)
        self.assertIn('Archive: Archived',sheet['B3'].value)
        self.assertIn('Category: Custom category',sheet['B3'].value)
        self.assertEqual(sheet['A6'].value,'Name')
        self.assertIn('Yes',[cell.value for row in sheet.iter_rows(min_row=7) for cell in row])

    def test_russian_counterparty_export_translates_enum_values_and_status(self):
        sheet, filename = self.workbook('counterparties',{'type':'local','role':'customer','status':self.status.pk})
        self.assertEqual(sheet['A1'].value,'Экспорт контрагентов')
        self.assertIn('Контрагенты.xlsx',filename)
        for phrase in ['Регион: Местный','Роль: Покупатель','Статус: Активный']:
            self.assertIn(phrase,sheet['B3'].value)
        headers = [cell.value for cell in sheet[6]]
        self.assertIn('Электронная почта',headers)
        row = [cell.value for cell in sheet[7]]
        self.assertEqual(row[0],'Active','A user-defined company name must remain unchanged')
        self.assertEqual(row[-1],'Активный')
        self.assertIn('Местный',row)
        self.assertIn('Да',row)

    def test_english_counterparty_export_translates_status_and_enum_values(self):
        self.use_english()
        sheet, filename = self.workbook('counterparties',{'type':'local','role':'supplier','status':self.status.pk})
        self.assertEqual(sheet['A1'].value,'Counterparties export')
        self.assertIn('Counterparties.xlsx',filename)
        for phrase in ['Region: Local','Role: Supplier','Status: Active']:
            self.assertIn(phrase,sheet['B3'].value)
        self.assertEqual(sheet['J7'].value,'Active')
        self.assertEqual(sheet['C7'].value,'Local')

    def test_default_archive_filter_is_explicit_and_unknown_query_keys_are_not_exported(self):
        sheet,_ = self.workbook('products',{'debug_secret':'ignored','page':'99'})
        self.assertEqual(sheet['B3'].value,'Архив: Активные')
        self.assertEqual(sheet['B4'].value,0)
