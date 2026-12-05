# HANDOFF.md — mo_trading

> Foto viva de estado para abrir sesiones limpias entre fases (sobrescribir con `/handoff`, no acumular histórico).

## Objetivo activo
**Fase 1 · Spec 003 (`003-training-splits-metricas-modelo`)** en fase **`implement`** (`Bloque 1/5` cerrado): promover a `src/` splits temporales con purga (`>= 24h`), pipeline calibrado (`Ridge` lineal `target_transform="none"` + cota positiva `min_prediccion=1e-6`), métricas `MAE/RMSE/QLIKE/R²`, doble compuerta (`walk-forward` + `hold-out`), percentiles `365d` y `--sin-ingesta`.

## Estado verificado (2026-12-05)
- **Spec 001 y Spec 002:** cerradas (`implementada`, `CUMPLIDA`). `data/raw/btcusdt_1h.parquet`: `78,115` velas, SHA-256 `e5611ee6145b92750a9d8e89dc9e186a1ad6c663ac66f6ab026433b563f8259c`.
- **Spec 003 — Bloque 1 cerrado (`notebooks/05_validacion_training_spec003.ipynb`):**
  - Dataset limpio Spec 002: `76,195` filas (`2018-01-31` → `2026-12-03T20:00Z`), `min(std_futura) = min(vol_1d) = 0.000455 > 0` (`0` ceros/no finitos).
  - Purga `24h`: `dev = 60,933`, `23` purgadas, `holdout = 15,239`, cero solapamiento `(t, t + 24h]` en `hold-out` y `5` ventanas WF.
  - **Ganador en `dev` (sin consultar `hold-out`):** **`Ridge` lineal (`none`, `alpha = 1.0`)** — `MAE = 0.001975` vs `0.002340` (`-15.6%`, `5/5`), `RMSE = 0.002996` (`-15.4%`), `QLIKE = 0.4622` vs `0.8484` (`-45.5%`, `5/5`), `R² = +0.2667`, calibración OOF `0.987–1.045` en los 5 quintiles, `min_pred = 0.002113 > 0`. `log` y `log_smearing` sobre features lineales explotan exponencialmente en marzo 2020 (`R² = -7.34 / -10.04`).
  - **Percentiles `365d`:** `p33 = 0.003009` (`-18.2%` vs histórico `0.003678`) y `p66 = 0.004592` (`-22.3%` vs `0.005909`), rejilla `p0..p100` (`101` valores) monótona.
- **Verificación real:** `uv run pytest -q` (`112 passed`), `uv run ruff check .` (`All checks passed!`), `uv run ruff format --check .` (`41 files already formatted`).

## Decisiones vigentes
- Mantener `target_transform: "none"` y `ridge_alpha: 1.0` como default productivo en `config/config.yaml` (añadiendo `modelo_nombre: "volatilidad_btc_ridge"`, `target_transform: "none"` y `min_prediccion: 1.0e-6` para positividad estricta garantizada).
- Pedir confirmación explícita antes de editar `config/config.yaml` (Bloque 2) y antes de sobrescribir `data/`, `models/` y `mlflow.db` (Bloque 5).

## Archivos activos (rutas exactas)
- `specs/003-training-splits-metricas-modelo/{spec,plan}.md` (`Bloque 1/5` `[x]`)
- `notebooks/05_validacion_training_spec003.ipynb` (ejecutado con veredicto)
- `config/config.yaml`, `src/mo_trading/config.py`, `src/mo_trading/training/{splits,model,baselines,evaluate,train}.py`, `src/mo_trading/cli.py`

## Próximo paso exacto
Confirmar modificación de `config/config.yaml` y ejecutar `/sdd implement 003-training-splits-metricas-modelo Bloque 2` (configuración validada, splits con purga y pipeline calibrado + tests).
