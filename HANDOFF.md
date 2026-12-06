# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
**Fase 2 · Spec 004 (`004-mlops-champion-challenger-bundle-ci`)** en fase **`implement`** (`Bloque 1/4` cerrado): implementar `registry.py` + firmas/Champion vs Challenger en `train.py` (Bloque 2), CLI `mo-trading models` + `.github/workflows/ci.yml` (Bloque 3) y promoción inicial de `v4` (Bloque 4).

## Estado verificado (2026-12-06)
- **Fase 0 y Fase 1 COMPLETADAS** (Specs `001`, `002` y `003` cerradas: `implementada`, `CUMPLIDA`).
- **Spec 004 — Bloque 1 cerrado:**
  - `config/config.yaml` y `src/mo_trading/config.py`: añadidos `alias_champion="champion"`, `margen_mejora_champion=0.0`, `champion_dir="models/champion"` (`champion_dir_abs`).
  - `src/mo_trading/training/bundle.py`: firma explícita, manifiesto `SHA-256`, validación estricta (`SHA-256`, firma, cargabilidad, predicción `> 0`) y publicación atómica por swap sin dependencia de MLflow en runtime.
  - **Verificación real:** `164 passed` (`uv run pytest -q`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`49 files already formatted`).
- **Alcance del proyecto (`docs/architecture.md`):** portafolio local cerrando en **Fase 3** (API FastAPI + `Dockerfile`, sin VPS ni Fase 4).

## Decisiones vigentes
- **Champion vs Challenger (`RF-2`):** re-evaluar `@champion` y candidato sobre el mismo `hold-out` actual; reemplaza solo si vence en `MAE` y `QLIKE` (conserva `@champion` en empate o incompatibilidad de esquema).
- **Seguridad (`GEMINI.md`):** pedir confirmación explícita antes de promover `v4` en `mlflow.db` / `models/champion/` (Bloque 4).

## Archivos activos (rutas exactas)
- `specs/004-mlops-champion-challenger-bundle-ci/{spec,plan}.md` (`Bloque 1/4` `[x]`)
- `src/mo_trading/training/{bundle,registry,train}.py` (foco de Bloque 2)
- `src/mo_trading/cli.py`, `.github/workflows/ci.yml`, `tests/`

## Próximo paso exacto
Ejecutar `/sdd implement 004-mlops-champion-challenger-bundle-ci Bloque 2` (o Bloques 2 y 3).
