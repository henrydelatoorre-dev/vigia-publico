# vigia-publico

Vigía mínimo: cada hora mira las últimas corridas de dos workflows de otro repo del mismo dueño
y, si llevan demasiado sin salir bien, pide el rescate y avisa.

- `vigia.py`: solo librería estándar de Python y la CLI `gh`.
- `test_vigia.py`: pruebas (`python3 -m unittest -v`).
- Modo `sombra` por defecto (no dispara nada). Variable `MODO=activo` para dispararlos.
- No contiene claves: el permiso viene del secreto `VIGIA_PAT` del repositorio.
