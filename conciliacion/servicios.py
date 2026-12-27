from django.db import transaction

from .archivo import leer
from .models import Conciliacion, LineaBanco


@transaction.atomic
def conciliar(archivo, desde, hasta, usuario):
    """RN-08: guarda los depósitos del archivo, todos o ninguno. No cambia ningún pago."""
    conciliacion = Conciliacion(archivo=archivo.name, desde=desde, hasta=hasta, hecha_por=usuario)
    conciliacion.full_clean()
    lineas = leer(archivo, conciliacion)
    conciliacion.save()
    LineaBanco.objects.bulk_create(lineas)
    return conciliacion
