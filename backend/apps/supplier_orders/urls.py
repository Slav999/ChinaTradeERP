from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import SupplierOrderViewSet, SupplierOrderStatusViewSet, SupplierOrderItemViewSet
from .supplier_portal import (SupplierPortalView, SupplierLinkManagementView, SupplierSubmissionsView,
                              SupplierAttachmentDownloadView)
from .payment_portal import (PaymentLinkView, PaymentCardView, PaymentPortalView,
                             PublicPaymentCardView, PaymentEmailRetryView)
from .logistics_portal import LogisticsLinkView, LogisticsPortalView, LogisticsTemplateView, LogisticsFileView
from .deposits import OrderDepositView, OrderDepositRefundView
from .deposit_email import DepositEmailRetryView

router = DefaultRouter()
router.register(r'supplier-order', SupplierOrderViewSet)
router.register(r'supplier-order-statuses', SupplierOrderStatusViewSet)
router.register(r'supplier-order-items', SupplierOrderItemViewSet)

urlpatterns = [
    path('supplier-order/<int:pk>/deposit-email/<int:email_id>/retry/', DepositEmailRetryView.as_view()),
    path('supplier-order/<int:pk>/deposit/', OrderDepositView.as_view()),
    path('supplier-order/<int:pk>/deposit/refund/', OrderDepositRefundView.as_view()),
    path('public/logistics-upload/', LogisticsPortalView.as_view()),
    path('public/logistics-upload/template/', LogisticsTemplateView.as_view()),
    path('supplier-order/<int:pk>/logistics-link/', LogisticsLinkView.as_view()),
    path('supplier-order/<int:pk>/logistics-files/<int:file_id>/', LogisticsFileView.as_view()),
    path('logistics-files/<int:file_id>/', LogisticsFileView.as_view()),
    path('public/payment-upload/', PaymentPortalView.as_view()),
    path('public/payment-upload/card/', PublicPaymentCardView.as_view()),
    path('supplier-order/<int:pk>/payment-link/', PaymentLinkView.as_view()),
    path('supplier-order/<int:pk>/payment-card/<int:payment_id>/', PaymentCardView.as_view()),
    path('supplier-order/<int:pk>/payment-email/<int:receipt_id>/retry/', PaymentEmailRetryView.as_view()),
    path('public/supplier-upload/', SupplierPortalView.as_view(), name='supplier-portal'),
    path('supplier-order/<int:pk>/supplier-link/', SupplierLinkManagementView.as_view()),
    path('supplier-order/<int:pk>/supplier-submissions/', SupplierSubmissionsView.as_view()),
    path('supplier-order/<int:pk>/supplier-files/<int:attachment_id>/', SupplierAttachmentDownloadView.as_view()),
    path('', include(router.urls)),
]
