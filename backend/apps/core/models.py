from django.db import models
from django.conf import settings
from django.db import transaction


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)s_created"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)s_updated"
    )

    class Meta:
        abstract = True


class OrderAssignmentNotice(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    supplier_order = models.ForeignKey('supplier_orders.SupplierOrder', null=True, on_delete=models.CASCADE)
    customer_order = models.ForeignKey('customer_orders.CustomerOrder', null=True, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)
    hidden_at = models.DateTimeField(null=True)
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(supplier_order__isnull=False, customer_order__isnull=True) |
            models.Q(supplier_order__isnull=True, customer_order__isnull=False)), name='assignment_notice_one_order')]


class OrderDeadlineNotice(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    order = models.ForeignKey('supplier_orders.SupplierOrder', on_delete=models.CASCADE, related_name='deadline_notices')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    audience = models.CharField(max_length=12)
    customer_order = models.ForeignKey('customer_orders.CustomerOrder', null=True, on_delete=models.CASCADE)
    event_key = models.CharField(max_length=160)
    kind = models.CharField(max_length=32)
    planned_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)
    hidden_at = models.DateTimeField(null=True)
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'user', 'event_key'], name='unique_order_deadline_recipient')]
        indexes = [models.Index(fields=['company', 'user', 'resolved_at'], name='deadline_feed_idx')]


class OrderNumberSequence(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    kind = models.CharField(max_length=32)
    year = models.PositiveIntegerField()
    last_number = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'kind', 'year'], name='unique_annual_order_sequence')]


class AnnualOrderModel(BaseModel):
    order_year = models.PositiveIntegerField(editable=False)

    class Meta:
        abstract = True

    @property
    def is_previous_year(self):
        from .order_numbering import company_year
        return self.order_year < company_year(self.company)

    def number_sequence_kind(self):
        return self._meta.model_name

    def number_sequence_orders(self):
        return type(self).objects.all()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)
        from users.models import Company
        from .order_numbering import company_year
        with transaction.atomic():
            # The company row also serializes first-use creation of the counter.
            company = Company.objects.select_for_update().get(pk=self.company_id)
            self.order_year = company_year(company)
            sequence, created = OrderNumberSequence.objects.get_or_create(
                company=company, kind=self.number_sequence_kind(), year=self.order_year,
            )
            if created:
                numbers = self.number_sequence_orders().filter(company=company, order_year=self.order_year).values_list('order_number', flat=True)
                sequence.last_number = max((int(n) for n in numbers if n.isascii() and n.isdigit()), default=0)
            if not self.order_number:
                self.order_number = str(sequence.last_number + 1)
            if self.order_number.isascii() and self.order_number.isdigit():
                sequence.last_number = max(sequence.last_number, int(self.order_number))
            sequence.save(update_fields=['last_number'])
            return super().save(*args, **kwargs)


class ChangeLog(models.Model):
    field_name = models.CharField(max_length=100)
    old_value = models.TextField(blank=True, null=True)
    new_value = models.TextField(blank=True, null=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='%(class)s_changes'
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ['-changed_at']


class PersonalNote(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=8, choices=[('note', 'Note'), ('snippet', 'Reusable text')], default='note')
    title = models.CharField(max_length=200, blank=True)
    body = models.TextField(max_length=20000)
    remind_at = models.DateTimeField(null=True, blank=True)
    is_done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        indexes = [models.Index(fields=['company', 'user', 'kind'], name='personal_note_owner_kind')]


class NoteReminder(models.Model):
    note = models.ForeignKey(PersonalNote, on_delete=models.CASCADE, related_name='reminders')
    due_at = models.DateTimeField()
    read_at = models.DateTimeField(null=True, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['note'], condition=models.Q(cancelled_at__isnull=True), name='one_active_note_reminder')]


class HelpProgress(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    started_at = models.DateTimeField(auto_now_add=True)
    last_shown_at = models.DateTimeField(null=True, blank=True)
    shows = models.PositiveSmallIntegerField(default=0)
    opened_at = models.DateTimeField(null=True, blank=True)
    dismissed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'user'], name='unique_help_progress')]


class SupportMessage(models.Model):
    closed_request = models.PositiveBigIntegerField(null=True, editable=False)
    automatic = models.BooleanField(default=False)
    bot = models.BooleanField(default=False)

    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    body = models.TextField(max_length=4000)
    is_reply = models.BooleanField(default=False)
    request_id = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']


class SupportThread(models.Model):
    STATES = [('new', 'Новое'), ('working', 'В работе'), ('waiting', 'Ждём клиента'), ('closed', 'Закрыто')]
    company = models.OneToOneField('users.Company', on_delete=models.CASCADE)
    state = models.CharField('Состояние', max_length=12, choices=STATES, default='new')
    assigned = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    last_read = models.PositiveBigIntegerField(default=0)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Диалог'
        verbose_name_plural = 'Поддержка'
        permissions = [('answer_support', 'Работа с обращениями клиентов')]

    def __str__(self):
        return self.company.name


class SupportRead(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    last_read = models.PositiveBigIntegerField(default=0)

    class Meta:
        unique_together = [('company', 'user')]


class KnowledgeArticle(models.Model):
    GROUPS = [('setup', 'Начало работы'), ('suppliers', 'Закупки'), ('customers', 'Продажи'),
              ('stock', 'Товары и склад'), ('team', 'Контрагенты и команда')]
    slug = models.SlugField('Код', unique=True)
    section = models.CharField('Раздел', choices=GROUPS, max_length=24)
    keywords = models.CharField('Ключевые слова', max_length=300, blank=True)
    title = models.CharField('Вопрос', max_length=200)
    title_en = models.CharField('Вопрос EN', max_length=200)
    body = models.TextField('Ответ')
    body_en = models.TextField('Ответ EN')
    quick = models.BooleanField('Показывать в поддержке', default=False)
    short = models.TextField('Краткий ответ', blank=True, max_length=4000)
    short_en = models.TextField('Краткий ответ EN', blank=True, max_length=4000)
    published = models.JSONField(default=dict, blank=True, editable=False)
    updated = models.DateTimeField(auto_now=True)
    CONTENT = ('title', 'title_en', 'body', 'body_en', 'quick', 'short', 'short_en', 'section')

    def snapshot(self):
        return {key: getattr(self, key) for key in self.CONTENT}

    class Meta:
        verbose_name = 'Статья'
        verbose_name_plural = 'База знаний'

    def __str__(self):
        return self.title


class ArticleRevision(models.Model):
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE)
    editor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    content = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Версии статей'


class Tariff(models.Model):
    name = models.CharField('Название', max_length=100, unique=True)
    amount = models.DecimalField('Цена', max_digits=14, decimal_places=2)
    currency = models.CharField('Валюта', max_length=3)
    days = models.PositiveSmallIntegerField('Дней', default=30)
    seats = models.PositiveIntegerField('Сотрудники (0 без лимита)', default=0)
    products = models.PositiveIntegerField('Товары (0 без лимита)', default=0)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = 'Тарифы'
        constraints = [models.CheckConstraint(condition=models.Q(amount__gte=0, days__gt=0), name='valid_tariff')]


class Subscription(models.Model):
    ACCESS = [('trial', 'Пробный'), ('paid', 'Платный'), ('free', 'Бесплатный бессрочный'),
              ('custom', 'Индивидуальный до даты')]
    access_kind = models.CharField('Тип доступа', max_length=12, choices=ACCESS, blank=True, default='')
    owner_invitation = models.OneToOneField('users.Invitation', on_delete=models.SET_NULL,
                                           null=True, editable=False, related_name='owner_subscription')

    tariff = models.ForeignKey(Tariff, verbose_name='Тариф из списка', null=True, blank=True, on_delete=models.PROTECT)
    grace = models.PositiveSmallIntegerField('Льготный период, дней', default=0)
    enforce_expiry = models.BooleanField('Приостановить после льготного периода', default=False)
    suspend_links = models.BooleanField('Закрывать публичные ссылки при приостановке', default=False)

    company = models.OneToOneField('users.Company', on_delete=models.CASCADE, verbose_name='Компания')
    plan = models.CharField('Тариф', max_length=100)
    trial = models.BooleanField('Пробный период', default=False)
    until = models.DateField('Включительно по', null=True, blank=True)
    suspended = models.BooleanField('Приостановить доступ к приложению', default=False)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Подписки'
        verbose_name = 'Подписка'

    def __str__(self):
        return f'{self.company.name} — {self.plan}'


class PlatformEvent(models.Model):
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=100)
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name_plural = 'События платформы'


class AppSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    started = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()
    revoked = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = 'Сеансы приложения'
        permissions = [('revoke_session', 'Завершение сеансов приложения')]


class SupportScreenshot(models.Model):
    message = models.OneToOneField(SupportMessage, on_delete=models.CASCADE)
    image = models.BinaryField()
    digest = models.CharField(max_length=64)


class SupportNote(models.Model):
    thread = models.ForeignKey(SupportThread, on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    body = models.TextField(max_length=4000)
    created = models.DateTimeField(auto_now_add=True)


class Renewal(models.Model):
    reference = models.CharField(max_length=128, unique=True)
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    until = models.DateField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Продления'


class Assistance(models.Model):
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    specialist = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='+', on_delete=models.PROTECT)
    reason = models.CharField(max_length=240)
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()
    approved = models.DateTimeField(null=True)
    ended = models.DateTimeField(null=True)

    class Meta:
        verbose_name_plural = 'Технический доступ'
        permissions = [('diagnose_company', 'Запросить технический доступ')]


class ImportBatch(models.Model):
    references = models.JSONField(default=list, editable=False)
    company = models.ForeignKey('users.Company', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    kind = models.CharField(max_length=24)
    digest = models.CharField(max_length=64)
    count = models.PositiveIntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'История импорта'
        unique_together = [('company','kind','digest')]


class PlatformDefaults(models.Model):
    section = models.CharField(max_length=32, unique=True)
    data = models.JSONField()
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name_plural = 'Настройки платформы'

    def __str__(self):
        return self.section
