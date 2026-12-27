# Cobranza de Cuotas

[![Pruebas](https://github.com/Jvm124/cobranza-cuotas/actions/workflows/pruebas.yml/badge.svg)](https://github.com/Jvm124/cobranza-cuotas/actions/workflows/pruebas.yml)

Aplicación web para el personal de un instituto pequeño que cobra sus cuotas por el banco.

Antes anotaban los pagos en Excel. Para saber quién debía, revisaban fila por fila, y algunos pagos se olvidaban o se anotaban dos veces. Con esta aplicación podrán registrar los pagos de cada estudiante y ver cuánto debe, cuánta mora tiene y si está en riesgo por sus atrasos. También podrán comparar los pagos con el archivo del banco.

Es un proyecto de práctica. El instituto y todos los datos son inventados.

## Qué funciona hoy

El proyecto avanza por etapas, y están terminadas 7 de 8:

- El personal inicia sesión para entrar. Tras 5 claves equivocadas seguidas, la cuenta se bloquea 15 minutos.
- Hay dos roles. El analista registra estudiantes, inscripciones y pagos, y los compara con el banco. Administración hace lo mismo, y además crea ciclos, cierra la matrícula, marca devoluciones y maneja las cuentas.
- Registra estudiantes con su DNI, que debe tener 8 dígitos y no repetirse.
- Ve la lista de estudiantes en una pantalla propia.
- Crea ciclos, como 2027-1, con su calendario de cuotas. No se guarda un calendario incompleto ni con vencimientos en desorden.
- Inscribe a un estudiante con su DNI, en cuotas o al contado, y sus cuotas se crean solas. Si la cuota 1 ya venció, solo inscribe administración, con un motivo. No se inscribe a quien debe algo de un ciclo anterior.
- Cancela una inscripción hecha por error, con un motivo. Queda quién la canceló y cuándo.
- Anota los pagos hechos en el banco, completos o en partes, y ve cuánto falta de cada cuota. Lo que sobra paga la mora, y el resto queda por devolver. No se acepta dos veces el mismo número de operación.
- Anula un pago mal anotado, con un motivo. Queda quién lo anuló y cuándo.
- Ve quién debe y cuánto: cuotas atrasadas, mora y total. Cada estudiante sale «Al día», «Con atraso» o «En riesgo». El reporte se descarga en Excel.
- Cierra la matrícula de un ciclo: muestra quién no completó la cuota 1 a tiempo y, al confirmar, cancela esas inscripciones. Lo que pagaron queda por devolver.
- Retira a un estudiante, con el día en que avisó. Sigue debiendo todas sus cuotas.
- Ve el dinero por devolver y lo marca como devuelto una sola vez.
- Compara los pagos con el archivo del banco, un CSV con fecha, operación y monto. Muestra qué coincide, qué falta en cada lado, qué tiene otro monto u otra fecha y qué está repetido. Si una fila del archivo está mal, lo rechaza completo y dice cuál es.

Las reglas del negocio y las etapas que siguen están en [docs/PLAN.md](docs/PLAN.md).

## Cómo se arranca

Necesitas Python 3.14 y PostgreSQL 18. La aplicación usa Django 5.2, que se instala en el punto 2.

**1. Crea la base de datos.** En pgAdmin, entra como `postgres` y ejecuta cada orden por separado, con tu propia clave:

```sql
CREATE USER cobranza_app WITH PASSWORD 'tu-clave' CREATEDB;
CREATE DATABASE cobranza OWNER cobranza_app;
```

**2. Instala las librerías.** En PowerShell, dentro de la carpeta del proyecto:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

**3. Configura las claves.** Crea tu archivo `.env`:

```powershell
Copy-Item .env.example .env
```

Ábrelo y llena las dos variables vacías:

- `COBRANZA_DB_PASSWORD`: la clave que pusiste en el punto 1.
- `COBRANZA_SECRET_KEY`: una clave nueva, que puedes crear con este comando:

```powershell
.\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(50))"
```

**4. Crea las tablas y tu cuenta:**

```powershell
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py createsuperuser
```

**5. Arranca:**

```powershell
.\.venv\Scripts\python manage.py runserver
```

Abre http://localhost:8000 y entra con la cuenta del punto 4. Es un superusuario: sirve para crear las demás cuentas en **Usuarios**, cada una con su rol.

Si una cuenta se bloquea y no puedes esperar los 15 minutos:

```powershell
.\.venv\Scripts\python manage.py axes_reset_username nombre-de-usuario
```

## Cómo se prueba

```powershell
.\.venv\Scripts\python manage.py test
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python manage.py makemigrations --check
```

Las pruebas usan una base aparte, `test_cobranza`, que Django crea y borra. GitHub corre estos
tres controles en cada pull request.
