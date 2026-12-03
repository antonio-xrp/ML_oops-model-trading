# Fase · Validate (`<NNN-nombre>`)

Auditoría final en modo **solo lectura** (sin modificar archivos ni descargar datos en vivo).

1. Lee `docs/constitucion.md`, `spec.md` y `plan.md` (o `tasks.md` si aplica).
2. Ejecuta `uv run pytest -q --tb=short`, `uv run ruff check .` y `uv run ruff format --check .`.
3. Verifica cobertura de `spec.md` (`RF` → tests en `tests/` → `PASA` / `FALLA` / `SIN COBERTURA`) y que todo el checklist esté en `[x]`.
4. Comprobaciones prácticas aplicables (sin red ni escritura destructiva):
   - **Datos/ML:** chequeo en frío sobre el dataset local real y principios de `docs/constitucion.md`.
   - **CLI / API:** comandos y códigos de salida en `mo-trading`; endpoints/JSON frente a `docs/api_contract.md`.
   - **Visual (si aplica):** abre e inspecciona directamente los PNG/gráficos generados.
5. Confirma casos límite, criterios de cierre, ausencia de tests vacíos o *scope creep* y configuración externalizada (sin parámetros hardcodeados en `src/`).
6. Emite veredicto **`CUMPLIDA`** (proponiendo pasar a `Estado: implementada` y ejecutar `/handoff`) o **`NO CUMPLIDA`** detallando faltantes.
