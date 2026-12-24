from django.core.validators import RegexValidator
from django.db import models


class Estudiante(models.Model):
    documento = models.CharField(
        max_length=8,
        unique=True,
        validators=[RegexValidator(r'^[0-9]{8}$', 'El DNI debe tener 8 dígitos')],
    )
    nombres = models.CharField(max_length=50)
    apellidos = models.CharField(max_length=50)

    def __str__(self):
        return f'{self.apellidos}, {self.nombres}'