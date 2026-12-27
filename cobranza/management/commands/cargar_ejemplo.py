"""Carga datos inventados, para ver la aplicación sin llenarla a mano."""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from cobranza import servicios
from cobranza.models import Ciclo, Estudiante, Modalidad

# Los días se cuentan desde hoy: -10 es hace diez días. Así, el ejemplo sirve en cualquier fecha.
CALENDARIO = [
    (Modalidad.CUOTAS, 1, -100, 700),
    (Modalidad.CUOTAS, 2, -70, 500),
    (Modalidad.CUOTAS, 3, -40, 500),
    (Modalidad.CUOTAS, 4, -10, 500),
    (Modalidad.CUOTAS, 5, 20, 500),
    (Modalidad.CONTADO, 1, -100, 2700),
]

# Cada estudiante, y el día en que pagó completa cada una de sus cuotas.
ESTUDIANTES = [
    ('Ana', 'Quispe', Modalidad.CUOTAS, [-102, -71, -41, -12]),
    ('Bruno', 'Salas', Modalidad.CONTADO, [-105]),
    ('Carla', 'Rojas', Modalidad.CUOTAS, [-101, -72, -43]),
    ('Diego', 'Flores', Modalidad.CUOTAS, [-100, -70]),
    ('Elena', 'Torres', Modalidad.CUOTAS, []),
    ('Fabio', 'Medina', Modalidad.CUOTAS, [-104, -73, -20]),
    ('Gina', 'Paredes', Modalidad.CUOTAS, [-103, -74, -15]),
]

# El archivo del banco: operación, día y monto. No trae el pago 00060003, de hace 20 días.
BANCO = [
    ('00030003', -43, 500),
    ('00010003', -41, 500),
    ('00070003', -15, 500),  # sale dos veces
    ('00070003', -15, 500),
    ('00060004', -13, 550),  # se anotó con otra fecha
    ('00010004', -12, 500),
    ('00030004', -10, 350),  # se anotó con otro monto
    ('00010005', -3, 500),  # se anuló, y nadie lo anotó otra vez
]
PRIMER_DIA_DEL_BANCO = -45


class Command(BaseCommand):
    help = 'Carga un ciclo con estudiantes y pagos inventados, y crea un archivo del banco'

    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError('El ejemplo solo se carga con COBRANZA_DEBUG=True')
        self.usuario = get_user_model().objects.filter(is_superuser=True, is_active=True).first()
        if not self.usuario:
            raise CommandError('Primero crea tu cuenta con manage.py createsuperuser')
        self.hoy = timezone.localdate()
        nombre = f'{self.hoy.year}-{1 if self.hoy.month <= 6 else 2}'
        if Estudiante.objects.filter(documento='00000001').exists():
            raise CommandError('El ejemplo ya está cargado')
        if Ciclo.objects.filter(nombre=nombre).exists():
            raise CommandError(f'El ejemplo crea el ciclo {nombre}, pero ese ciclo ya existe')

        with transaction.atomic():
            self.cargar(self.crear_ciclo(nombre))
            archivo = self.crear_archivo_del_banco()
        self.stdout.write(f'Se creó el ciclo {nombre}, con {len(ESTUDIANTES)} estudiantes')
        self.stdout.write(
            f'Para conciliar, sube {archivo.name} con las fechas '
            f'del {self.dia(PRIMER_DIA_DEL_BANCO):%d/%m/%Y} al {self.hoy:%d/%m/%Y}'
        )

    def dia(self, dias):
        return self.hoy + timedelta(days=dias)

    def crear_ciclo(self, nombre):
        ciclo = Ciclo.objects.create(nombre=nombre)
        for modalidad, numero, dias, monto in CALENDARIO:
            ciclo.calendario.create(
                modalidad=modalidad, numero=numero, vencimiento=self.dia(dias), monto=monto
            )
        return ciclo

    def cargar(self, ciclo):
        """Usa las mismas acciones que las pantallas, y por eso cumple las mismas reglas."""
        matriculas = {}
        for numero, (nombres, apellidos, modalidad, dias_de_pago) in enumerate(ESTUDIANTES, 1):
            estudiante = Estudiante.objects.create(
                documento=f'{numero:08}', nombres=nombres, apellidos=apellidos
            )
            matricula = servicios.inscribir(
                estudiante, ciclo, modalidad, self.usuario, motivo='Datos de ejemplo'
            )
            for cuota, dias in zip(matricula.cuotas.order_by('numero'), dias_de_pago, strict=False):
                self.pagar(cuota, dias, cuota.monto)
            matriculas[nombres] = matricula

        self.pagar(self.cuota(matriculas['Carla'], 4), -10, 300)  # le faltan S/ 200
        self.pagar(self.cuota(matriculas['Elena'], 1), -103, 300)  # no completó la cuota 1
        # De S/ 550, 500 son de la cuota, 1 es de mora y 49 quedan por devolver.
        self.pagar(self.cuota(matriculas['Fabio'], 4), -11, 550, sobra=49)
        equivocado = self.pagar(self.cuota(matriculas['Ana'], 5), -3, 500)
        servicios.anular_pago(equivocado, 'Era de otro estudiante', self.usuario)
        servicios.retirar(matriculas['Gina'], self.hoy, self.usuario)

    def cuota(self, matricula, numero):
        return matricula.cuotas.get(numero=numero)

    def pagar(self, cuota, dias, monto, sobra=None):
        """La operación junta el DNI y la cuota: 00060004 es la cuota 4 de 00000006."""
        return servicios.registrar_pago(
            cuota=cuota,
            operacion=f'{cuota.matricula.estudiante.documento[-4:]}{cuota.numero:04}',
            fecha=self.dia(dias),
            monto=Decimal(monto),
            usuario=self.usuario,
            confirmado=sobra,
        )

    def crear_archivo_del_banco(self):
        archivo = settings.BASE_DIR / 'ejemplo_banco.csv'
        filas = [f'{self.dia(dias):%d/%m/%Y},{op},{monto}.00' for op, dias, monto in BANCO]
        archivo.write_text('\n'.join(['fecha,operacion,monto', *filas, '']), encoding='utf-8')
        return archivo
