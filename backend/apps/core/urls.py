from django.http import JsonResponse
from rest_framework.routers import DefaultRouter
from .notebook import PersonalNoteViewSet
from django.urls import path
from .responsibility import OrderResponsiblesView
from .assistant import AssistantView
from .imports import ImportView
from .assistance import OwnerRequests
from .help import HelpProgressView, SupportMessagesView, ArticlesView, QuickView, SupportSummary, ScreenshotView

router = DefaultRouter()
router.register('personal-notes', PersonalNoteViewSet, basename='personal-note')
urlpatterns = [
    path('events/stream/', lambda request: JsonResponse({'detail': 'SSE requires ASGI.'}, status=503)),
    path('order-responsibles/', OrderResponsiblesView.as_view()),
    path('help/progress/', HelpProgressView.as_view()),
    path('imports/<str:kind>/',ImportView.as_view()),
    path('help/assistant/',AssistantView.as_view()),
    path('help/assistance/',OwnerRequests.as_view()),
    path('help/articles/', ArticlesView.as_view()),
    path('help/quick/', QuickView.as_view()),
    path('help/summary/', SupportSummary.as_view()),
    path('help/support/<int:pk>/screenshot/', ScreenshotView.as_view()),
    path('help/support/', SupportMessagesView.as_view()),
] + router.urls
