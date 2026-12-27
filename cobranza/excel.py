"""El archivo de Excel con las deudas."""

from openpyxl import Workbook
from openpyxl.styles import Font

# El título de cada columna y su ancho.
COLUMNAS = {
    'DNI': 11,
    'Apellidos': 25,
    'Nombres': 25,
    'Cuotas atrasadas': 17,
    'Atrasado': 12,
    'Mora': 10,
    'Total': 12,
    'Estado': 12,
}


def libro_de_deudas(filas):
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Deudas'
    hoja.append(list(COLUMNAS))
    for fila in filas:
        hoja.append(fila)

    for celda, ancho in zip(hoja[1], COLUMNAS.values(), strict=True):
        celda.font = Font(bold=True)
        hoja.column_dimensions[celda.column_letter].width = ancho
    for fila in hoja.iter_rows(min_row=2):
        for celda in fila[:3]:
            celda.data_type = 's'  # un nombre que empieza con «=» sería una fórmula
        for celda in fila[4:7]:
            celda.number_format = '#,##0.00'
    hoja.freeze_panes = 'A2'
    hoja.auto_filter.ref = hoja.dimensions
    return libro
