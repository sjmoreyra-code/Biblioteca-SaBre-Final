
from django import forms
from django.contrib.auth.models import User
from .models import PerfilUsuario


class RegistroUsuarioForm(forms.ModelForm):
    """Formulario para crear un usuario de autenticación en Django."""
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Ingrese contraseña'}),
        label='Contraseña'
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Repita la contraseña'}),
        label='Confirmar Contraseña'
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name']
        labels = {
            'username': 'Nombre de Usuario',
            'email': 'Correo Electrónico',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
        }
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. sabrina_m'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'ejemplo@correo.com'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Apellido'}),
        }


class EditarPerfilForm(forms.ModelForm):
    """Formulario para actualizar la información del perfil del cliente."""
    class Meta:
        model = PerfilUsuario
        fields = ['alias', 'email', 'telefono', 'direccion', 'avatar', 'avatar_imagen']
        labels = {
            'alias': 'Alias público en Comunidad (sin @)',
            'email': 'Correo Electrónico de Contacto',
            'telefono': 'Teléfono de Contacto (WhatsApp)',
            'direccion': 'Dirección de Domicilio',
            'avatar': 'URL de Imagen o Avatar (opcional)',
            'avatar_imagen': 'Subir imagen desde tu dispositivo (opcional)',
        }
        widgets = {
            'alias': forms.TextInput(attrs={'placeholder': 'Ej. LectorLibre'}),
            'email': forms.EmailInput(attrs={'placeholder': 'ejemplo@correo.com'}),
            'telefono': forms.TextInput(attrs={'placeholder': 'Ej. 11 1234-5678'}),
            'direccion': forms.TextInput(attrs={'placeholder': 'Calle y número, localidad'}),
            'avatar': forms.TextInput(attrs={'placeholder': 'https://... (opcional)'}),
            'avatar_imagen': forms.FileInput(attrs={'accept': 'image/*'}),
        }

    def clean_alias(self):
        alias = (self.cleaned_data.get('alias') or '').strip().lstrip('@')
        if not alias:
            raise forms.ValidationError('El alias público no puede estar vacío.')
        existe = PerfilUsuario.objects.filter(alias__iexact=alias).exclude(pk=self.instance.pk).exists()
        if existe:
            raise forms.ValidationError('Ese alias ya está en uso por otro lector. Elegí otro.')
        return alias

    def clean_avatar(self):
        avatar = (self.cleaned_data.get('avatar') or '').strip()

        if not avatar:
            return ''

        from django.core.validators import URLValidator
        from django.core.exceptions import ValidationError
        from urllib.parse import urlsplit

        dominios_autorizados = {
            'res.cloudinary.com',
            'i.ibb.co',
            'i.postimg.cc',
            'hashavatar.app',
        }

        try:
            partes = urlsplit(avatar)
            dominio = (partes.hostname or '').lower()

            if partes.scheme.lower() != 'https':
                raise ValidationError(
                    'La dirección debe utilizar HTTPS.'
                )

            if dominio not in dominios_autorizados:
                raise ValidationError(
                    'El servicio de alojamiento no está autorizado.'
                )

            if partes.username or partes.password:
                raise ValidationError(
                    'La dirección contiene datos no permitidos.'
                )

            if partes.port not in (None, 443):
                raise ValidationError(
                    'El puerto de la dirección no está permitido.'
                )

            URLValidator(schemes=['https'])(avatar)

        except (ValidationError, ValueError):
            raise forms.ValidationError(
                'No podemos aceptar este enlace por seguridad. '
                'Buscá un avatar en Cloudinary, ImgBB o Postimages '
                'y copiá su enlace directo HTTPS.'
            )

        return avatar
