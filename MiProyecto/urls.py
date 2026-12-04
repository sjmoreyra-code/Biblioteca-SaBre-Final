"""
URL configuration for MiProyecto project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    # Panel de administración predeterminado de Django
    path('admin/', admin.site.urls),

    # App Administrador
    path('', include('Administrador.urls')),

    # App Usuario
    path('usuario/', include('Usuario.urls')),   # Vincula todas las rutas de la app Usuario

    # Recuperación de usuario y contraseña por email
    path(
        'recuperar-cuenta/',
        auth_views.PasswordResetView.as_view(
            template_name='Usuario/recuperar_cuenta.html',
            email_template_name='Usuario/email_recuperar_cuenta.html',
            subject_template_name='Usuario/email_recuperar_asunto.txt',
            success_url='/recuperar-cuenta/enviado/'
        ),
        name='password_reset'
    ),
    path(
        'recuperar-cuenta/enviado/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='Usuario/recuperar_cuenta_enviado.html'
        ),
        name='password_reset_done'
    ),
    path(
        'recuperar-cuenta/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='Usuario/recuperar_cuenta_confirmar.html',
            success_url='/recuperar-cuenta/completado/'
        ),
        name='password_reset_confirm'
    ),
    path(
        'recuperar-cuenta/completado/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='Usuario/recuperar_cuenta_completado.html'
        ),
        name='password_reset_complete'
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)