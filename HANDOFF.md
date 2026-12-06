# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
**Fase 2 · Spec 004 (`004-mlops-champion-challenger-bundle-ci`)** en fase **`implement`** (`Bloques 1–3/4` cerrados): falta únicamente **Bloque 4** (promover `v4` como `@champion` inicial y publicar `models/champion/` previa confirmación) y cierre con `/sdd validate 004-mlops-champion-challenger-bundle-ci`.

## Estado verificado (2026-12-06)
- **Spec 004 — Bloques 1–3 cerrados:**
  - **Bloque 1:** `config/config.yaml` + `src/mo_trading/config.py`, `src/mo_trading/training/bundle.py` (bundle atómico `models/champion/` con firma, `SHA-256` y verificación sin MLflow).
  - **Bloque 2:** `src/mo_trading/training/registry.py` (`evaluar_champion_vs_challenger`, compatibilidad de esquema, `promover_version_a_champion`, `listar_versiones_modelo`), `evaluate.py` + `train.py` (firmas `infer_signature`, doble compuerta + *Champion vs Challenger*).
  - **Bloque 3:** `src/mo_trading/cli.py` (`mo-trading models list` y `mo-trading models promote --version N`) y `.github/workflows/ci.yml`.
- **Verificación real:** `171 passed` (`uv run pytest -q`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`51 files already formatted`).
- **Alcance del proyecto (`docs/architecture.md`):** portafolio local cerrando en **Fase 3** (API FastAPI + `Dockerfile`, sin VPS ni Fase 4).

## Decisiones vigentes
- Pedir confirmación explícita antes de ejecutar **Bloque 4** (`uv run mo-trading models promote --version 4`), que escribirá el alias `@champion` en `mlflow.db` y creará `models/champion/`.

## Archivos activos (rutas exactas)
- `specs/004-mlops-champion-challenger-bundle-ci/{spec,plan}.md` (`Bloques 1–3/4` `[x]`)
- `src/mo_trading/{config,cli}.py`, `src/mo_trading/training/{bundle,registry,evaluate,train}.py`
- `.github/workflows/ci.yml`, `tests/test_{config,bundle,registry,training,cli}.py`

## Próximo paso exacto
Confirmar modificación de `mlflow.db` / `models/champion/`, ejecutar `/sdd implement 004-mlops-champion-challenger-bundle-ci Bloque 4` y cerrar con `/sdd validate 004-mlops-champion-challenger-bundle-ci`.
