"""El SQL propio. El atraso y la mora se calculan solo aquí, siempre hasta una fecha."""

from collections import namedtuple
from decimal import Decimal

from django.db import connection

# Lo que debe cada matrícula. Las tres consultas de abajo empiezan con esta.
DEUDAS = """
WITH pagos AS (
    -- Cuánto entró a cada cuota. Un pago se reparte en tres: la cuota, la mora y por devolver.
    -- Los anulados no cuentan (RN-05).
    SELECT cuota_id,
           SUM(monto - a_mora - por_devolver) AS pagado,
           SUM(a_mora) AS mora_pagada,
           MAX(fecha) FILTER (WHERE monto > a_mora + por_devolver) AS ultima_fecha
      FROM cobranza_pago
     WHERE estado = 'vigente'
     GROUP BY cuota_id
),
cuotas AS (
    -- El saldo de cada cuota y el día en que se completó. Las que no tienen pagos también salen.
    SELECT c.matricula_id,
           c.numero,
           c.vencimiento,
           c.monto - COALESCE(p.pagado, 0) AS saldo,
           COALESCE(p.mora_pagada, 0) AS mora_pagada,
           CASE WHEN p.pagado = c.monto THEN p.ultima_fecha END AS completa_el
      FROM cobranza_cuota c
      LEFT JOIN pagos p ON p.cuota_id = c.id
),
deudas AS (
    -- Una fila por matrícula. Solo cuenta si completó la cuota 1 (RN-02).
    SELECT m.id AS matricula_id,
           m.estudiante_id,
           ci.nombre AS ciclo,
           COUNT(*) FILTER (WHERE c.saldo > 0 AND c.vencimiento < %(hasta)s) AS cuotas_atrasadas,
           COALESCE(SUM(c.saldo) FILTER (WHERE c.vencimiento < %(hasta)s), 0) AS atrasado,
           SUM(c.saldo) AS falta,
           -- RN-10: los días corren hasta que la cuota se completa. Si no, hasta la fecha pedida.
           -- La cuota 1 nunca suma días, porque solo se completa a tiempo (RN-09).
           GREATEST(
               SUM(GREATEST(COALESCE(c.completa_el, %(hasta)s) - c.vencimiento, 0)) * ci.mora_por_dia
               - SUM(c.mora_pagada),
               0
           ) AS mora
      FROM cobranza_matricula m
      JOIN cobranza_ciclo ci ON ci.id = m.ciclo_id
      JOIN cuotas c ON c.matricula_id = m.id
     WHERE m.estado <> 'cancelada'
     GROUP BY m.id, ci.id, ci.mora_por_dia
    HAVING COALESCE(SUM(c.saldo) FILTER (WHERE c.numero = 1), 0) = 0
)
"""


def consultar(sql, **datos):
    """Corre el SQL y devuelve cada fila con el nombre de sus columnas."""
    with connection.cursor() as cursor:
        cursor.execute(sql, datos)
        Fila = namedtuple('Fila', [columna.name for columna in cursor.description])
        return [Fila(*fila) for fila in cursor.fetchall()]


def deudas(hasta, todos=False):
    """RN-06: una fila por estudiante, con su estado. Sin `todos`, solo quienes deben."""
    sql = """
    SELECT e.documento,
           e.apellidos,
           e.nombres,
           SUM(d.cuotas_atrasadas) AS cuotas_atrasadas,
           SUM(d.atrasado) AS atrasado,
           SUM(d.mora) AS mora,
           SUM(d.atrasado + d.mora) AS total,
           CASE SUM(d.cuotas_atrasadas)
               WHEN 0 THEN 'Al día'
               WHEN 1 THEN 'Con atraso'
               ELSE 'En riesgo'
           END AS estado
      FROM deudas d
      JOIN cobranza_estudiante e ON e.id = d.estudiante_id
     GROUP BY e.id
    HAVING %(todos)s OR SUM(d.atrasado + d.mora) > 0
     ORDER BY SUM(d.cuotas_atrasadas) DESC, total DESC, e.apellidos, e.nombres
    """
    return consultar(DEUDAS + sql, hasta=hasta, todos=todos)


def deuda_anterior(estudiante, ciclo, hasta):
    """RN-11: lo que falta de un ciclo anterior, aunque no haya vencido. None si no debe."""
    sql = """
    SELECT ciclo, falta + mora AS total
      FROM deudas
     WHERE estudiante_id = %(estudiante)s AND ciclo < %(ciclo)s AND falta + mora > 0
     ORDER BY ciclo
     LIMIT 1
    """
    filas = consultar(DEUDAS + sql, hasta=hasta, estudiante=estudiante.pk, ciclo=ciclo.nombre)
    return filas[0] if filas else None


def mora_pendiente(matricula, hasta):
    """RN-10: la mora de una matrícula que falta pagar."""
    sql = 'SELECT mora FROM deudas WHERE matricula_id = %(matricula)s'
    filas = consultar(DEUDAS + sql, hasta=hasta, matricula=matricula.pk)
    return filas[0].mora if filas else Decimal(0)
