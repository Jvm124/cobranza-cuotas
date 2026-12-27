# Cobranza de Cuotas

[![Pruebas](https://github.com/Jvm124/cobranza-cuotas/actions/workflows/pruebas.yml/badge.svg)](https://github.com/Jvm124/cobranza-cuotas/actions/workflows/pruebas.yml)

Aplicación web para el personal de un instituto pequeño que cobra sus cuotas por el banco.

Antes anotaban los pagos en Excel. Para saber quién debía, revisaban fila por fila, y algunos pagos se olvidaban o se anotaban dos veces. Con esta aplicación registran los pagos de cada estudiante, ven quién debe y cuánto, y comparan lo anotado con el archivo del banco.

Es un proyecto de práctica. El instituto y todos los datos son inventados.

![Lista de deudas: cada estudiante con sus cuotas atrasadas, su mora, el total y su estado](docs/capturas/deudas.png)

## Qué hace

- **Inscripciones.** Cada ciclo tiene su calendario de cuotas. Al inscribir a un estudiante, en cuotas o al contado, sus cuotas se crean solas. No se inscribe a quien debe algo de un ciclo anterior.
- **Pagos.** Se anotan completos o en partes. Lo que sobra paga la mora, y el resto queda por devolver. No se acepta dos veces el mismo número de operación. Un pago no se edita: se anula, con un motivo.
- **Deudas.** Muestra las cuotas atrasadas, la mora y el total de cada estudiante, que sale «Al día», «Con atraso» o «En riesgo». Se descarga en Excel.
- **Cierre de matrícula.** Muestra quién no completó la cuota 1 a tiempo y, al confirmar, cancela esas inscripciones.
- **Retiros y devoluciones.** Quien se retira sigue debiendo sus cuotas. El dinero por devolver se marca como devuelto una sola vez.
- **Conciliación.** Compara los pagos con el archivo del banco. Muestra qué coincide, qué falta en cada lado, qué tiene otro monto u otra fecha y qué está repetido.
- **Roles y cuentas.** El analista registra estudiantes, inscripciones y pagos. Administración hace lo mismo, y además crea ciclos, cierra la matrícula, marca devoluciones y maneja las cuentas. Tras 5 claves equivocadas seguidas, la cuenta se bloquea 15 minutos.

La conciliación con el banco:

![Resultado de la conciliación: cuántos depósitos coinciden y una tabla con cada diferencia](docs/capturas/conciliacion.png)

Las cuotas y los pagos de un estudiante. De los S/ 550 del último pago, 500 son de la cuota, 1 es de mora y 49 quedan por devolver:

![Cuotas de un estudiante con lo pagado y el saldo, y sus pagos con la parte de mora y la que queda por devolver](docs/capturas/matricula.png)

## Con qué está hecho

- Python 3.14 y Django 5.2. Las pantallas usan el panel de Django.
- PostgreSQL 18. Las deudas y la conciliación se calculan con SQL escrito a mano: [cobranza/consultas.py](cobranza/consultas.py) y [conciliacion/consultas.py](conciliacion/consultas.py).
- Cada regla tiene su prueba, y GitHub corre todas en cada pull request.

Las reglas del negocio, la arquitectura y el porqué de cada decisión están en [docs/PLAN.md](docs/PLAN.md).

## Cómo se arranca

Necesitas Git, Python 3.14 y PostgreSQL 18. Los comandos son para PowerShell. En Linux o Mac cambian un poco: por ejemplo, `.venv/bin/python` en lugar de `.\.venv\Scripts\python`.

**1. Descarga el proyecto:**

```powershell
git clone https://github.com/Jvm124/cobranza-cuotas.git
cd cobranza-cuotas
```

**2. Crea la base de datos.** En pgAdmin, entra como `postgres` y ejecuta cada orden por separado, con tu propia clave:

```sql
CREATE USER cobranza_app WITH PASSWORD 'tu-clave' CREATEDB;
CREATE DATABASE cobranza OWNER cobranza_app;
```

**3. Instala las librerías:**

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

**4. Configura las claves.** Crea tu archivo `.env`:

```powershell
Copy-Item .env.example .env
```

Ábrelo y llena las dos variables vacías:

- `COBRANZA_DB_PASSWORD`: la clave que pusiste en el paso 2.
- `COBRANZA_SECRET_KEY`: una clave nueva, que puedes crear con este comando:

```powershell
.\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(50))"
```

**5. Crea las tablas y tu cuenta:**

```powershell
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py createsuperuser
```

**6. Carga los datos de ejemplo.** Este paso es opcional:

```powershell
.\.venv\Scripts\python manage.py cargar_ejemplo
```

Crea un ciclo con 7 estudiantes inventados: al día, con atraso y en riesgo. También deja en esta carpeta el archivo `ejemplo_banco.csv`, para probar la conciliación con las fechas que muestra el comando.

**7. Arranca:**

```powershell
.\.venv\Scripts\python manage.py runserver
```

Abre http://localhost:8000 y entra con la cuenta del paso 5. Es un superusuario: sirve para crear las demás cuentas en **Usuarios**, cada una con su rol.

### Otros comandos

Si una cuenta se bloquea y no puedes esperar los 15 minutos:

```powershell
.\.venv\Scripts\python manage.py axes_reset_username nombre-de-usuario
```

Para empezar de cero. Borra todos los datos, también las cuentas, y después hay que repetir el `createsuperuser` del paso 5:

```powershell
.\.venv\Scripts\python manage.py flush
```

## Variables

Van en `.env`, que no se sube a Git.

| Variable | Para qué | Ejemplo |
| --- | --- | --- |
| `COBRANZA_SECRET_KEY` | Firma las sesiones. Cada instalación tiene la suya | Una clave larga, al azar |
| `COBRANZA_DEBUG` | Con `True` muestra el detalle de los errores. En un servidor va `False` | `True` |
| `COBRANZA_ALLOWED_HOSTS` | Los nombres con los que se entra a la aplicación, separados por comas | `localhost,127.0.0.1` |
| `COBRANZA_DB_NAME` | La base de datos | `cobranza` |
| `COBRANZA_DB_USER` | El usuario de la aplicación en PostgreSQL, que no es `postgres` | `cobranza_app` |
| `COBRANZA_DB_PASSWORD` | La clave de ese usuario | La del paso 2 |
| `COBRANZA_DB_HOST` y `COBRANZA_DB_PORT` | Dónde está PostgreSQL. Son opcionales | `127.0.0.1` y `5432` |

## Cómo se prueba

```powershell
.\.venv\Scripts\python manage.py test
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python manage.py makemigrations --check
```

Las pruebas usan una base aparte, `test_cobranza`, que Django crea y borra. GitHub corre estos tres controles en cada pull request.

## Qué le falta

- **Publicarla en un servidor.** Con `COBRANZA_DEBUG=False` ya funciona en una computadora, pero falta el HTTPS y un programa como gunicorn, porque `runserver` es solo para desarrollar.
- **Docker Compose**, para arrancar todo con un solo comando.
- **Páginas en las listas propias**, como la de deudas. Con muchos estudiantes serían muy largas.
- **Recuperar la clave por correo.** Hoy la cambia administración.
