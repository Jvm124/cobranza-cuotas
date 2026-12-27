# Plan: Cobranza de Cuotas

Plan aprobado el 23/12/2026. Las 8 etapas están terminadas.

## 1. Qué es

Aplicación web para el personal de un instituto pequeño. Registra estudiantes,
inscripciones, cuotas y pagos ya hechos en el banco. Muestra quién debe y cuánto, compara
los pagos con el archivo del banco y saca un reporte para Excel.

**Qué resuelve:** hoy todo se anota a mano en Excel. Hay que revisar fila por fila para
saber quién debe, algunos pagos se olvidan, otros se anotan dos veces y comparar con el
banco demora.

**Qué no incluye:**

- Pagar dentro de la aplicación: solo se anotan pagos hechos en el banco.
- Acceso para estudiantes, correos, recibos o aplicación para el celular.
- Notas, cursos, horarios, becas o descuentos por estudiante.
- Estudiantes sin DNI.

Todos los datos son inventados.

**Palabras del proyecto:**

- **Inscribir:** registrar a un estudiante en un ciclo. En ese momento se crean sus cuotas.
- **Matriculado:** estudiante inscrito que completó la cuota 1 a tiempo.
- **Por devolver:** dinero que llegó al banco y no se pudo usar en una cuota ni en la mora.

## 2. Herramientas

| Herramienta              | Para qué                                            | Por qué                                                                         |
| ------------------------ | --------------------------------------------------- | ------------------------------------------------------------------------------- |
| Python 3.14 y Django 5.2 | Toda la aplicación                                  | Django trae login, permisos y panel. La 5.2 recibe arreglos hasta abril de 2028 |
| PostgreSQL 18            | Guardar los datos                                   | Tiene claves únicas con condición, que usan la RN-01 y la RN-04                 |
| psycopg 3                | Conectar Python con PostgreSQL                      | Es el driver, como el de JDBC                                                   |
| python-dotenv 1          | Leer el archivo `.env`                              | Las claves quedan fuera del código                                              |
| django-axes 9            | Limitar los intentos de login                       | Django no lo trae                                                               |
| openpyxl 3.1             | Crear el archivo de Excel con las deudas            | Al abrir un CSV, Excel borra los ceros de adelante del DNI                      |
| WhiteNoise 6             | Entregar los estilos con `COBRANZA_DEBUG=False`     | Django solo los entrega al desarrollar                                          |
| Pruebas de Django        | Probar cada regla                                   | Vienen incluidas y usan PostgreSQL de verdad                                    |
| Ruff 0.17                | Revisar el código                                   | Casi no pide configuración                                                      |
| GitHub Actions           | Correr las pruebas en cada cambio, desde la etapa 2 | Se ve en el repositorio que pasan                                               |

El reporte de deudas y la conciliación usan SQL escrito a mano, para practicarlo.

## 3. Reglas de negocio

### RN-01. Inscripción y cuotas

Al inscribir se elige la modalidad: en cuotas o al contado. Se copian las cuotas del
calendario del ciclo, con su vencimiento y su monto: 5 en cuotas o 1 al contado. Un
estudiante no se inscribe dos veces en el mismo ciclo, salvo que la inscripción anterior
esté cancelada.

Se inscribe hasta el día en que vence la cuota 1, incluido. Después solo puede hacerlo
administración, con un motivo: por ejemplo, si un error se descubrió tarde. Los vencimientos
no cambian, así que la cuota 1 solo se completa con depósitos hechos a tiempo (RN-09).

- Mensajes: «Este estudiante ya está inscrito en este ciclo». «La cuota 1 venció el
  26/02/2027. Ya no se puede inscribir en este ciclo». «La cuota 1 venció el 26/02/2027.
  Para inscribir fuera de fecha, escribe el motivo».

### RN-02. Atraso

Una cuota con saldo está atrasada desde el día siguiente a su vencimiento. Solo cuenta si
el estudiante completó la cuota 1. Se calcula al consultar y no se guarda.

### RN-03. Reparto de un pago

Se acepta un pago incompleto. Se anota el mismo monto que recibió el banco y se reparte en
este orden: la cuota, la mora pendiente de esa matrícula y, si sobra, por devolver. Si algo
va a quedar por devolver, la pantalla avisa cuánto y pide confirmar ese monto antes de
guardar. Si el monto cambia, pregunta otra vez.

Las cuotas se pagan en orden: no se anota un pago de la 3 si la 2 todavía tiene saldo. La
fecha del pago es de hoy o antes, y de hace menos de un año. Si la inscripción está
cancelada, todo el pago queda por devolver.

- Ejemplo: Luis debe S/ 500 de la cuota 3 y S/ 0.50 de mora. Deposita S/ 600: S/ 500 van a
  la cuota, S/ 0.50 a la mora y S/ 99.50 quedan por devolver.
- Mensajes: «El monto debe ser mayor que cero». «Sobran S/ 99.50: quedarán por devolver». «La
  cuota 2 todavía tiene saldo: anota primero ese pago». «La fecha del pago no puede ser
  futura». «Ese pago es de hace un año o más: revisa el año». «Esta inscripción está
  cancelada: este pago quedará por devolver».

### RN-04. Número de operación

Cada pago es de una sola cuota y lleva el número de operación del banco. Ese número no se
repite, salvo que el pago anterior esté anulado. Solo lleva números y se guarda como texto,
para no perder los ceros de adelante.

- Mensajes: «Ese número de operación ya está registrado». «El número de operación solo lleva
  números».

### RN-05. Anulación

Un pago no se edita ni se borra. Se anula con un motivo y se anota el correcto. Queda quién
lo anuló y cuándo, y no se deshace. Al anularlo vuelve el saldo de su cuota, y los demás
pagos no cambian. Un pago que ya tuvo una devolución no se anula.

- Mensajes: «Escribe el motivo de la anulación». «Este pago ya está anulado». «El dinero de
  este pago ya se devolvió: no se puede anular».

### RN-06. Estado del estudiante

Se cuentan sus cuotas atrasadas en todos los ciclos. Con 0 está «Al día», con 1 «Con
atraso» y con 2 o más «En riesgo». La mora pendiente no cuenta como cuota atrasada.

### RN-07. Retiro

Solo se retira quien está matriculado. Sigue debiendo todas sus cuotas: el retiro solo
marca la matrícula como «Retirada».

La fecha de retiro es el día en que avisó: hoy o antes, y no antes de su inscripción. También
queda quién lo anotó y cuándo.

- Ejemplo: Luis avisa el 14/05 y el personal lo anota el 17/05. La fecha de retiro es el 14/05.
- Mensajes: «Solo se puede retirar a un estudiante matriculado». «Esta matrícula ya está
  retirada». «La fecha del retiro no puede ser futura». «El retiro no puede ser anterior a la
  inscripción, del 01/02/2027».

### RN-08. Conciliación

Se comparan los pagos no anulados con el archivo del banco, dentro de un rango de fechas.
Dos pagos son el mismo si tienen el mismo número de operación. El archivo es un CSV con
fecha, número de operación y monto. Comparar no cambia ningún pago.

| Caso                                         | Resultado           |
| -------------------------------------------- | ------------------- |
| Dos o más veces en el archivo                | Repetido            |
| Solo en el archivo                           | Falta en el sistema |
| Solo en la aplicación                        | Falta en el banco   |
| En los dos lados, con otro monto             | Monto distinto      |
| En los dos lados, con otra fecha             | Fecha distinta      |
| En los dos lados, con el mismo monto y fecha | Coincide            |

Si se cumplen varios casos, vale el primero de la tabla. Un pago del archivo se busca en todas
las fechas, y no solo en el rango: así se reconoce aunque se haya anotado con otra fecha.

Si una fila está mal o es de otras fechas, se rechaza el archivo completo. El mensaje dice qué
fila es.

- Ejemplo: Luis depositó el 30/04 y su pago se anotó con fecha del 01/05. Al comparar abril sale
  «Fecha distinta».
- Mensajes: «El archivo debe tener las columnas fecha, operacion y monto». «No se pudo leer el
  archivo: súbelo como lo entrega el banco». «Fila 5: El 02/05/2027 está fuera de las fechas
  elegidas». «Fila 7: El monto debe ser mayor que cero». «Las fechas están al revés: revisa
  desde y hasta».

### RN-09. Cuota 1 y cierre de matrícula

La cuota 1 se completa hasta su vencimiento, en uno o más depósitos. Un pago de la cuota 1
con fecha posterior queda completo por devolver.

Después de conciliar, administración cierra la matrícula. Las inscripciones con la cuota 1
incompleta pasan a «Cancelada», sus cuotas dejan de contar y lo pagado queda por devolver.
Antes de confirmar se muestra la lista. Si cambia quiénes están en ella, se muestra otra vez. Se
cancelan todas o ninguna.

Si después del cierre se anula un pago de la cuota 1, el estudiante sigue inscrito y se anota
el pago correcto con su fecha real. Si en realidad nunca pagó, se cancela en otro cierre.

Si el cierre canceló a alguien por error, administración lo inscribe fuera de fecha (RN-01).
Sus pagos se anulan y se anotan en la inscripción nueva, con su fecha real.

- Mensajes: «La cuota 1 vence el 26/02/2027. Todavía no se puede cerrar la matrícula».
  «Inscripciones por cancelar: 3. Lo pagado quedará por devolver». «No hay inscripciones por
  cancelar en este ciclo». «La cuota 1 ya venció: este pago quedará por devolver».

### RN-10. Mora

Cada cuota atrasada suma S/ 0.05 por día. Ese monto se guarda en el ciclo. La mora corre
desde el día siguiente al vencimiento y se detiene el día en que la cuota se completa: lo
pendiente ya no crece. Se paga sola o junto con otra cuota, en cualquier momento. La cuota
1 no genera mora.

Un depósito que es solo por la mora se anota en la última cuota completa, aunque sea la 1. La
mora de un pago se cuenta hasta el día del depósito, no hasta el día en que se anota.

- Ejemplo: una cuota vence el 31/03 y se completa el 10/04. Son 10 días: S/ 0.50.

### RN-11. Deuda anterior

No se inscribe a quien debe algo de un ciclo anterior. Cuentan la mora y todas las cuotas que
le falten, aunque todavía no venzan.

- Ejemplo: a Luis solo le falta la cuota 5 del 2027-1, que vence el 30/06. El 20/06 quiere
  inscribirse en el 2027-2: primero la paga.
- Mensaje: «Este estudiante debe S/ 500.50 del ciclo 2027-1. Debe pagarlo antes de
  inscribirse».

### RN-12. Devolución

El dinero por devolver se marca como devuelto una sola vez, después de entregarlo. Queda cuánto
fue, quién lo marcó y cuándo, y no se deshace.

- Mensajes: «Este dinero ya fue devuelto». «Este pago no tiene dinero por devolver». «El monto
  por devolver cambió: vuelve a la lista».

### RN-13. Ciclo y calendario

Hay dos ciclos por año. Se llaman con el año, un guion y el número: 2027-1 y 2027-2.

Un ciclo solo se guarda con su calendario completo: las 5 cuotas y la de al contado. Cada
una de las 5 cuotas vence después de la anterior. Si el ciclo ya tiene inscritos, su
calendario y su mora no se cambian. Las inscripciones canceladas no cuentan.

- Mensajes: «Escribe el ciclo así: 2027-1». «Faltan las cuotas 4 y 5 de la modalidad en
  cuotas». «La cuota 3 debe vencer después de la cuota 2». «Este ciclo ya tiene inscritos: su
  calendario y su mora no se pueden cambiar».

### RN-14. Inscripción hecha por error

Se cancela con un motivo. Queda quién la canceló y cuándo, y no se deshace. Si tiene pagos
vigentes, primero se anulan y después se anotan en la inscripción correcta.

- Ejemplo: inscribieron a Luis al contado por error y ya pagó S/ 700. Se anula ese pago, se
  cancela la inscripción, se le inscribe en cuotas y se anota el pago otra vez, con el mismo
  número de operación.
- Mensajes: «Escribe el motivo de la cancelación». «Esta inscripción tiene pagos: anúlalos
  primero». «Esta inscripción ya está cancelada».

## 4. Datos

### Tablas

| Tabla                      | Campos importantes                                                                                                                                                   | No se repite                             |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| Usuario                    | Los que trae Django                                                                                                                                                  | Nombre de usuario                        |
| Estudiante                 | Documento (DNI de 8 dígitos), nombres, apellidos                                                                                                                     | Documento                                |
| Ciclo                      | Nombre, mora por día                                                                                                                                                 | Nombre                                   |
| CuotaCiclo (el calendario) | Ciclo, modalidad, número, vencimiento, monto                                                                                                                         | Ciclo + modalidad + número               |
| Matricula                  | Estudiante, ciclo, modalidad, estado, fecha de retiro; quién y cuándo la inscribió (con motivo, si fue fuera de fecha), la canceló (con motivo) y anotó el retiro    | Estudiante + ciclo, salvo las canceladas |
| Cuota                      | Matrícula, número, vencimiento, monto                                                                                                                                | Matrícula + número                       |
| Pago                       | Cuota, operación, fecha de pago, monto, parte a la mora, parte por devolver, monto devuelto, estado; quién y cuándo lo registró, lo anuló (con motivo) y lo devolvió | Operación, salvo los anulados            |
| Conciliacion               | Nombre del archivo, desde, hasta, quién y cuándo                                                                                                                     | —                                        |
| LineaBanco                 | Conciliación, fila, operación, fecha, monto                                                                                                                          | Conciliación + fila                      |

### Ejemplo de calendario: ciclo 2027-1

| Modalidad  | Cuota | Vence      | Monto   |
| ---------- | ----- | ---------- | ------- |
| En cuotas  | 1     | 26/02/2027 | S/ 700  |
| En cuotas  | 2     | 31/03/2027 | S/ 500  |
| En cuotas  | 3     | 30/04/2027 | S/ 500  |
| En cuotas  | 4     | 31/05/2027 | S/ 500  |
| En cuotas  | 5     | 30/06/2027 | S/ 500  |
| Al contado | 1     | 26/02/2027 | S/ 2700 |

La cuota 1 incluye el derecho de matrícula, que en este ejemplo es de S/ 200.

### Estados

- **Matrícula:** de Inscrita a Cancelada, al cerrar la matrícula o si fue un error. De
  Inscrita a Retirada, si ya estaba matriculado.
- **Pago:** de Vigente a Anulado.
- Ningún cambio se deshace.

### Lo que se calcula y no se guarda

El saldo, el atraso, la mora, quién está matriculado y si está «Al día», «Con atraso» o «En
riesgo». La cuota no tiene estado: deja de contar si su matrícula está cancelada. De una
conciliación se guarda lo que trajo el archivo, pero no el resultado.

### Lo que la base de datos impide

- Repetir lo que indica la tabla. Las claves de la RN-01 y la RN-04 llevan una condición.
- Un pago con monto cero o negativo, o con partes que sumen más que su monto.
- Un pago anulado o una matrícula cancelada sin motivo, sin quién o sin cuándo. Al cerrar la
  matrícula, el motivo lo escribe el sistema.
- Una matrícula retirada sin fecha de retiro, sin quién la anotó o sin cuándo.
- Devolver más de lo que hay por devolver, y anular un pago que ya tuvo una devolución.
- Una conciliación que termina antes de empezar.
- Borrar un estudiante o un ciclo que ya tiene matrículas.

## 5. Acciones y pantallas

Los datos simples se manejan en el panel. Las acciones con reglas van en pantallas propias,
con el mismo marco del panel.

| Acción                                    | Quién          | Reglas                     | Dónde               |
| ----------------------------------------- | -------------- | -------------------------- | ------------------- |
| Registrar y corregir estudiantes          | Los dos roles  | —                          | Panel               |
| Crear ciclos, con su calendario y su mora | Administración | RN-10, RN-13               | Panel               |
| Borrar estudiantes o ciclos sin uso       | Administración | —                          | Panel               |
| Ver matrículas, cuotas y pagos            | Los dos roles  | —                          | Panel, solo lectura |
| Inscribir                                 | Los dos roles  | RN-01, RN-11               | Pantalla propia     |
| Inscribir fuera de fecha                  | Administración | RN-01                      | Pantalla propia     |
| Cancelar una inscripción hecha por error  | Los dos roles  | RN-14                      | Pantalla propia     |
| Registrar un pago                         | Los dos roles  | RN-03, RN-04, RN-09, RN-10 | Pantalla propia     |
| Anular un pago                            | Los dos roles  | RN-05                      | Pantalla propia     |
| Ver y descargar deudas                    | Los dos roles  | RN-02, RN-06, RN-10        | Pantalla propia     |
| Retirar                                   | Los dos roles  | RN-07                      | Pantalla propia     |
| Conciliar                                 | Los dos roles  | RN-08                      | Pantalla propia     |
| Cerrar la matrícula                       | Administración | RN-09                      | Pantalla propia     |
| Marcar una devolución                     | Administración | RN-12                      | Pantalla propia     |
| Crear y suspender cuentas                 | Administración | —                          | Panel               |
| Cambiar el rol o la clave de otra persona | Administración | —                          | Panel               |

Sin uso quiere decir que nunca tuvo una inscripción, ni siquiera cancelada: por ejemplo, una
ficha repetida con el DNI mal escrito.

- **Analista ve al entrar:** estudiantes, ciclos (solo para ver), inscribir, matrículas,
  pagos, deudas y conciliación.
- **Administración ve al entrar:** lo mismo, y además crear ciclos, cierre de matrícula,
  devoluciones y cuentas.

## 6. Arquitectura

    config/         settings.py (configuración), urls.py (rutas) y formats/ (decimales con punto)
    usuarios/       las cuentas del personal y roles.py, con los permisos de cada rol
    cobranza/       estudiante, ciclo, matrícula, cuota y pago
    conciliacion/   el archivo del banco y la comparación
    templates/      las plantillas HTML y las páginas de error; admin/ agrega botones al panel
    docs/           PLAN.md, capturas/ (las del README) y problemas/ (errores resueltos)

Archivos de una app, según lo que necesite:

    models.py       los datos, qué es válido y el saldo de cada cuota
    servicios.py    las acciones: inscribir, pagar, anular, cerrar
    consultas.py    el SQL propio
    excel.py        el archivo de Excel con las deudas
    archivo.py      la lectura del archivo del banco
    admin.py        cómo se ve en el panel
    views.py, forms.py y urls.py    las pantallas propias
    management/commands/            los comandos propios: cargar_ejemplo
    tests/          las pruebas

**Reglas**

- Las acciones están en `servicios.py`. Ni las vistas ni las plantillas tienen reglas.
- Una acción que cambia varias cosas se hace completa o no se hace (`transaction.atomic`).
- Al repartir un pago se bloquea su matrícula (`select_for_update`), para que dos pagos a
  la vez no usen el mismo saldo. El cierre bloquea todas las inscripciones del ciclo: un pago
  que llega mientras tanto espera.
- El atraso y la mora se calculan en un solo lugar: `cobranza/consultas.py`.

**Base de datos**

- Las tablas cambian solo con migraciones. Una que ya se aplicó no se edita.
- La aplicación entra con su propio usuario, `cobranza_app`, nunca con `postgres`.
- El dinero se guarda con decimales exactos, nunca con `float`.

**Seguridad**

- Todo pide iniciar sesión, y cada pantalla dice qué permiso exige.
- Cada rol es un grupo. Sus permisos están en `usuarios/roles.py` y se aplican con `migrate`:
  en el panel no se editan.
- Quién hizo algo sale de la sesión, nunca del formulario.
- Administración no puede convertir a nadie en superusuario, tampoco a sí misma. No ve las
  cuentas de los superusuarios ni les cambia la clave.
- Nadie se suspende ni se cambia el rol a sí mismo: lo hace otra persona.
- Una cuenta se suspende, pero no se borra. Al suspenderla, su sesión termina en el momento.
- El panel no permite editar ni borrar pagos, tampoco al superusuario.
- Tras 5 intentos fallidos seguidos, esa cuenta se bloquea 15 minutos en cualquier
  computadora. Insistir no alarga el bloqueo, y las demás cuentas siguen entrando.
- Las claves van en `.env`, con nombres que empiezan en `COBRANZA_`. Nunca en Git.
- Con `COBRANZA_DEBUG=False`, un error no muestra su detalle. La aplicación responde solo a
  los nombres de `COBRANZA_ALLOWED_HOSTS`.

**Errores y fechas**

- El mensaje de una regla sale en español, nunca como un error 500.
- Hay páginas propias para 403, 404 y 500.
- La hora es la de Lima. En las pruebas, la fecha se fija.

**Pruebas y Git**

- Cada RN tiene una prueba que la nombra y que falla si se quita la regla.
- Las pruebas usan PostgreSQL de verdad, en una base aparte.
- Un cambio por rama, con mensajes como `feat:`, `fix:` o `docs:`.

## 7. Etapas

| N.º | Etapa                          | Qué se ve funcionando                                                   | Reglas                     | Estado    |
| --- | ------------------------------ | ----------------------------------------------------------------------- | -------------------------- | --------- |
| 1   | Esqueleto                      | Entro al panel, registro a Luis y lo veo también en una pantalla propia | —                          | Terminada |
| 2   | Ciclos e inscripción           | Inscribo a Luis y aparecen sus cuotas. GitHub corre las pruebas         | RN-01, RN-13, RN-14        | Terminada |
| 3   | Pagos                          | Anoto S/ 300 de una cuota de S/ 500, faltan S/ 200, y anulo un pago     | RN-03, RN-04, RN-05, RN-09 | Terminada |
| 4   | Roles y cuentas                | El analista no ve las cuentas y el login se bloquea tras 5 fallos       | RN-01                      | Terminada |
| 5   | Deudas y mora                  | Veo quién debe y cuánto, y lo abro en Excel                             | RN-02, RN-06, RN-10, RN-11 | Terminada |
| 6   | Cierre, retiros y devoluciones | Cierro la matrícula y quien no completó la cuota 1 queda cancelado      | RN-07, RN-09, RN-12        | Terminada |
| 7   | Conciliación                   | Subo el archivo del banco y veo qué coincide y qué no                   | RN-08                      | Terminada |
| 8   | Entrega                        | Otra persona lo arranca siguiendo el README                             | —                          | Terminada |

## 8. Para después

- **Publicarla en un servidor.** Falta el HTTPS, que las cookies viajen solo por HTTPS y un
  programa como gunicorn. `manage.py check --deploy` dice qué opciones cambiar.
- **Docker Compose**, para arrancar todo con un solo comando.
- **Páginas en las listas propias:** estudiantes, deudas, devoluciones y conciliaciones.
- **Gráficos** de lo cobrado y lo que se debe.

## 9. Decisiones y motivos

- **El calendario se escribe en cada ciclo.** Un vencimiento puede caer en el último día
  hábil, y calcularlo obligaría a guardar los feriados.
- **Las cuotas vencen en orden.** Un año mal escrito dejaría una cuota atrasada desde el
  primer día.
- **Al contado es una sola cuota.** Así, cada pago sigue siendo de una cuota.
- **Un depósito para dos cuotas no se reparte.** El instituto pide un depósito por cuota.
- **Las cuotas se pagan en orden.** Si falta un pago anterior que nadie anotó, se descubre en
  ese momento.
- **Se rechaza una fecha futura o de hace un año.** Con un año mal escrito, un pago atrasado
  parecería hecho a tiempo.
- **El número de operación solo lleva números.** Así, «0012 3456» y «00123456» no entran como
  dos pagos distintos.
- **Lo que sobra se confirma antes de guardar.** Puede ser un monto mal escrito, y corregirlo
  después obliga a anular el pago. Se confirma el monto y no un «sí»: una casilla marcada
  antes no vale para otro monto.
- **Al anular un pago, los demás no cambian.** Un pago guardado nunca se edita. Límite
  conocido: si a otro pago de esa cuota le sobró dinero, sigue por devolver aunque la cuota
  vuelva a tener saldo. Para usarlo, ese pago también se anula y se anota otra vez. Si al
  corregir un pago baja la mora, lo pagado de más cubre la mora que venga después.
- **La matrícula la cierra una persona.** Un pago hecho a tiempo puede anotarse tarde, y un
  cierre automático cancelaría a ese estudiante por error.
- **El cierre confirma la lista que se vio.** Mientras alguien la mira, otra persona puede anotar
  el pago que faltaba. En ese caso no se cancela a nadie y se muestra la lista nueva.
- **La fecha de retiro es el día en que avisó.** El personal puede anotarlo días después.
- **El cierre no cancela a quien ya se retiró.** Un retiro no se deshace. Límite conocido: si
  después se anula su pago de la cuota 1 y en realidad nunca la pagó, lo que pagó por otras
  cuotas no pasa a por devolver.
- **Un depósito en una inscripción cancelada se anota.** Queda por devolver: así no se pierde de
  vista y coincide con el archivo del banco.
- **Un pago con dinero devuelto no se anula.** Si se anulara y se anotara otra vez, ese dinero
  volvería a salir por devolver y se podría entregar dos veces. Límite conocido: si ese pago
  estaba mal anotado, ya no se corrige.
- **Lo devuelto se guarda como un monto.** Casi siempre es todo lo que sobró. Pero si después el
  cierre cancela esa inscripción, el resto de ese depósito también se devuelve, y solo falta la
  diferencia. Límite conocido: quién y cuándo son los de la última devolución.
- **Una fecha distinta no coincide.** La fecha decide la mora y si la cuota 1 se pagó a tiempo.
  Límite conocido: si el banco registra el lunes un depósito del sábado, siempre sale «Fecha
  distinta», aunque el pago esté bien anotado.
- **El archivo del banco se acepta completo o se rechaza.** Si se saltara una fila mal escrita o
  de otras fechas, ese depósito quedaría sin comparar y nadie lo notaría.
- **El resultado de una conciliación no se guarda.** Se calcula al abrir la página. Al corregir
  un pago cambia solo, sin subir el archivo otra vez. Límite conocido: un archivo equivocado se
  queda en la lista, aunque no cambia ningún pago.
- **Al conciliar, los ceros de adelante cuentan.** Límite conocido: si alguien guarda el archivo
  con Excel, esos ceros se borran y cada pago sale como faltante en los dos lados. La pantalla lo
  advierte.
- **El atraso y la mora no se guardan.** Habría que actualizarlos todos los días.
- **Todo lo que se debe sale de una misma consulta.** Así, el reporte, la inscripción y el
  pago calculan igual.
- **El reporte de deudas suma lo atrasado y la mora.** Lo que todavía no vence no aparece ahí,
  pero sí cuenta para inscribirse en otro ciclo (RN-11). Por eso los dos montos pueden ser
  distintos.
- **La mora de un pago se cuenta hasta el día del depósito.** Si el personal lo anota días
  después, esa demora no es del estudiante.
- **La mora es baja por la ley.** La Ley 29947 limita la mora de las pensiones a la tasa
  interbancaria del BCRP. Con 4.50 % al año (tasa de referencia de diciembre de 2026), el
  tope sobre S/ 500 es de unos S/ 0.06 por día. Límite conocido: si queda poco saldo, un
  monto fijo puede superar ese tope.
- **Inscribir y pagar van en pantallas propias.** Si dos personas chocan en el mismo
  segundo, el panel mostraría un error 500.
- **Al inscribir se escribe el DNI.** Con un número equivocado casi nunca aparece otro
  estudiante, y la pantalla avisa que ese DNI no existe. Una lista con todos los estudiantes
  sería larga y es fácil elegir la fila de al lado.
- **Solo se acepta DNI.** Es lo más simple para empezar, y tiene un formato que se puede
  revisar. Aceptar otro documento después es agregar un campo con su tipo.
- **Un ciclo con inscritos no se corrige.** Así nadie cambia por accidente lo que los
  estudiantes ya aceptaron. La mora por día tampoco se cambia: se guarda en el ciclo y
  movería la deuda de todos. Límite conocido: para corregir un error hay que cancelar esas
  inscripciones y repetirlas.
- **Fuera de fecha inscribe solo administración.** Sin esa salida, un error del personal
  descubierto tarde dejaría al estudiante fuera del ciclo.
- **Los permisos de cada rol están en el código.** Así son iguales en todas las computadoras,
  cada cambio queda en Git y hay pruebas que los revisan.
- **Una cuenta se suspende y no se borra.** Cada inscripción y cada pago guarda quién lo hizo.
- **Nadie se suspende ni se cambia el rol a sí mismo.** Si la única persona de administración
  lo hiciera por error, solo el superusuario podría arreglarlo.
- **Se bloquea la cuenta y no la red.** En una oficina todos comparten la red, y los errores de
  una persona dejarían a las demás sin entrar. Límites conocidos: alguien puede bloquear a
  propósito la cuenta de otra persona, y probar una misma clave común en muchas cuentas no
  bloquea ninguna. Por eso `settings.py` apaga el aviso `axes.W006`, que pide sumar la red.
- **Administración escribe la primera clave de cada cuenta.** El proyecto no envía correos.
  Límite conocido: conoce esa clave hasta que la persona la cambia.
- **WhiteNoise entrega los estilos.** La otra opción era un programa aparte, como nginx, que es
  una pieza más por instalar. Los toma de la carpeta de cada librería, y por eso no hace falta
  correr `collectstatic`.
- **El ejemplo cuenta los días desde hoy.** Con fechas fijas, en unos meses todas las cuotas
  estarían vencidas. Usa las mismas acciones que las pantallas, y así cumple las mismas reglas.
- **El ejemplo solo se carga con `COBRANZA_DEBUG=True`.** En un servidor se mezclaría con datos
  reales, y un pago no se puede borrar.
