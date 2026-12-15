from django.contrib import admin
from core.local_admin import language
from core.assistance import ask_owner, diagnostic
from django.urls import path, include
from django.conf.urls.static import static
from django.conf import settings

urlpatterns = [
    path('admin/assist/<int:pk>/', ask_owner, name='ask_owner'),
    path('admin/diagnostic/<int:pk>/', diagnostic, name='diagnostic'),
    path('admin/language/', language, name='platform_language'),
    path('admin/', admin.site.urls),
    path('api/auth/', include('users.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/', include('counterparties.urls')),
    path('api/', include('core.urls')),
    path('api/', include('products.urls')),
    path('api/', include('warehouse.urls')),
    path('api/', include('supplier_orders.urls')),
    path('api/', include('customer_orders.urls')),

]
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
