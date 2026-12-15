import uuid
import os
from io import BytesIO
from hashlib import sha256
from PIL import Image, ImageOps
from django.db.models import Exists, OuterRef
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from .models import SupportScreenshot
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from users.access import user_permission_codes
from .models import SupportRead, SupportThread, KnowledgeArticle
from users.models import CompanyMembership
from .models import HelpProgress, SupportMessage


def require_company(user):
    if not user.is_active or not user.company_id or not CompanyMembership.objects.filter(
        user=user, company_id=user.company_id, status=CompanyMembership.STATUS_ACTIVE,
    ).exists():
        raise PermissionDenied('Active company membership required.')


def can_contact_support(user):
    return bool(user.is_company_admin or user.company.created_by_id == user.pk)


def reminder_due(progress):
    now = timezone.now()
    return bool(not progress.dismissed and not progress.opened_at and progress.shows < 4
                and now < progress.started_at + timedelta(days=30)
                and (not progress.last_shown_at or now >= progress.last_shown_at + timedelta(days=7)))


class HelpActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['shown', 'opened', 'dismiss'])


class HelpProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        require_company(request.user)
        progress, _ = HelpProgress.objects.get_or_create(user=request.user, company=request.user.company)
        return Response({'reminder_due': reminder_due(progress), 'can_contact_support': can_contact_support(request.user),
                         'assistant_enabled': bool(os.getenv('ERP_LOCAL_MODEL')) and can_contact_support(request.user)})

    @transaction.atomic
    def post(self, request):
        require_company(request.user)
        serializer = HelpActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        HelpProgress.objects.get_or_create(user=request.user, company=request.user.company)
        progress = HelpProgress.objects.select_for_update().get(user=request.user, company=request.user.company)
        action = serializer.validated_data['action']
        accepted = False
        if action == 'shown' and reminder_due(progress):
            progress.last_shown_at = timezone.now()
            progress.shows += 1
            accepted = True
        elif action == 'opened':
            progress.opened_at = progress.opened_at or timezone.now()
        elif action == 'dismiss':
            progress.dismissed = True
        progress.save()
        return Response({'reminder_due': reminder_due(progress), 'accepted': accepted})


class SupportThrottle(UserRateThrottle):
    scope = 'support_messages'
    rate = '10/hour'


def encode_screenshot(upload):
    if upload.size > 3 * 1024 * 1024:
        raise serializers.ValidationError('Screenshot too large')
    try:
        with Image.open(upload, formats=['JPEG', 'PNG']) as img:
            if img.width * img.height > 12_000_000 or max(img.size) > 8000:
                raise serializers.ValidationError('Invalid dimensions')
            image = ImageOps.exif_transpose(img).convert('RGB')
            image.thumbnail((2200, 2200))
            output = BytesIO()
            image.save(output, format='JPEG', quality=88)
            return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise serializers.ValidationError('Invalid screenshot')


def image_response(image):
    response = HttpResponse(bytes(image), content_type='image/jpeg')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


class SupportMessageSerializer(serializers.ModelSerializer):
    screenshot = serializers.BooleanField(read_only=True, default=False)

    body = serializers.CharField(max_length=4000, allow_blank=False)

    class Meta:
        model = SupportMessage
        fields = ['id', 'body', 'is_reply', 'request_id', 'created_at', 'bot', 'screenshot', 'closed_request']
        read_only_fields = ['id', 'is_reply', 'created_at', 'bot', 'screenshot', 'closed_request']
        extra_kwargs = {'request_id': {'validators': []}}


class SupportAccess(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_company(request.user)
        if not can_contact_support(request.user):
            raise PermissionDenied('Only company administrators or the company creator may contact support.')


class SupportMessagesView(SupportAccess):
    def get_throttles(self):
        throttles = super().get_throttles()
        return throttles + [SupportThrottle()] if self.request.method == 'POST' else throttles

    def get(self, request):
        # Cursor pagination keeps the complete conversation available without an unbounded response.
        cursor = serializers.IntegerField(min_value=1)
        before = request.query_params.get('before')
        queryset = SupportMessage.objects.filter(company=request.user.company).annotate(
            screenshot=Exists(SupportScreenshot.objects.filter(message_id=OuterRef('pk'))))
        if before:
            queryset = queryset.filter(pk__lt=cursor.run_validation(before))
        rows = list(queryset.order_by('-id')[:51])
        more = len(rows) > 50
        rows = rows[:50]
        return Response({'results': SupportMessageSerializer(list(reversed(rows)), many=True).data,
                         'before': rows[-1].pk if more else None})

    @transaction.atomic
    def post(self, request):
        serializer = SupportMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        upload = request.FILES.get('screenshot')
        image = encode_screenshot(upload) if upload else None
        digest = sha256(image).hexdigest() if image else ''
        # Serialize new requests with an operator closing the same thread.
        SupportThread.objects.select_for_update().filter(company_id=request.user.company_id).first()
        message, created = SupportMessage.objects.get_or_create(
            request_id=values['request_id'],
            defaults={'company': request.user.company, 'author': request.user, 'body': values['body']},
        )
        if message.company_id != request.user.company_id or message.author_id != request.user.pk or message.is_reply or message.automatic:
            raise PermissionDenied()
        if message.body != values['body']:
            raise serializers.ValidationError({'request_id': 'This request was already used for another message.'})
        if not created:
            existing = SupportScreenshot.objects.filter(message=message).values_list('digest', flat=True).first()
            if (existing or '') != digest:
                raise serializers.ValidationError('Different attachment')
        elif image:
            SupportScreenshot.objects.create(message=message, image=image, digest=digest)
        message.screenshot = bool(image)
        if created:
            SupportThread.objects.update_or_create(company_id=message.company_id, defaults={'state': 'new'})
        return Response(SupportMessageSerializer(message).data, status=201 if created else 200)


class ArticlesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        require_company(request.user)
        codes = user_permission_codes(request.user)
        required = {
            **dict.fromkeys(('supplier-create', 'supplier', 'delivery', 'samples'), ['orders.supplier.view']),
            'links': ['orders.supplier.manage'], 'customer': ['orders.customer.view'],
            **dict.fromkeys(('order-prices', 'settlements', 'price-mode'), ['pricing.sale.view']),
            'pricing': ['pricing.cost.view', 'pricing.purchase.view'], 'products': ['products.view'],
            **dict.fromkeys(('warehouse', 'stock-control', 'analytics'), ['warehouse.view']),
            'counterparties': ['counterparties.view'],
            'supplier-reports': ['reports.financial.view', 'orders.supplier.view'],
            'customer-reports': ['reports.financial.view', 'orders.customer.view'],
        }
        data = []
        for article in KnowledgeArticle.objects.exclude(published={}):
            if article.slug == 'start' and not can_contact_support(request.user):
                continue
            if not set(required.get(article.slug, ())).issubset(codes):
                continue
            data.append({'id': article.slug, **article.published})
        return Response(data)


class QuickThrottle(UserRateThrottle):
    scope = 'quick_support'
    rate = '60/hour'


def quick_title(article, english):
    defaults = {'pricing': ('Как считается цена?', 'How is price calculated?'),
                'counterparties': ('Как работают депозиты?', 'How do deposits work?')}
    if article.slug in defaults:
        return defaults[article.slug][english]
    return article.published['title_en' if english else 'title']


class QuickView(SupportAccess):
    throttle_classes = [QuickThrottle]

    def get(self, request):
        return Response([{'slug': a.slug, 'title': quick_title(a, False), 'title_en': quick_title(a, True)}
                         for a in KnowledgeArticle.objects.filter(published__quick=True).order_by('id')])

    @transaction.atomic
    def post(self, request):
        request_id = serializers.UUIDField().run_validation(request.data.get('request_id'))
        slug = serializers.SlugField().run_validation(request.data.get('slug'))
        article = KnowledgeArticle.objects.filter(slug=slug, published__quick=True).first()
        if not article:
            raise serializers.ValidationError('Unknown question')
        suffix = '_en' if request.data.get('locale') == 'en' else ''
        company = request.user.company
        question, created = SupportMessage.objects.get_or_create(
            request_id=request_id, defaults=dict(company=company, author=request.user, automatic=True,
                                                 body=quick_title(article, bool(suffix))))
        if question.company_id != company.pk or question.author_id != request.user.pk or not question.automatic:
            raise PermissionDenied()
        if question.body != quick_title(article, bool(suffix)):
            raise serializers.ValidationError('Different question')
        if created:
            SupportMessage.objects.create(company=company, automatic=True, is_reply=True, bot=True,
                                          request_id=uuid.uuid4(), body=article.published['short'+suffix])
        return Response({'id': question.pk}, status=201 if created else 200)


class SupportSummary(SupportAccess):
    def get(self, request):
        user = request.user
        messages = SupportMessage.objects.filter(company_id=user.company_id)
        last = messages.order_by('-pk').first()
        cursor = SupportRead.objects.filter(user=user, company_id=user.company_id).first()
        unread = messages.filter(is_reply=True, bot=False, pk__gt=cursor.last_read if cursor else 0).count()
        return Response({'closed_request': last.closed_request if last else None, 'latest': last.pk if last else None, 'preview': last.body[:90] if last else '', 'unread': unread})

    def post(self, request):
        user = request.user
        pk = serializers.IntegerField(min_value=1).run_validation(request.data.get('id'))
        if not SupportMessage.objects.filter(pk=pk, company_id=user.company_id).exists():
            raise serializers.ValidationError('Invalid cursor')
        cursor, _ = SupportRead.objects.get_or_create(user=user, company_id=user.company_id)
        SupportRead.objects.filter(pk=cursor.pk, last_read__lt=pk).update(last_read=pk)
        return Response(status=204)


class ScreenshotView(SupportAccess):
    def get(self, request, pk):
        item = get_object_or_404(SupportScreenshot, message_id=pk, message__company_id=request.user.company_id)
        return image_response(item.image)
