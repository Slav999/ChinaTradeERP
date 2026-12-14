from .notification_retention import recent_notices

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied, NotFound
from rest_framework.permissions import IsAuthenticated

from users.models import CompanyMembership
from .models import PersonalNote, NoteReminder


def active_note_user(user):
    return bool(user.company_id and user.is_active and CompanyMembership.objects.filter(
        company_id=user.company_id, user=user, status=CompanyMembership.STATUS_ACTIVE).exists())


class PersonalNoteSerializer(serializers.ModelSerializer):
    body = serializers.CharField(max_length=20000, trim_whitespace=False)
    class Meta:
        model = PersonalNote
        fields = ['id', 'kind', 'title', 'body', 'remind_at', 'is_done', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_body(self, value):
        if not value.strip():
            raise serializers.ValidationError('Enter note text.')
        return value

    def validate(self, attrs):
        due = attrs.get('remind_at')
        if due and due <= timezone.now() and due != getattr(self.instance, 'remind_at', None):
            raise serializers.ValidationError({'remind_at':'Choose a future reminder time.'})
        if attrs.get('is_done', getattr(self.instance, 'is_done', False)):
            attrs['remind_at'] = None
        return attrs


def sync_reminder(note):
    active = note.reminders.filter(cancelled_at__isnull=True).first()
    if active and (note.is_done or note.remind_at != active.due_at):
        active.cancelled_at = timezone.now()
        active.save(update_fields=['cancelled_at'])
        active = None
    if not active and not note.is_done and note.remind_at:
        NoteReminder.objects.create(note=note, due_at=note.remind_at)


class PersonalNoteViewSet(viewsets.ModelViewSet):
    serializer_class = PersonalNoteSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not active_note_user(request.user):
            raise PermissionDenied()

    def get_queryset(self):
        queryset = PersonalNote.objects.filter(user=self.request.user, company_id=self.request.user.company_id)
        if self.request.method in {'PUT','PATCH','DELETE'}:
            queryset = queryset.select_for_update()
        return queryset

    @transaction.atomic
    def perform_create(self, serializer):
        note = serializer.save(user=self.request.user, company_id=self.request.user.company_id)
        sync_reminder(note)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        sync_reminder(serializer.save())

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)


def reminders_for(user):
    if not active_note_user(user):
        return NoteReminder.objects.none()
    now = timezone.now()
    return recent_notices(NoteReminder.objects.filter(note__user=user, note__company_id=user.company_id,
        note__is_done=False, cancelled_at__isnull=True, hidden_at__isnull=True,
        due_at__lte=now), 'due_at', now)


def note_notification_items(user):
    return [{
        'key':f'note_reminder:{reminder.pk}', 'kind':'note_reminder', 'source_id':reminder.pk,
        'severity':'info', 'title':reminder.note.title or next((line.strip() for line in reminder.note.body.splitlines() if line.strip()), '')[:80],
        'message':reminder.note.body, 'created_at':reminder.due_at, 'is_read':reminder.read_at is not None,
        'is_resolved':False, 'action':None, 'payload':{'note_id':reminder.note_id,'company_id':reminder.note.company_id},
    } for reminder in reminders_for(user).select_related('note').order_by('-due_at','-pk')]


def update_note_notice(user, source_id, hide=False):
    pk = serializers.IntegerField(min_value=1).run_validation(source_id)
    reminder = reminders_for(user).filter(pk=pk).first()
    if not reminder:
        raise NotFound('Notification was not found.')
    now = timezone.now()
    reminder.read_at = reminder.read_at or now
    if hide:
        reminder.hidden_at = now
    reminder.save(update_fields=['read_at','hidden_at'])
