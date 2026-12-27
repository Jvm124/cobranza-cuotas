"""Archivos del banco inventados. Todas las pruebas comparan los pagos de abril de 2027."""

from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile

from conciliacion import servicios

DESDE = date(2027, 4, 1)
HASTA = date(2027, 4, 30)


def crear_archivo(*filas, titulos='fecha,operacion,monto', nombre='abril.csv'):
    return SimpleUploadedFile(nombre, '\n'.join([titulos, *filas]).encode())


def conciliar(usuario, *filas, desde=DESDE, hasta=HASTA):
    return servicios.conciliar(crear_archivo(*filas), desde, hasta, usuario)
