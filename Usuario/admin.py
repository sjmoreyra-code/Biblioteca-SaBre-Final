from django.contrib import admin
from .models import (
    PerfilUsuario,
    Turno,
    ExperienciaComunidad,
    FotoExperiencia,
    ValoracionComunidad,
    SugerenciaComunidad,
    ExperienciaSolidaria,
    ArchivoExperienciaSolidaria,
    ComentarioExperienciaSolidaria,
    DenunciaExperienciaSolidaria,
    RegistroModeracionSolidaria,
)


@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):
    list_display = ('id', 'nombre', 'alias', 'email', 'telefono')
    search_fields = ('nombre', 'alias', 'email')

@admin.register(Turno)
class TurnoAdmin(admin.ModelAdmin):
    list_display = ("usuario", "servicio", "fecha", "hora", "estado")
    list_filter = ("estado", "fecha", "servicio")
    search_fields = ("usuario__username", "usuario__email", "servicio")


@admin.register(ExperienciaComunidad)
class ExperienciaComunidadAdmin(admin.ModelAdmin):
    list_display = ("id", "autor", "categoria", "coincidencias", "creado_en")
    list_filter = ("categoria", "creado_en")
    search_fields = ("autor__alias", "contenido")

@admin.register(FotoExperiencia)
class FotoExperienciaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "experiencia",
        "descripcion",
        "estado",
        "creado_en",
    )
    list_filter = ("estado", "creado_en")
    search_fields = (
        "experiencia__autor__alias",
        "descripcion",
    )
    readonly_fields = ("creado_en",)

@admin.register(ValoracionComunidad)
class ValoracionComunidadAdmin(admin.ModelAdmin):
    list_display = (
        "id", "autor", "item", "puntuacion",
        "estado", "creado_en", "fecha_revision",
    )
    list_filter = ("estado", "puntuacion", "creado_en")
    search_fields = ("autor__alias", "item")
    readonly_fields = ("autor", "item", "audio", "creado_en", "revisada_por", "fecha_revision")

    def save_model(self, request, obj, form, change):
        if obj.puntuacion is not None:
            obj.estado = ValoracionComunidad.Estado.VERIFICADA
            obj.revisada_por = request.user
            from django.utils import timezone
            obj.fecha_revision = timezone.now()
        super().save_model(request, obj, form, change)


@admin.register(SugerenciaComunidad)
class SugerenciaComunidadAdmin(admin.ModelAdmin):
    list_display = ("id", "titulo", "autor", "tipo", "estado", "creado_en")
    list_filter = ("tipo", "estado", "creado_en")
    search_fields = ("titulo", "autor__alias", "detalle")

# =====================================================
# EXPERIENCIAS SOLIDARIAS
# =====================================================

@admin.register(ExperienciaSolidaria)
class ExperienciaSolidariaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "titulo",
        "autor",
        "estado",
        "creado_en",
    )
    list_filter = ("estado", "creado_en")
    search_fields = ("titulo", "contenido", "autor__alias")
    readonly_fields = ("creado_en", "actualizado_en")

    def save_model(self, request, obj, form, change):
        estado_anterior = None

        if change:
            estado_anterior = (
                ExperienciaSolidaria.objects
                .filter(pk=obj.pk)
                .values_list("estado", flat=True)
                .first()
            )

        super().save_model(request, obj, form, change)

        if change and estado_anterior != obj.estado:
            acciones = {
                ExperienciaSolidaria.Estado.APROBADA:
                    RegistroModeracionSolidaria.Accion.APROBAR,
                ExperienciaSolidaria.Estado.RECHAZADA:
                    RegistroModeracionSolidaria.Accion.RECHAZAR,
                ExperienciaSolidaria.Estado.OCULTA:
                    RegistroModeracionSolidaria.Accion.OCULTAR,
            }

            accion = acciones.get(obj.estado)

            if accion:
                RegistroModeracionSolidaria.objects.create(
                    administrador=request.user,
                    experiencia=obj,
                    accion=accion,
                    motivo="Cambio de estado desde el panel administrativo.",
                )


@admin.register(ArchivoExperienciaSolidaria)
class ArchivoExperienciaSolidariaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "experiencia",
        "tipo",
        "descripcion",
        "creado_en",
    )
    list_filter = ("tipo", "creado_en")
    search_fields = (
        "experiencia__titulo",
        "experiencia__autor__alias",
        "descripcion",
    )
    readonly_fields = ("creado_en",)


@admin.register(ComentarioExperienciaSolidaria)
class ComentarioExperienciaSolidariaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "experiencia",
        "autor",
        "estado",
        "creado_en",
    )
    list_filter = ("estado", "creado_en")
    search_fields = (
        "contenido",
        "autor__alias",
        "experiencia__titulo",
    )
    readonly_fields = ("creado_en",)

    def save_model(self, request, obj, form, change):
        estado_anterior = None

        if change:
            estado_anterior = (
                ComentarioExperienciaSolidaria.objects
                .filter(pk=obj.pk)
                .values_list("estado", flat=True)
                .first()
            )

        super().save_model(request, obj, form, change)

        if (
            change
            and estado_anterior != obj.estado
            and obj.estado == ComentarioExperienciaSolidaria.Estado.OCULTO
        ):
            RegistroModeracionSolidaria.objects.create(
                administrador=request.user,
                comentario=obj,
                experiencia=obj.experiencia,
                accion=RegistroModeracionSolidaria.Accion.OCULTAR,
                motivo="Comentario ocultado desde el panel administrativo.",
            )


@admin.register(DenunciaExperienciaSolidaria)
class DenunciaExperienciaSolidariaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "denunciante",
        "experiencia",
        "comentario",
        "motivo",
        "estado",
        "creado_en",
    )
    list_filter = ("estado", "motivo", "creado_en")
    search_fields = (
        "denunciante__alias",
        "motivo",
        "detalle",
    )
    readonly_fields = ("creado_en",)


@admin.register(RegistroModeracionSolidaria)
class RegistroModeracionSolidariaAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "administrador",
        "accion",
        "experiencia",
        "comentario",
        "usuario_afectado",
        "creado_en",
    )
    list_filter = ("accion", "creado_en")
    search_fields = (
        "administrador__username",
        "experiencia__titulo",
        "usuario_afectado__alias",
        "motivo",
    )
    readonly_fields = (
        "administrador",
        "experiencia",
        "comentario",
        "usuario_afectado",
        "accion",
        "motivo",
        "creado_en",
    )

    def has_add_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
         return True

    def has_delete_permission(self, request, obj=None):
        return False
