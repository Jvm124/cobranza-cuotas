"""El SQL que compara los pagos anotados con el archivo del banco."""

from cobranza.consultas import consultar


def comparar(conciliacion):
    """RN-08: una fila por cada depósito del archivo y por cada pago que no está en él."""
    sql = """
    WITH banco AS (
        -- Los depósitos de este archivo, y cuántas veces sale cada operación en él.
        SELECT fila, operacion, fecha, monto,
               COUNT(*) OVER (PARTITION BY operacion) AS veces
          FROM conciliacion_lineabanco
         WHERE conciliacion_id = %(conciliacion)s
    ),
    pagos AS (
        -- Los pagos anotados. Los anulados no se comparan.
        SELECT id, operacion, fecha, monto
          FROM cobranza_pago
         WHERE estado = 'vigente'
    )
    -- Si un lado no existe, sus columnas llegan en NULL. Vale el primer WHEN que se cumple.
    SELECT CASE
               WHEN b.veces > 1 THEN 'Repetido'
               WHEN p.id IS NULL THEN 'Falta en el sistema'
               WHEN b.fila IS NULL THEN 'Falta en el banco'
               WHEN b.monto <> p.monto THEN 'Monto distinto'
               WHEN b.fecha <> p.fecha THEN 'Fecha distinta'
               ELSE 'Coincide'
           END AS resultado,
           COALESCE(b.operacion, p.operacion) AS operacion,
           b.fila,
           b.fecha AS fecha_banco,
           b.monto AS monto_banco,
           p.id AS pago,
           p.fecha AS fecha_anotada,
           p.monto AS monto_anotado
      FROM banco b
      FULL JOIN pagos p ON b.operacion = p.operacion
     -- El archivo sale completo. De los pagos que no están en él, solo los de esas fechas.
     WHERE b.fila IS NOT NULL OR p.fecha BETWEEN %(desde)s AND %(hasta)s
     ORDER BY COALESCE(b.fecha, p.fecha), operacion, b.fila
    """
    return consultar(
        sql,
        conciliacion=conciliacion.pk,
        desde=conciliacion.desde,
        hasta=conciliacion.hasta,
    )
