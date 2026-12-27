"""Lee el archivo del banco: un CSV con las columnas fecha, operacion y monto."""

import csv
from io import StringIO
from itertools import chain

from django.core.exceptions import ValidationError

from .forms import LineaForm
from .models import LineaBanco

COLUMNAS = {'fecha', 'operacion', 'monto'}
ERRORES_VISIBLES = 5


def leer(archivo, conciliacion):
    """Devuelve los depósitos del archivo. Si una fila está mal, lo rechaza completo."""
    lineas, errores = [], []
    for numero, fila in leer_filas(archivo):
        formulario = LineaForm(fila, instance=LineaBanco(conciliacion=conciliacion, fila=numero))
        if formulario.is_valid():
            lineas.append(formulario.save(commit=False))
        else:
            mensajes = '. '.join(chain.from_iterable(formulario.errors.values()))
            errores.append(f'Fila {numero}: {mensajes}')
    if len(errores) > ERRORES_VISIBLES:
        errores[ERRORES_VISIBLES:] = [f'Otras filas con errores: {len(errores) - ERRORES_VISIBLES}']
    if errores:
        raise ValidationError({'archivo': errores})
    return lineas


def leer_filas(archivo):
    """Devuelve cada fila con su número, el mismo que se ve al abrir el archivo."""
    # utf-8-sig quita la marca que Excel pone al inicio. Si otra columna trae una tilde que no se
    # puede leer, se reemplaza: las tres que se usan no llevan tildes.
    texto = archivo.read().decode('utf-8-sig', errors='replace')
    separador = ';' if ';' in texto.partition('\n')[0] else ','
    tabla = csv.DictReader(StringIO(texto), delimiter=separador, strict=True)
    try:
        tabla.fieldnames = [titulo.strip().lower() for titulo in tabla.fieldnames or []]
        filas = [(tabla.line_num, fila) for fila in tabla if any(fila.values())]
    except csv.Error as error:
        mensaje = 'No se pudo leer el archivo: súbelo como lo entrega el banco'
        raise ValidationError({'archivo': mensaje}) from error
    if not COLUMNAS <= set(tabla.fieldnames):
        mensaje = 'El archivo debe tener las columnas fecha, operacion y monto'
        raise ValidationError({'archivo': mensaje})
    return filas
