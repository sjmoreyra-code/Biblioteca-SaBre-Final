import os
import logging
import subprocess
import tempfile
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.db import transaction
from django.db.models import Avg, F, Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST
from Administrador.models import Libros, Prestamos, Reservas
from .forms import EditarPerfilForm, RegistroUsuarioForm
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
from django.conf import settings
from django.core.mail import send_mail
from PIL import Image, UnidentifiedImageError


logger = logging.getLogger(__name__)


MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB
EXTENSIONES_AUDIO = {".mp3", ".wav", ".ogg", ".m4a", ".webm"}

# Configuración exclusiva de Experiencias Solidarias.
MAX_DURACION_MEDIA_SOLIDARIA = 180  # 3 minutos en segundos

FFPROBE_PATH = (
    r"C:\Users\user\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg.Shared_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-9.1-full_build-shared\bin\ffprobe.exe"
)


def _validar_duracion_media_solidaria(archivo):
    """
    Verifica la duración real de un audio o video.
    Límite exclusivo de Experiencias Solidarias: 180 segundos.
    """

    if not archivo:
        return "No se recibió ningún archivo."

    if not os.path.isfile(FFPROBE_PATH):
        logger.error("No se encontró FFprobe en la ruta configurada.")
        return "No se pudo verificar la duración del archivo."

    ruta_temporal = None

    try:
        extension = os.path.splitext(archivo.name or "")[1].lower()

        archivo.seek(0)

        with tempfile.NamedTemporaryFile(
            suffix=extension,
            delete=False
        ) as temporal:
            ruta_temporal = temporal.name

            for fragmento in archivo.chunks():
                temporal.write(fragmento)

        resultado = subprocess.run(
            [
                FFPROBE_PATH,
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                ruta_temporal,
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

        if resultado.returncode != 0 or not resultado.stdout.strip():
            return "El archivo no pudo analizarse. Verificá que sea un video válido."

        duracion = float(resultado.stdout.strip())

        if not (0 < duracion <= MAX_DURACION_MEDIA_SOLIDARIA):
            return "El video debe durar más de cero y como máximo 3 minutos."

        return None

    except (ValueError, OSError, subprocess.SubprocessError):
        logger.exception(
            "Error al verificar la duración de un archivo solidario."
        )
        return "No se pudo verificar la duración del archivo."

    finally:
        if ruta_temporal and os.path.exists(ruta_temporal):
            try:
                os.remove(ruta_temporal)
            except OSError:
                logger.warning(
                    "No se pudo eliminar el archivo temporal de validación."
                )

        archivo.seek(0)

MAX_FOTOS_EXPERIENCIA = 5
MAX_FOTO_BYTES = 5 * 1024 * 1024

FORMATOS_FOTO = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


def _validar_fotos_experiencia(fotos):
    if len(fotos) > MAX_FOTOS_EXPERIENCIA:
        return "Podés adjuntar un máximo de 5 fotografías."

    for foto in fotos:
        extension = os.path.splitext(foto.name or "")[1].lower()

        if extension not in FORMATOS_FOTO:
            return "Las fotografías deben estar en JPG, JPEG, PNG o WEBP."

        if foto.size > MAX_FOTO_BYTES:
            return "Cada fotografía debe pesar como máximo 5 MB."

        try:
            foto.seek(0)

            with Image.open(foto) as imagen:
                if imagen.format != FORMATOS_FOTO[extension]:
                    return "El formato real de una fotografía no coincide con su extensión."

                imagen.verify()

        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            return "Una de las fotografías no es válida o está dañada."

        finally:
            foto.seek(0)

    return None


def _validar_archivo_audio(archivo):
    if not archivo:
        return None
    ext = os.path.splitext(archivo.name or "")[1].lower()
    if ext not in EXTENSIONES_AUDIO:
        return "Formato de audio no permitido. Usá MP3, WAV, OGG, M4A o WEBM."
    if archivo.size > MAX_AUDIO_BYTES:
        return "El archivo de audio supera el límite de 10 MB."
    return None


def registrar_usuario(request):
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            password = form.cleaned_data['password']
            confirm_password = form.cleaned_data['confirm_password']
            if password != confirm_password:
                form.add_error('confirm_password', 'Las contraseñas no coinciden.')
            else:
                with transaction.atomic():
                    user = form.save(commit=False)
                    user.set_password(password)
                    user.save()
                    PerfilUsuario.objects.create(
                        usuario=user,
                        nombre=f"{user.first_name} {user.last_name}".strip() or user.username,
                        email=user.email,
                        alias=user.username,
                        telefono='',
                        direccion=''
                    )
                messages.success(request, 'Tu cuenta fue creada. Ya podés iniciar sesión.')
                return redirect('login')
    else:
        form = RegistroUsuarioForm()
    return render(request, 'Usuario/registro.html', {'form': form})


def login_usuario(request):
    if request.user.is_authenticated:
        return redirect('index_usuario')

    error_login = None

    # Recuperar el destino solicitado.
    next_url = request.GET.get('next') or request.POST.get('next')

    # Validar que el destino pertenezca al propio sitio.
    next_seguro = None

    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure()
    ):
        next_seguro = next_url

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)

        if form.is_valid():
            user = form.get_user()

            if not user.is_active:
                error_login = 'La cuenta está desactivada.'

            elif user.is_staff or user.is_superuser or not PerfilUsuario.objects.filter(usuario=user).exists():
                error_login = 'Acceso denegado: Esta cuenta no posee permisos de usuario.'

            else:
                login(request, user)
                messages.success(request, f'Bienvenido/a {user.username}.')
                return redirect(next_seguro or 'index_usuario')

        else:
            error_login = 'Usuario o contraseña incorrectos.'

    else:
        form = AuthenticationForm()

    return render(request, 'Usuario/login.html', {
        'form': form,
        'error_login': error_login,
        'next': next_seguro,
    })


@login_required
def perfil_usuario(request):
    perfil = _obtener_perfil_lector(request.user)

    if request.method == 'POST':
        form = EditarPerfilForm(
            request.POST,
            request.FILES,
            instance=perfil
        )

        imagen_nueva = bool(request.FILES.get('avatar_imagen'))

        if form.is_valid():
            avatar_url_nueva = form.cleaned_data.get('avatar') or ''

            perfil = form.save(commit=False)

            # Seleccionar la modalidad de avatar elegida.
            if imagen_nueva:
                perfil.avatar_usar_url = False
            else:
                perfil.avatar_usar_url = bool(avatar_url_nueva)

            # Respetar el nombre que la persona acaba de editar en su perfil.
            if not perfil.nombre:
                perfil.nombre = request.user.get_full_name() or request.user.username

            if not perfil.email:
                perfil.email = request.user.email or f"{request.user.username}@sin-correo.local"

            perfil.save()

            messages.success(
                request,
                'Tu perfil fue actualizado correctamente.'
            )
            return redirect('usuario_perfil')

        else:
            messages.error(
                request,
                'Revisá los campos marcados antes de guardar.'
            )

    else:
        form = EditarPerfilForm(instance=perfil)

    return render(request, 'Usuario/perfil.html', {
        'form': form,
        'perfil': perfil,
        'usuario': request.user,
    })



def comunidad_usuario(request):
    perfil = _obtener_perfil_lector(request.user) if request.user.is_authenticated else None
    tab_activa = request.GET.get('tab', 'experiencias')

    def _notificar_correo_comunidad(asunto, cuerpo):
        # Destino administrativo: puede configurarse en settings.py.
        # Se conserva el correo que ya utilizaba Biblioteca SaBré como valor predeterminado.
        destinatario = getattr(
            settings,
            "EMAIL_COMUNIDAD_DESTINO",
            "sjmoreyra@gmail.com",
        )

        if not destinatario:
            logger.error("No está configurado EMAIL_COMUNIDAD_DESTINO.")
            return False

        try:
            enviados = send_mail(
                subject=asunto,
                message=cuerpo,
                from_email=(
                    getattr(settings, "DEFAULT_FROM_EMAIL", None)
                    or getattr(settings, "EMAIL_HOST_USER", None)
                ),
                recipient_list=[destinatario],
                fail_silently=False,
            )

            if enviados != 1:
                logger.error(
                    "Django no confirmó el envío del correo de Comunidad. Asunto: %s",
                    asunto,
                )
                return False

            return True

        except Exception:
            logger.exception(
                "No se pudo enviar el correo de Comunidad. Asunto: %s",
                asunto,
            )
            return False

    if request.method == 'POST':
        if not request.user.is_authenticated:
            messages.warning(
                request,
                'Iniciá sesión para publicar, valorar o enviar sugerencias.'
            )
            return redirect('login')

        accion = request.POST.get('accion', '').strip()

        if accion == 'experiencia':
            categoria = request.POST.get('categoria', 'General').strip()
            contenido = request.POST.get('contenido', '').strip()
            audio_archivo = request.FILES.get('audio')
            audio_rechazado = request.POST.get('audio_rechazado', '') == '1'
            fotos_archivos = request.FILES.getlist('fotos')

            categorias_validas = dict(ExperienciaComunidad.CATEGORIAS).keys()

            if categoria not in categorias_validas:
                categoria = 'General'

            # Validación independiente de fotografías.
            error_fotos = _validar_fotos_experiencia(fotos_archivos)

            if error_fotos:
                messages.error(request, error_fotos)
                return redirect('/usuario/comunidad/?tab=experiencias')

            error_audio = _validar_archivo_audio(audio_archivo)

            if error_audio:
                messages.error(request, error_audio)
                _notificar_correo_comunidad(
                    asunto=f"[Biblioteca SaBré] Audio no adjuntado en experiencia de @{perfil.alias}",
                    cuerpo=(
                        f"Alias del lector: @{perfil.alias}\n"
                        f"Categoría: {categoria}\n"
                        f"Estado del audio: NO SE PUDO ADJUNTAR ({error_audio})\n"
                        f"Acción requerida: Revisar publicación en el muro de Comunidad.\n\n"
                        f"Texto:\n{contenido or '(Sin texto)'}"
                    ),
                )
                return redirect('/usuario/comunidad/?tab=experiencias')

            if len(contenido) < 5 and not audio_archivo:
                messages.error(
                    request,
                    'Escribí un comentario de al menos 5 caracteres o grabá/subí un audio.'
                )
                return redirect('/usuario/comunidad/?tab=experiencias')

            try:
                exp_creada = ExperienciaComunidad.objects.create(
                    autor=perfil,
                    categoria=categoria,
                    contenido=contenido,
                    audio=audio_archivo,
                )

                audio_ok = bool(
                    audio_archivo
                    and exp_creada.audio
                    and exp_creada.audio.size > 0
                )

                if audio_archivo and not audio_ok:
                    messages.warning(
                        request,
                        'Se publicó tu experiencia, pero el audio quedó vacío o no se pudo adjuntar. Ya avisamos para revisarlo en el muro.'
                    )

            except Exception as exc:
                exp_creada = ExperienciaComunidad.objects.create(
                    autor=perfil,
                    categoria=categoria,
                    contenido=contenido,
                    audio=None,
                )
                audio_ok = False

                messages.warning(
                    request,
                    f'Se publicó tu experiencia, pero no se pudo adjuntar el audio ({exc}). Ya avisamos para revisarlo en el muro.'
                )

             # Guardar fotografías asociadas a la experiencia.
            for foto in fotos_archivos:
                FotoExperiencia.objects.create(
                    experiencia=exp_creada,
                    imagen=foto,
                    estado=FotoExperiencia.Estado.PENDIENTE,
                )

            estado_audio_mail = (
                f"Adjuntado correctamente ({exp_creada.audio.name})"
                if audio_ok
                else (
                    "NO SE PUDO ADJUNTAR — Revisar en el muro"
                    if (audio_archivo or audio_rechazado)
                    else "No se envió audio"
                )
            )

            _notificar_correo_comunidad(
                asunto=f"[Biblioteca SaBré] Nueva experiencia de @{perfil.alias} ({categoria})",
                cuerpo=(
                    f"Alias del lector: @{perfil.alias}\n"
                    f"Categoría: {categoria}\n"
                    f"Audio: {estado_audio_mail}\n\n"
                    f"Comentario:\n{contenido or '(Participación por audio)'}"
                ),
            )

            messages.success(
                request,
                'Tu experiencia fue publicada en el muro comunitario.'
            )
            return redirect('/usuario/comunidad/?tab=experiencias')

        elif accion == 'valoracion':
            item = request.POST.get('item', '').strip()
            puntuacion_recibida = request.POST.get('puntuacion', '').strip()
            audio_archivo = request.FILES.get('audio')
            audio_rechazado = request.POST.get('audio_rechazado', '') == '1'

            # La puntuación es opcional: puede enviarse solo audio.
            try:
                puntuacion = int(puntuacion_recibida)
                if puntuacion not in range(1, 6):
                    puntuacion = None
            except (TypeError, ValueError):
                puntuacion = None

            if not item:
                messages.error(
                    request,
                    'Elegí una obra o servicio para valorar.'
                )
                return redirect('/usuario/comunidad/?tab=valoraciones')

            # Validar el audio sin perder una puntuación manual válida.
            error_audio = _validar_archivo_audio(audio_archivo)

            if error_audio:
                if puntuacion is None:
                    messages.error(request, error_audio)
                    return redirect('/usuario/comunidad/?tab=valoraciones')

                audio_archivo = None
                messages.warning(
                    request,
                    'La puntuación se conservará, pero el audio no pudo adjuntarse.'
                )

            # Debe existir al menos una modalidad de valoración.
            if puntuacion is None and not audio_archivo:
                messages.error(
                    request,
                    'Seleccioná estrellas o grabá/subí un audio para enviar tu valoración.'
                )
                return redirect('/usuario/comunidad/?tab=valoraciones')

            try:
                # Guardar la valoración y conservar el estado pendiente.
                val_creada = ValoracionComunidad.objects.create(
                    autor=perfil,
                    item=item[:120],
                    puntuacion=puntuacion,
                    audio=audio_archivo,
                    estado=ValoracionComunidad.Estado.PENDIENTE,
                )

                audio_ok = bool(
                    val_creada.audio
                    and val_creada.audio.size > 0
                )

                if puntuacion is not None:
                    puntuacion_mail = f'{puntuacion}/5 estrellas'
                else:
                    puntuacion_mail = (
                        'No seleccionada: pendiente de asignación administrativa '
                        'después de escuchar el audio.'
                    )

                if audio_ok:
                    estado_audio_mail = (
                        f'Guardado correctamente: {val_creada.audio.name}'
                    )
                elif audio_rechazado or error_audio:
                    estado_audio_mail = 'No se pudo adjuntar; revisar el envío.'
                else:
                    estado_audio_mail = 'No enviado: valoración manual.'

                _notificar_correo_comunidad(
                    asunto=f'[Biblioteca SaBré] Nueva valoración pendiente: {item[:120]}',
                    cuerpo=(
                        'Hay una nueva valoración pendiente de revisión.\n\n'
                        f'Alias del lector: @{perfil.alias}\n'
                        f'Ítem valorado: {item[:120]}\n'
                        f'Puntuación: {puntuacion_mail}\n'
                        f'Audio: {estado_audio_mail}\n\n'
                        'Acción requerida: revisar la valoración en el panel '
                        'de Comunidad y verificarla administrativamente.\n'
                        'Si fue enviada por audio, escuchar la grabación y '
                        'asignar la puntuación expresada por el lector.\n\n'
                        'La valoración queda registrada como pendiente de revisión.'
                    ),
                )

                messages.success(
                    request,
                    f'Tu valoración de "{item}" fue enviada y quedó pendiente de revisión.'
                )

            except Exception:
                logger.exception(
                    'Error al guardar la valoración de la cuenta %s para el ítem %s.',
                    request.user.pk,
                    item[:120],
                )
                messages.error(
                    request,
                    'No se pudo guardar la valoración. Por favor, intentá nuevamente.'
                )

            return redirect('/usuario/comunidad/?tab=valoraciones')

        elif accion == 'sugerencia':
            tipo = request.POST.get('tipo', 'Nuevo Libro').strip()
            titulo = request.POST.get('titulo', '').strip()
            detalle = request.POST.get('detalle', '').strip()
            audio_archivo = request.FILES.get('audio')
            audio_rechazado = request.POST.get('audio_rechazado', '') == '1'

            tipos_validos = dict(SugerenciaComunidad.TIPOS).keys()

            if tipo not in tipos_validos:
                tipo = 'Nuevo Libro'

            error_audio = _validar_archivo_audio(audio_archivo)

            if error_audio:
                messages.error(request, error_audio)
                _notificar_correo_comunidad(
                    asunto=f"[Biblioteca SaBré] Audio no adjuntado en sugerencia de @{perfil.alias}: {titulo}",
                    cuerpo=(
                        f"Alias del lector: @{perfil.alias}\n"
                        f"Tipo de propuesta: {tipo}\n"
                        f"Título: {titulo}\n"
                        f"Estado del audio: NO SE PUDO ADJUNTAR ({error_audio})\n"
                        f"Acción requerida: Revisar sugerencia en el muro de Comunidad.\n\n"
                        f"Detalle:\n{detalle or '(Sin detalle escrito)'}"
                    ),
                )
                return redirect('/usuario/comunidad/?tab=sugerencias')

            if not titulo or (len(detalle) < 5 and not audio_archivo):
                messages.error(
                    request,
                    'Completá el título y el detalle o grabá/subí un audio con tu sugerencia.'
                )
                return redirect('/usuario/comunidad/?tab=sugerencias')

            try:
                sug_creada = SugerenciaComunidad.objects.create(
                    autor=perfil,
                    tipo=tipo,
                    titulo=titulo,
                    detalle=detalle,
                    audio=audio_archivo,
                )

                audio_ok = bool(
                    audio_archivo
                    and sug_creada.audio
                    and sug_creada.audio.size > 0
                )

                if audio_archivo and not audio_ok:
                    messages.warning(
                        request,
                        'Se registró tu sugerencia, pero el audio quedó vacío o no se pudo adjuntar. Ya avisamos para revisarlo en el muro.'
                    )

            except Exception as exc:
                SugerenciaComunidad.objects.create(
                    autor=perfil,
                    tipo=tipo,
                    titulo=titulo,
                    detalle=detalle,
                    audio=None,
                )
                audio_ok = False

                messages.warning(
                    request,
                    f'Se registró tu sugerencia, pero no se pudo adjuntar el audio ({exc}). Ya avisamos para revisarlo en el muro.'
                )

            if audio_archivo and not audio_ok:
                nota_audio = "\nAudio adjunto: NO SE PUDO ADJUNTAR — Revisar en el muro"
            elif audio_ok:
                nota_audio = f"\nAudio adjunto: Sí ({sug_creada.audio.name})"
            elif audio_rechazado:
                nota_audio = "\nAudio adjunto: NO SE PUDO ADJUNTAR — Revisar en el muro"
            else:
                nota_audio = "\nAudio adjunto: No"

            _notificar_correo_comunidad(
                asunto=f"[Biblioteca SaBré] Nueva sugerencia ({tipo}): {titulo}",
                cuerpo=(
                    f"Alias del lector: @{perfil.alias}\n"
                    f"Tipo de propuesta: {tipo}\n"
                    f"Título: {titulo}{nota_audio}\n\n"
                    f"Detalle:\n{detalle or '(Enviado por audio)'}"
                ),
            )

            messages.success(
                request,
                'Tu sugerencia fue enviada al equipo de Biblioteca SaBré.'
            )
            return redirect('/usuario/comunidad/?tab=sugerencias')

    experiencias = ExperienciaComunidad.objects.select_related('autor').all()[:30]
    sugerencias = SugerenciaComunidad.objects.select_related('autor').all()[:20]
    valoraciones = ValoracionComunidad.objects.select_related('autor').all()[:20]
    libros_catalogo = Libros.objects.all().order_by('titulo_libro')

    # Solo cuentan las valoraciones verificadas con puntuación válida.
    valoraciones_verificadas = ValoracionComunidad.objects.filter(
        estado=ValoracionComunidad.Estado.VERIFICADA,
        puntuacion__gte=1,
        puntuacion__lte=5,
    )

    stats_val = valoraciones_verificadas.aggregate(
        promedio=Avg("puntuacion")
    )

    total_valoraciones = valoraciones_verificadas.count()
    promedio_valoraciones = (
        round(stats_val["promedio"], 1)
        if stats_val["promedio"] is not None
        else 0
    )

    # Estadísticas dinámicas de todas las obras y servicios valorados.
    # Solo se incluyen valoraciones verificadas con puntuaciones válidas.
    stats_por_item = (
        valoraciones_verificadas
        .values("item")
        .annotate(
            promedio=Avg("puntuacion"),
            cantidad=Count("id"),
        )
        .order_by("-cantidad", "item")
    )

    # Estadísticas por obra/servicio: únicamente valoraciones verificadas.
    libros_valorados = list(stats_por_item)

    # Preparar los datos para mostrar todas las obras y servicios.
    for obra in libros_valorados:
        if obra["promedio"] is not None:
            obra["promedio"] = round(obra["promedio"], 1)
            obra["porcentaje"] = round(float(obra["promedio"]) * 20, 1)
        else:
            obra["porcentaje"] = 0

    return render(request, 'Usuario/comunidad.html', {
        'perfil': perfil,
        'experiencias': experiencias,
        'sugerencias': sugerencias,
        'valoraciones': valoraciones,
        'libros_catalogo': libros_catalogo,
        'promedio_valoraciones': promedio_valoraciones,
        'total_valoraciones': total_valoraciones,
        'tab_activa': tab_activa,
        'libros_valorados': libros_valorados,
    })

@login_required
@require_POST
def coincidir_experiencia(request, exp_id):
    exp = get_object_or_404(ExperienciaComunidad, id=exp_id)
    perfil = _obtener_perfil_lector(request.user)

    if exp.usuarios_coincidieron.filter(id=perfil.id).exists():
        return JsonResponse({
            'ok': True,
            'ya_coincidio': True,
            'coincidencias': exp.coincidencias,
        })

    with transaction.atomic():
        exp.usuarios_coincidieron.add(perfil)
        ExperienciaComunidad.objects.filter(id=exp.id).update(coincidencias=F('coincidencias') + 1)

    exp.refresh_from_db(fields=['coincidencias'])
    return JsonResponse({
        'ok': True,
        'ya_coincidio': True,
        'coincidencias': exp.coincidencias,
    })


@require_POST
@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'Has cerrado sesión correctamente.')
    return redirect('index')


def index_usuario(request):
    return render(request, 'Usuario/index_usuario.html')


def catalogo_usuario(request):
    libros = list(Libros.objects.all().order_by('titulo_libro'))
    for libro in libros:
        prestamo_activo = Prestamos.objects.filter(
            libro=libro, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
        ).exists()
        libro.disponible_catalogo = libro.disponibilidad and not prestamo_activo
    categorias = (
        Libros.objects.exclude(genero_categoria__exact='')
        .values_list('genero_categoria', flat=True).distinct().order_by('genero_categoria')
    )
    return render(request, 'Usuario/catalogo.html', {
        'libros': libros,
        'categorias': categorias,
    })


def detalle_libro_usuario(request, id):
    libro = get_object_or_404(Libros, pk=id)
    reserva_propia = None
    prestamo_activo = Prestamos.objects.filter(
        libro=libro, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
    ).exists()
    libro.disponible_catalogo = libro.disponibilidad and not prestamo_activo
    if request.user.is_authenticated:
        perfil = PerfilUsuario.objects.filter(usuario=request.user).first()
        if perfil:
            reserva_propia = Reservas.objects.filter(
                usuario=perfil, libro=libro, estado__in=['pendiente', 'disponible']
            ).first()
    return render(request, 'Usuario/detalle_libro_db.html', {
        'libro': libro, 'reserva_propia': reserva_propia
    })


def _obtener_perfil_lector(user):
    perfil, _ = PerfilUsuario.objects.get_or_create(
        usuario=user,
        defaults={
            'nombre': user.get_full_name() or user.username,
            'email': user.email or f'{user.username}@sin-correo.local',
            'alias': user.username,
            'telefono': '',
            'direccion': '',
        }
    )
    return perfil


@login_required
@require_POST
def solicitar_prestamo(request, id):
    with transaction.atomic():
        libro = get_object_or_404(Libros.objects.select_for_update(), pk=id)
        perfil = _obtener_perfil_lector(request.user)
        prestamo_activo = Prestamos.objects.filter(
            libro=libro, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
        ).exists()
        if not libro.disponibilidad or prestamo_activo:
            messages.warning(request, 'Este libro no está disponible para préstamo. Podés reservarlo.')
            return redirect('usuario_catalogo')

        Prestamos.objects.create(
            usuario=perfil,
            libro=libro,
            fecha_prestamo=timezone.localdate(),
            fecha_devolucion_prevista=timezone.localdate() + timedelta(days=14),
        )
        libro.disponibilidad = False
        libro.save(update_fields=['disponibilidad'])

    messages.success(request, f'Se registró tu solicitud de préstamo de "{libro.titulo_libro}".')
    return redirect('usuario_prestamos')


@login_required
@require_POST
def reservar_libro(request, id):
    with transaction.atomic():
        libro = get_object_or_404(Libros.objects.select_for_update(), pk=id)
        perfil = _obtener_perfil_lector(request.user)
        prestamo_activo = Prestamos.objects.filter(
            libro=libro, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
        ).exists()
        if libro.disponibilidad and not prestamo_activo:
            messages.info(request, 'El libro está disponible. Podés solicitar el préstamo directamente.')
            return redirect('usuario_catalogo')
        reserva_existente = Reservas.objects.filter(
            usuario=perfil, libro=libro, estado__in=['pendiente', 'disponible']
        ).first()
        if reserva_existente:
            messages.info(request, 'Ya tenés una reserva activa para este libro.')
        else:
            Reservas.objects.create(usuario=perfil, libro=libro, estado='pendiente')
            messages.success(request, f'Tu reserva de "{libro.titulo_libro}" quedó registrada.')
    return redirect('usuario_prestamos')


@login_required
@require_POST
def cancelar_reserva(request, id):
    reserva = get_object_or_404(
        Reservas, pk=id, usuario__usuario=request.user, estado__in=['pendiente', 'disponible']
    )
    libro = reserva.libro
    reserva.estado = 'cancelada'
    reserva.save(update_fields=['estado'])
    _sincronizar_disponibilidad(libro)
    messages.info(request, f'Cancelaste la reserva de "{libro.titulo_libro}".')
    return redirect('usuario_prestamos')


@login_required
@require_POST
def retirar_reserva(request, id):
    with transaction.atomic():
        reserva = get_object_or_404(
            Reservas.objects.select_for_update().select_related('libro', 'usuario'),
            pk=id, usuario__usuario=request.user, estado='disponible'
        )
        libro = Libros.objects.select_for_update().get(pk=reserva.libro_id)
        perfil = _obtener_perfil_lector(request.user)
        Prestamos.objects.create(
            usuario=perfil, libro=libro, fecha_prestamo=timezone.localdate(),
            fecha_devolucion_prevista=timezone.localdate() + timedelta(days=14),
        )
        reserva.estado = 'retirada'
        reserva.save(update_fields=['estado'])
        libro.disponibilidad = False
        libro.save(update_fields=['disponibilidad'])
    messages.success(request, f'La reserva de "{libro.titulo_libro}" se convirtió en préstamo.')
    return redirect('usuario_prestamos')


def _sincronizar_disponibilidad(libro):
    prestamo_activo = Prestamos.objects.filter(
        libro=libro, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
    ).exists()
    if prestamo_activo:
        libro.disponibilidad = False
        libro.save(update_fields=['disponibilidad'])
        return

    siguiente_reserva = Reservas.objects.filter(libro=libro, estado='pendiente').order_by('fecha_reserva', 'id').first()
    if siguiente_reserva:
        siguiente_reserva.estado = 'disponible'
        siguiente_reserva.save(update_fields=['estado'])
        libro.disponibilidad = False
    else:
        libro.disponibilidad = True
    libro.save(update_fields=['disponibilidad'])


@login_required
def prestamos_usuario(request):
    perfil = _obtener_perfil_lector(request.user)
    prestamos = Prestamos.objects.filter(
        usuario=perfil, fecha_devolucion__isnull=True, fecha_devolucion_real__isnull=True
    ).select_related('libro').order_by('-fecha_prestamo')
    reservas = Reservas.objects.filter(
        usuario=perfil, estado__in=['pendiente', 'disponible']
    ).select_related('libro').order_by('fecha_reserva')
    return render(request, 'Usuario/prestamos.html', {
        'prestamos': prestamos, 'reservas': reservas
    })


@login_required
def historial_usuario(request):
    perfil = _obtener_perfil_lector(request.user)
    prestamos = Prestamos.objects.filter(
        usuario=perfil
    ).select_related('libro').order_by('-fecha_prestamo')
    reservas_usuario = Reservas.objects.filter(
        usuario=perfil
    ).select_related('libro').order_by('-fecha_reserva', '-id')
    turnos_usuario = Turno.objects.filter(
        usuario=request.user
    ).order_by('-fecha', '-hora', '-id')
    return render(request, 'Usuario/historial.html', {
        'prestamos': prestamos,
        'reservas_usuario': reservas_usuario,
        'turnos_usuario': turnos_usuario,
    })


def colaboracion_solidaria(request):
    return render(request, 'Usuario/colaboracion_solidaria.html')


def experiencias_solidarias(request):

    if request.method == 'POST':

        if not request.user.is_authenticated:
            messages.warning(
                request,
                'Iniciá sesión para compartir tu experiencia solidaria.'
            )
            return redirect('login')

        accion = request.POST.get('accion', '').strip()
        tipo = request.POST.get('tipo', '').strip()

        if accion != 'publicar_experiencia_solidaria':
            messages.error(
                request,
                'La solicitud de publicación no es válida.'
            )
            return redirect('usuario_experiencias_solidarias')

        titulo = request.POST.get('titulo', '').strip()
        contenido = request.POST.get('contenido', '').strip()

        if not titulo or len(titulo) > 150:
            messages.error(
                request,
                'Ingresá un título válido de hasta 150 caracteres.'
            )
            return redirect('usuario_experiencias_solidarias')

        # RECEPCIÓN DE FOTOGRAFÍAS
        if tipo == 'foto':

            archivos = request.FILES.getlist('fotos')

            if not archivos:
                messages.error(
                    request,
                    'Seleccioná al menos una fotografía.'
                )
                return redirect('usuario_experiencias_solidarias')

            error_archivos = _validar_fotos_experiencia(archivos)

            if error_archivos:
                messages.error(request, error_archivos)
                return redirect('usuario_experiencias_solidarias')

            tipo_archivo = ArchivoExperienciaSolidaria.Tipo.FOTO
            mensaje_exito = (
                'Tus fotografías fueron enviadas correctamente '
                'y quedaron pendientes de revisión.'
            )

        # RECEPCIÓN DE VIDEOS
        elif tipo == 'video':

            archivo_media = request.FILES.get('archivo_media')

            if not archivo_media:
                messages.error(
                    request,
                    'Seleccioná un video para compartir.'
                )
                return redirect('usuario_experiencias_solidarias')

            extension = os.path.splitext(
                archivo_media.name or ''
            )[1].lower()

            if extension != '.mp4':
                messages.error(
                    request,
                    'Por el momento solamente se permiten videos MP4.'
                )
                return redirect('usuario_experiencias_solidarias')

            error_duracion = _validar_duracion_media_solidaria(
                archivo_media
            )

            if error_duracion:
                messages.error(request, error_duracion)
                return redirect('usuario_experiencias_solidarias')

            archivos = [archivo_media]
            tipo_archivo = ArchivoExperienciaSolidaria.Tipo.VIDEO
            mensaje_exito = (
                'Tu video fue enviado correctamente '
                'y quedó pendiente de revisión.'
            )

                    # RECEPCIÓN DE AUDIOS
        elif tipo == 'audio':

            archivo_media = request.FILES.get('archivo_media')

            if not archivo_media:
                messages.error(
                    request,
                    'Grabá o seleccioná un audio para compartir.'
                )
                return redirect('usuario_experiencias_solidarias')

            extension = os.path.splitext(
                archivo_media.name or ''
            )[1].lower()

            extensiones_audio = {
                '.webm',
                '.ogg',
                '.mp3',
                '.wav',
                '.m4a',
            }

            if extension not in extensiones_audio:
                messages.error(
                    request,
                    'El formato de audio no está permitido.'
                )
                return redirect('usuario_experiencias_solidarias')

            error_duracion = _validar_duracion_media_solidaria(
                archivo_media
            )

            if error_duracion:
                messages.error(request, error_duracion)
                return redirect('usuario_experiencias_solidarias')

            archivos = [archivo_media]
            tipo_archivo = ArchivoExperienciaSolidaria.Tipo.AUDIO

            mensaje_exito = (
                'Tu audio fue enviado correctamente '
                'y quedó pendiente de revisión.'
            )


        # RECEPCIÓN DE RELATOS ESCRITOS
        elif tipo == 'relato':

            if not contenido:
                messages.error(
                    request,
                    'Escribí tu relato antes de compartirlo.'
                )
                return redirect('usuario_experiencias_solidarias')

            archivos = []
            tipo_archivo = None

            mensaje_exito = (
                'Tu relato fue enviado correctamente '
                'y quedó pendiente de revisión.'
            )

        else:
            messages.error(
                request,
                'Esta modalidad todavía no está habilitada para recibir publicaciones.'
            )
            return redirect('usuario_experiencias_solidarias')

        perfil = _obtener_perfil_lector(request.user)

        try:
            with transaction.atomic():

                experiencia = ExperienciaSolidaria.objects.create(
                    autor=perfil,
                    titulo=titulo,
                    contenido=contenido,
                    estado=ExperienciaSolidaria.Estado.PENDIENTE,
                )

                for archivo in archivos:
                    ArchivoExperienciaSolidaria.objects.create(
                        experiencia=experiencia,
                        tipo=tipo_archivo,
                        archivo=archivo,
                        descripcion=contenido[:200],
                    )

            messages.success(request, mensaje_exito)

        except Exception:
            logger.exception(
                'Error al guardar una experiencia solidaria.'
            )
            messages.error(
                request,
                'No se pudo guardar tu publicación. Intentá nuevamente.'
            )

        return redirect('usuario_experiencias_solidarias')

    experiencias = (
        ExperienciaSolidaria.objects
        .filter(estado=ExperienciaSolidaria.Estado.APROBADA)
        .select_related('autor')
        .prefetch_related('archivos', 'comentarios')
        .order_by('-creado_en')
    )

    perfil = (
        _obtener_perfil_lector(request.user)
        if request.user.is_authenticated
        else None
    )

    return render(request, 'Usuario/experiencias_solidarias.html', {
        'experiencias': experiencias,
        'perfil': perfil,
    })

@login_required
def api_estado_turno(request):
    hoy = timezone.localdate()


    turno = (
        Turno.objects.filter(
            usuario=request.user,
            fecha__gte=hoy,
            estado__in=[Turno.Estado.PENDIENTE, Turno.Estado.CONFIRMADO],
        )
        .order_by("fecha", "hora")
        .first()
    )

    if not turno:
        turno = (
            Turno.objects.filter(usuario=request.user)
            .order_by("-fecha", "-hora")
            .first()
        )

    if not turno:
        return JsonResponse({
            "tiene_turno": False,
            "mensaje": (
                "No tenés turnos registrados actualmente en Biblioteca SaBré. "
                "Si necesitás solicitar uno, podés escribirnos por contacto o WhatsApp."
            ),
        })

    fecha_formateada = turno.fecha.strftime("%d/%m/%Y")
    hora_formateada = turno.hora.strftime("%H:%M")

    return JsonResponse({
        "tiene_turno": True,
        "estado": turno.get_estado_display(),
        "mensaje": (
            f"Tu turno de {turno.servicio} está {turno.get_estado_display().lower()} "
            f"para el {fecha_formateada} a las {hora_formateada}."
        ),
    })


SERVICIOS_TURNO = [
    "Atención general",
    "Retiro de préstamos / reservas",
    "Recursos en Braille",
    "Audiolibros y tiflotecnia",
    "Talleres y actividades",
]


HORA_MAXIMA_TURNO = timezone.datetime.strptime("18:00", "%H:%M").time()


@login_required
@require_http_methods(["GET", "POST"])
def solicitar_turno(request):
    hoy = timezone.localdate()

    if request.method == "POST":
        servicio = request.POST.get("servicio", "").strip()
        fecha_str = request.POST.get("fecha", "").strip()
        hora_str = request.POST.get("hora", "").strip()
        observaciones = request.POST.get("observaciones", "").strip()

        errores = []
        if servicio not in SERVICIOS_TURNO:
            errores.append("Seleccioná un servicio válido.")

        try:
            fecha_turno = timezone.datetime.strptime(fecha_str, "%Y-%m-%d").date()
            if fecha_turno < hoy:
                errores.append("La fecha del turno no puede ser anterior a hoy.")
        except ValueError:
            fecha_turno = None
            errores.append("Ingresá una fecha válida.")

        try:
            hora_turno = timezone.datetime.strptime(hora_str, "%H:%M").time()
            if hora_turno > HORA_MAXIMA_TURNO:
                errores.append("Los turnos presenciales son hasta las 18:00 hs. Para consultas virtuales (mensajería o email) tenés disponibilidad las 24 hs.")
        except ValueError:
            hora_turno = None
            errores.append("Ingresá un horario válido.")

        if errores:
            for err in errores:
                messages.error(request, err)
        else:
            Turno.objects.create(
                usuario=request.user,
                servicio=servicio,
                fecha=fecha_turno,
                hora=hora_turno,
                estado=Turno.Estado.PENDIENTE,
                observaciones=observaciones,
            )
            messages.success(
                request,
                f"Tu turno de {servicio} quedó solicitado para el {fecha_turno.strftime('%d/%m/%Y')} a las {hora_turno.strftime('%H:%M')} (estado: Pendiente).",
            )
            return redirect("usuario_solicitar_turno")

    mis_turnos = Turno.objects.filter(usuario=request.user).order_by("-fecha", "-hora")[:10]

    return render(request, "Usuario/solicitar_turno.html", {
        "servicios": SERVICIOS_TURNO,
        "mis_turnos": mis_turnos,
        "fecha_minima": hoy.isoformat(),
    })


@login_required
@require_POST
def modificar_turno(request, turno_id):
    hoy = timezone.localdate()
    turno = get_object_or_404(Turno, id=turno_id, usuario=request.user)

    fecha_str = (request.POST.get("fecha") or "").strip()
    hora_str = (request.POST.get("hora") or "").strip()
    observaciones = (request.POST.get("observaciones") or "").strip()

    if not fecha_str or not hora_str:
        messages.error(request, "Completá la nueva fecha y el horario para modificar el turno.")
        return redirect("usuario_solicitar_turno")

    try:
        nueva_fecha = timezone.datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        messages.error(request, "La fecha ingresada no es válida.")
        return redirect("usuario_solicitar_turno")

    if nueva_fecha < hoy:
        messages.error(request, "No podés seleccionar una fecha anterior a hoy.")
        return redirect("usuario_solicitar_turno")

    try:
        nueva_hora = timezone.datetime.strptime(hora_str, "%H:%M").time()
    except ValueError:
        messages.error(request, "El horario ingresado no es válido.")
        return redirect("usuario_solicitar_turno")

    if nueva_hora > HORA_MAXIMA_TURNO:
        messages.error(request, "Los turnos presenciales son hasta las 18:00 hs. Para consultas virtuales (mensajería o email) tenés disponibilidad las 24 hs.")
        return redirect("usuario_solicitar_turno")

    turno.fecha = nueva_fecha
    turno.hora = nueva_hora
    if hasattr(turno, "observaciones"):
        turno.observaciones = observaciones
    turno.save()

    messages.success(
        request,
        f"El turno se modificó correctamente para el {nueva_fecha.strftime('%d/%m/%Y')} a las {nueva_hora.strftime('%H:%M')}."
    )
    return redirect("usuario_solicitar_turno")


@login_required
@require_POST
def eliminar_turno(request, turno_id):
    turno = get_object_or_404(Turno, id=turno_id, usuario=request.user)
    turno.delete()
    messages.success(
        request,
        "El turno fue eliminado (por no poder asistir o por resolución virtual)."
    )
    return redirect("usuario_solicitar_turno")


def audiolibros_usuario(request):
    return render(request, 'Usuario/audiolibros_usuario.html')


def braille_usuario(request):
    return render(request, "Usuario/braille_usuario.html")


def talleres_usuario(request):
    return render(request, "Usuario/talleres_usuario.html")


def informatica_usuario(request):
    return render(request, "Usuario/informatica_usuario.html")


@login_required
@require_POST
def eliminar_experiencia_usuario(request, exp_id):
    perfil = _obtener_perfil_lector(request.user)
    exp = get_object_or_404(ExperienciaComunidad, id=exp_id)
    if exp.autor_id != perfil.id:
        messages.error(request, 'No podés borrar publicaciones de otros usuarios.')
        return redirect('/usuario/comunidad/?tab=experiencias')

    if exp.audio:
        exp.audio.delete(save=False)
    exp.delete()
    messages.success(request, 'Tu experiencia fue eliminada.')
    return redirect('/usuario/comunidad/?tab=experiencias')


@login_required
@require_POST
def eliminar_valoracion_usuario(request, val_id):
    perfil = _obtener_perfil_lector(request.user)
    val = get_object_or_404(ValoracionComunidad, id=val_id)
    if val.autor_id != perfil.id:
        messages.error(request, 'No podés borrar valoraciones de otros usuarios.')
        return redirect('/usuario/comunidad/?tab=valoraciones')

    if val.audio:
        val.audio.delete(save=False)
    val.delete()
    messages.success(request, 'Tu valoración fue eliminada.')
    return redirect('/usuario/comunidad/?tab=valoraciones')


@login_required
@require_POST
def eliminar_sugerencia_usuario(request, sug_id):
    perfil = _obtener_perfil_lector(request.user)
    sug = get_object_or_404(SugerenciaComunidad, id=sug_id)
    if sug.autor_id != perfil.id:
        messages.error(request, 'No podés borrar sugerencias de otros usuarios.')
        return redirect('/usuario/comunidad/?tab=sugerencias')

    if sug.audio:
        sug.audio.delete(save=False)
    sug.delete()
    messages.success(request, 'Tu sugerencia fue eliminada.')
    return redirect('/usuario/comunidad/?tab=sugerencias')