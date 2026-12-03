# Fase · Implement (`<NNN-nombre> <bloque o T#>`)

Implementa los bloques o tareas solicitados del checklist activo (`plan.md`, o `tasks.md` en specs previas como `001`), sin avanzar a bloques no pedidos.

1. Lee `docs/constitucion.md`, `spec.md` y el checklist activo; avisa si falta completar una dependencia previa.
2. Implementa el código mínimo previsto junto con sus pruebas sin red en `tests/` derivadas de `spec.md` y sus casos límite (al corregir un bug, reproduce primero el fallo con un test). En notebooks o cierre documental, verifica directamente su `Hecho cuando:`.
3. Ejecuta y reporta el resultado real de `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` (usa `-v` o redirige a archivo solo para diagnosticar fallos), corrigiendo hasta dejarlo en verde. Si se generan gráficos clave o salida visual, guárdalos en PNG e inspecciónalos directamente.
4. Marca solo lo completado como `[x]` en el checklist y reporta archivos tocados, resultados reales, `RF` cubiertos e impacto en datos/modelos.
