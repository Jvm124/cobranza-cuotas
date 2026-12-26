from django import forms
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group

from .models import Usuario


def campo_rol():
    return forms.ModelChoiceField(
        Group.objects.order_by('name'), label='Rol', empty_label='Elige un rol'
    )


class CuentaNuevaForm(UserCreationForm):
    rol = campo_rol()

    class Meta(UserCreationForm.Meta):
        model = Usuario


class CuentaForm(UserChangeForm):
    rol = campo_rol()

    class Meta(UserChangeForm.Meta):
        model = Usuario

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'rol' in self.fields:
            self.fields['rol'].initial = self.instance.groups.first()
