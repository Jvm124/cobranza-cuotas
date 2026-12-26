# Ruff fallaba en GitHub y en Windows no

Resuelto el 25/12/2026, en el commit `959dedb`.

## Qué pasó

La primera vez que GitHub corrió los controles, falló el de Ruff. Las pruebas ni llegaron a
correr:

    EXE001 Shebang is present but file is not executable
     --> manage.py:1:1

En Windows, el mismo comando salía limpio.

## Por qué

La primera línea de `manage.py` es `#!/usr/bin/env python`. Indica que el archivo se puede
ejecutar directamente. En Linux eso necesita un permiso que en Windows no existe, así que Git
guardó el archivo sin él. Ruff revisa ese permiso solo en Linux.

## Cómo se arregló

Se agregó el permiso en Git, sin cambiar el contenido del archivo:

    git update-index --chmod=+x manage.py

En el commit se ve como `mode change 100644 => 100755 manage.py`.

## Qué enseña

- Que algo pase en mi computadora no asegura que pase en otra. Las pruebas de GitHub corren en
  Linux, como la mayoría de los servidores.
- Se corrigió la causa. Apagar la regla de Ruff habría escondido el error, y `./manage.py`
  seguiría sin funcionar en Linux.
