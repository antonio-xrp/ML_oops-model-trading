# Plan 004 — MLOps Core: Registro con Firmas, Champion vs Challenger, Bundle e Integración Continua

- **Spec:** [spec.md](spec.md) (`aprobada`) · **Constitución:** [docs/constitucion.md](../../docs/constitucion.md)

## Archivos y separación lógica pura vs E/S
Sin nuevas dependencias en `pyproject.toml`. Requerirá confirmación previa antes de modificar `config/config.yaml` (Bloque 1) y antes de promover `v4` a `@champion` en `mlflow.db` y `models/champion/` (Bloque 4).

- **`config/config.yaml` y `src/mo_trading/config.py` *(modificar)*:** `TrainingConfig` añade `alias_champion: str` (`"champion"`), `margen_mejora_champion: float` (`0.0`, `>= 0.0`) y `champion_dir: Path` (`"models/champion"`), exponiendo `champion_dir_abs` en `Config` (`RF-2, RF-3, RF-5`).
- **`src/mo_trading/training/bundle.py` *(nuevo — núcleo puro + borde atómico)*:**
  - Lógica pura: `calcular_sha256_archivo`, `construir_firma_modelo` (esquema `features` ordenadas `float64` + salida `std_futura` `float64 > 0`), `construir_manifiesto_bundle` (con `referencia_utc` inyectable) y `validar_integridad_bundle` (valida archivos, `SHA-256`, firma, carga `joblib` y predicción finita `> 0`).
  - Borde E/S: `publicar_bundle_champion` prepara un directorio temporal hermano, valida el staging antes de reemplazar `champion_dir` mediante swap atómico (preservando el bundle previo ante fallo) y `cargar_bundle_champion` carga el bundle desacoplado de MLflow (`RF-3`).
- **`src/mo_trading/training/registry.py` *(nuevo — lógica pura + borde MLflow)*:**
  - Lógica pura: `evaluar_champion_vs_challenger(metricas_challenger, metricas_champion, margen)` (exige mejora estricta en `MAE` y `QLIKE` si `margen == 0`, o mejora `>= margen` en ambos; conserva `@champion` en empate) y `verificar_compatibilidad_esquema(feats_champion, feats_actuales)` (`RF-2`).
  - Borde MLflow: `obtener_champion_actual`, `evaluar_candidato_contra_champion`, `listar_versiones_modelo` y `promover_version_a_champion(version_registro, cfg, *, referencia_utc=None)` usando `MlflowClient(tracking_uri=...)` explícito (`RF-1, RF-2, RF-4`).
- **`src/mo_trading/training/train.py` *(modificar — orquestación)*:** registra modelos aprobados con `mlflow.models.infer_signature`, evalúa *Champion vs Challenger* sobre el mismo `hold-out` actual, promueve `@champion` + bundle solo al ganar o en *bootstrap*, y registra como `no_promovido` (o `esquema_incompatible`) en caso contrario (`RF-1, RF-2, RF-3`).
- **`src/mo_trading/cli.py` *(modificar — borde CLI)*:** añade subgrupo `mo-trading models` con `list` y `promote --version <N>` (inspección, promoción manual y *rollback* seguro, `RF-4`).
- **`.github/workflows/ci.yml` *(nuevo — CI)*:** workflow en `push` y `pull_request` con `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -q` (sin red) y `uv run mo-trading info` (`RF-5`).

## Interfaz externa y decisiones clave
- **CLI:** `mo-trading train [--sin-ingesta]` conserva compatibilidad y reporta decisión de promoción (`promovido` / `no_promovido`); se añade `mo-trading models list` y `mo-trading models promote --version <N>` (código `0` si tiene éxito, `1` si falla validación/integridad).
- **Bundle en directorio atómico `models/champion/` (`model.pkl`, `meta.json`, `manifest.json`) vs puntero JSON:** copia verificada por `SHA-256` desacoplada de MLflow y de limpiezas en `models/`, lista para Fase 3 (`RF-3`).
- **Comparar `@champion` vs candidato sobre el mismo `hold-out` actual (y no contra métricas históricas):** evita sesgos al crecer el dataset; ante divergencia de `features`, detiene la promoción automática dejando disponible `models promote` manual si el cambio fue intencional.

## Bloques de ejecución

- [x] **Bloque 1 — Configuración externalizada y bundle determinístico atómico** *(confirmar antes de editar `config/config.yaml`)*
  - **Archivos:** `config/config.yaml`, `src/mo_trading/config.py`, `src/mo_trading/training/bundle.py`, `tests/test_{config,bundle}.py` · **RF:** `RF-3, RF-5`.
  - **Hecho cuando:** `Config` valida `alias_champion`, `margen_mejora_champion >= 0` y `champion_dir`; `bundle.py` publica y valida atómicamente `model.pkl`, `meta.json` y `manifest.json` (`SHA-256`, firma y predicción `> 0`), rechaza bundles corruptos preservando el previo y opera sin importar MLflow; `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 2 — MLflow Registry con firmas, Champion vs Challenger y promoción/rollback**
  - **Archivos:** `src/mo_trading/training/{registry,train}.py`, `tests/test_{registry,training}.py` · **RF:** `RF-1, RF-2, RF-3, RF-4`.
  - **Hecho cuando:** `train.py` adjunta firma MLflow en modelos aprobados y mantiene `rechazado` fuera del registro; `registry.py` cubre *bootstrap*, victoria, derrota, empate exacto, incompatibilidad de esquema y *rollback* seguro (rechazando versión inexistente/rechazada/corrupta e idempotente sobre `@champion`); `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 3 — Subcomandos CLI `models` y workflow de CI en GitHub Actions**
  - **Archivos:** `src/mo_trading/cli.py`, `tests/test_cli.py`, `.github/workflows/ci.yml` · **RF:** `RF-4, RF-5`.
  - **Hecho cuando:** `mo-trading models list` y `mo-trading models promote --version <N>` funcionan y retornan código `0`/`1` validados en `tests/test_cli.py`; `.github/workflows/ci.yml` valida sintaxis YAML y define `ruff check`, `ruff format --check`, `pytest` y `mo-trading info`; `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 4 — Promoción inicial de `v4` a `@champion` y verificación integral** *(confirmar antes de modificar `mlflow.db` / `models/champion/`)*
  - **Archivos/artefactos:** `mlflow.db`, `models/champion/` · **RF:** Criterios 1–3.
  - **Hecho cuando:** `uv run mo-trading models promote --version 4` promueve el modelo limpio de Fase 1 (`volatilidad_btc_ridge_20261205_211250`), `mo-trading models list` confirma `@champion` en `v4`, `cargar_bundle_champion` pasa validación `SHA-256` y predicción `> 0` sin MLflow, y toda la suite (`pytest`, `ruff check`, `ruff format --check`) pasa en verde.
