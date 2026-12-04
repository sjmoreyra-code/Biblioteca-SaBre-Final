from django.conf import settings
from django.db import models
from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator


AUDIO_VALIDATOR = FileExtensionValidator(
    allowed_extensions=["mp3", "wav", "ogg", "m4a", "webm"]
)


class PerfilUsuario(models.Model):
    # Relación Uno a Uno para extender el usuario de autenticación de Django
    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='perfil',
    )
    nombre = models.CharField(max_length=100)
    email = models.EmailField()
    alias = models.CharField(max_length=50)
    telefono = models.CharField(max_length=20)
    direccion = models.CharField(max_length=150)
    avatar = models.CharField(max_length=200, blank=True)
    avatar_imagen = models.ImageField(
    upload_to="avatares/",
    blank=True,
    null=True,
    )
    avatar_usar_url = models.BooleanField(default=False)
    fecha_registro = models.DateTimeField(auto_now_add=True)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.alias} ({self.nombre})"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.usuario and self.email and self.usuario.email != self.email:
            self.usuario.email = self.email
            self.usuario.save(update_fields=['email'])


class Turno(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        CONFIRMADO = "confirmado", "Confirmado"
        COMPLETADO = "completado", "Completado"
        CANCELADO = "cancelado", "Cancelado"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="turnos",
    )
    servicio = models.CharField(max_length=100, default="Atención general")
    fecha = models.DateField()
    hora = models.TimeField()
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    observaciones = models.CharField(max_length=255, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-hora"]

    def __str__(self):
        nombre_usuario = getattr(getattr(self.usuario, "perfil", None), "nombre", None) or self.usuario.get_username()
        return f"{nombre_usuario} - {self.servicio} ({self.fecha} {self.hora})"


class ExperienciaComunidad(models.Model):
    CATEGORIAS = [
        ("General", "General / Opinión Libre"),
        ("Audiolibros", "Audiolibros y Narración Sonora"),
        ("Macrotexto", "Macrotexto y Formato Braille"),
        ("Talleres", "Talleres y Grupos de Lectura"),
    ]

    autor = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="experiencias",
    )
    categoria = models.CharField(max_length=30, choices=CATEGORIAS, default="General")
    contenido = models.TextField(max_length=600, blank=True)
    audio = models.FileField(
        upload_to="comunidad/audios/",
        blank=True,
        null=True,
        validators=[AUDIO_VALIDATOR],
    )
    coincidencias = models.PositiveIntegerField(default=0)
    usuarios_coincidieron = models.ManyToManyField(
        PerfilUsuario,
        blank=True,
        related_name="experiencias_coincididas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]

    def __str__(self):
        return f"@{self.autor.alias} - {self.categoria} ({self.creado_en:%d/%m/%Y})"

class FotoExperiencia(models.Model):

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de revisión"
        APROBADA = "aprobada", "Aprobada"
        RECHAZADA = "rechazada", "Rechazada"

    experiencia = models.ForeignKey(
        ExperienciaComunidad,
        on_delete=models.CASCADE,
        related_name="fotos",
    )

    imagen = models.ImageField(
        upload_to="comunidad/experiencias/fotos/",
        validators=[
            FileExtensionValidator(
                allowed_extensions=["jpg", "jpeg", "png", "webp"]
            )
        ],
    )

    descripcion = models.CharField(
        max_length=200,
        blank=True,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )

    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]

    def __str__(self):
        return f"Foto de experiencia #{self.experiencia_id} - {self.get_estado_display()}"


class ValoracionComunidad(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de revisión"
        VERIFICADA = "verificada", "Verificada"

    autor = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="valoraciones",
    )
    item = models.CharField(max_length=120)
    puntuacion = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
    )
    audio = models.FileField(
        upload_to="comunidad/audios/",
        blank=True,
        null=True,
        validators=[AUDIO_VALIDATOR],
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.VERIFICADA,
    )
    revisada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="valoraciones_revisadas",
    )
    fecha_revision = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]

    def __str__(self):
        return f"@{self.autor.alias} -> {self.item} ({self.puntuacion or 'Pendiente'}/5)"


class SugerenciaComunidad(models.Model):
    TIPOS = [
        ("Nuevo Libro", "Solicitud de Nuevo Libro o Audiolibro"),
        ("Taller", "Propuesta de Taller / Actividad"),
        ("Accesibilidad", "Sugerencia de Accesibilidad"),
        ("Otro", "Otras Mejoras"),
    ]
    ESTADOS = [
        ("pendiente", "En Revisión"),
        ("aprobada", "Aprobada"),
        ("implementada", "Implementada"),
    ]

    autor = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="sugerencias",
    )
    tipo = models.CharField(max_length=30, choices=TIPOS, default="Nuevo Libro")
    titulo = models.CharField(max_length=120)
    detalle = models.TextField(max_length=800, blank=True)
    audio = models.FileField(
        upload_to="comunidad/audios/",
        blank=True,
        null=True,
        validators=[AUDIO_VALIDATOR],
    )
    estado = models.CharField(max_length=20, choices=ESTADOS, default="pendiente")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]

    def __str__(self):
        return f"[{self.get_estado_display()}] {self.titulo} (@{self.autor.alias})"


class ExperienciaSolidaria(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de revisión"
        APROBADA = "aprobada", "Aprobada"
        RECHAZADA = "rechazada", "Rechazada"
        OCULTA = "oculta", "Oculta por moderación"

    autor = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="experiencias_solidarias",
    )
    titulo = models.CharField(max_length=150)
    contenido = models.TextField(blank=True)
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado_en", "-id"]
        verbose_name = "Experiencia solidaria"
        verbose_name_plural = "Experiencias solidarias"

    def __str__(self):
        return f"{self.titulo} (@{self.autor.alias})"


class ArchivoExperienciaSolidaria(models.Model):
    class Tipo(models.TextChoices):
        FOTO = "foto", "Fotografía"
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"

    experiencia = models.ForeignKey(
        ExperienciaSolidaria,
        on_delete=models.CASCADE,
        related_name="archivos",
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    archivo = models.FileField(
        upload_to="experiencias_solidarias/",
    )
    descripcion = models.CharField(max_length=200, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "id"]
        verbose_name = "Archivo de experiencia solidaria"
        verbose_name_plural = "Archivos de experiencias solidarias"

    def __str__(self):
        return f"{self.get_tipo_display()} - Experiencia #{self.experiencia_id}"


class ComentarioExperienciaSolidaria(models.Model):
    class Estado(models.TextChoices):
        VISIBLE = "visible", "Visible"
        OCULTO = "oculto", "Oculto por moderación"

    experiencia = models.ForeignKey(
        ExperienciaSolidaria,
        on_delete=models.CASCADE,
        related_name="comentarios",
    )
    autor = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="comentarios_solidarios",
    )
    contenido = models.TextField(max_length=1000)
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.VISIBLE,
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "id"]
        verbose_name = "Comentario solidario"
        verbose_name_plural = "Comentarios solidarios"

    def __str__(self):
        return f"Comentario de @{self.autor.alias} en experiencia #{self.experiencia_id}"


class DenunciaExperienciaSolidaria(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de revisión"
        REVISADA = "revisada", "Revisada"
        DESESTIMADA = "desestimada", "Desestimada"

    experiencia = models.ForeignKey(
        ExperienciaSolidaria,
        on_delete=models.CASCADE,
        related_name="denuncias",
        null=True,
        blank=True,
    )
    comentario = models.ForeignKey(
        ComentarioExperienciaSolidaria,
        on_delete=models.CASCADE,
        related_name="denuncias",
        null=True,
        blank=True,
    )
    denunciante = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.CASCADE,
        related_name="denuncias_solidarias",
    )
    motivo = models.CharField(max_length=100)
    detalle = models.TextField(max_length=1000, blank=True)
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]
        verbose_name = "Denuncia de experiencia solidaria"
        verbose_name_plural = "Denuncias de experiencias solidarias"

    def __str__(self):
        return f"Denuncia #{self.id} - {self.get_estado_display()}"


class RegistroModeracionSolidaria(models.Model):
    class Accion(models.TextChoices):
        APROBAR = "aprobar", "Aprobación"
        RECHAZAR = "rechazar", "Rechazo"
        OCULTAR = "ocultar", "Ocultamiento"
        RESTAURAR = "restaurar", "Restauración"
        SUSPENDER = "suspender", "Suspensión de cuenta"
        LEVANTAR_SUSPENSION = "levantar_suspension", "Levantamiento de suspensión"

    administrador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="moderaciones_solidarias",
    )
    experiencia = models.ForeignKey(
        ExperienciaSolidaria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registros_moderacion",
    )
    comentario = models.ForeignKey(
        ComentarioExperienciaSolidaria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registros_moderacion",
    )
    usuario_afectado = models.ForeignKey(
        PerfilUsuario,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registros_moderacion_solidaria",
    )
    accion = models.CharField(max_length=30, choices=Accion.choices)
    motivo = models.TextField(max_length=1000, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-id"]
        verbose_name = "Registro de moderación solidaria"
        verbose_name_plural = "Registros de moderación solidaria"

    def __str__(self):
        return f"{self.get_accion_display()} - {self.creado_en:%d/%m/%Y %H:%M}"
