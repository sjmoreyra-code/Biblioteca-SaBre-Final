from django.urls import path
from . import views
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('', views.index_usuario, name='index_usuario'),
    path('catalogo/', views.catalogo_usuario, name='usuario_catalogo'),
    path('catalogo/libro/<int:id>/', views.detalle_libro_usuario, name='usuario_detalle_libro'),
    path('catalogo/libro/<int:id>/solicitar/', views.solicitar_prestamo, name='solicitar_prestamo'),
    path('catalogo/libro/<int:id>/reservar/', views.reservar_libro, name='reservar_libro'),
    path('reservas/<int:id>/cancelar/', views.cancelar_reserva, name='cancelar_reserva'),
    path('reservas/<int:id>/retirar/', views.retirar_reserva, name='retirar_reserva'),
    path('prestamos/', views.prestamos_usuario, name='usuario_prestamos'),
    path('historial/', views.historial_usuario, name='usuario_historial'),
    path('comunidad/', views.comunidad_usuario, name='usuario_comunidad'),
    path('colaboracion-solidaria/', views.colaboracion_solidaria, name='usuario_colaboracion_solidaria'),
    path('experiencias-solidarias/', views.experiencias_solidarias, name='usuario_experiencias_solidarias'),
    path('perfil/', views.perfil_usuario, name='usuario_perfil'),
    path('registro/', views.registrar_usuario, name='registro_usuario'),
    path('login/', views.login_usuario, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path("api/estado-turno/", views.api_estado_turno, name="api_estado_turno"),
    path("turnos/solicitar/", views.solicitar_turno, name="usuario_solicitar_turno"),
    path("turnos/<int:turno_id>/modificar/", views.modificar_turno, name="modificar_turno"),
    path("turnos/<int:turno_id>/eliminar/", views.eliminar_turno, name="eliminar_turno"),
    path('audiolibros/', views.audiolibros_usuario, name='audiolibros_usuario'),
    path("usuario/braille/", views.braille_usuario, name="braille_usuario"),
    path("usuario/talleres/", views.talleres_usuario, name="talleres_usuario"),
    path("usuario/informatica/", views.informatica_usuario, name="informatica_usuario"),
    path('comunidad/coincidir/<int:exp_id>/', views.coincidir_experiencia, name='coincidir_experiencia'),
    path('comunidad/experiencia/<int:exp_id>/eliminar/', views.eliminar_experiencia_usuario, name='eliminar_experiencia_usuario'),
    path('comunidad/valoracion/<int:val_id>/eliminar/', views.eliminar_valoracion_usuario, name='eliminar_valoracion_usuario'),
    path('comunidad/sugerencia/<int:sug_id>/eliminar/', views.eliminar_sugerencia_usuario, name='eliminar_sugerencia_usuario'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
