# Plan 002 — Paridad Train/Serve de Features y Tratamiento de Huecos Temporales

- **Spec:** [spec.md](spec.md) (`aprobada`) · **Constitución:** [docs/constitucion.md](../../docs/constitucion.md)

## Archivos y separación lógica pura vs E/S
Sin nuevas dependencias en `pyproject.toml`. Requiere confirmación previa del usuario antes de modificar `config/config.yaml` (3 campos nuevos en `features`: `ventanas_volatilidad_horas`, `ventana_volumen_horas`, `cobertura_minima`).

- **`notebooks/04_validacion_features_gaps_spec002.ipynb` *(nuevo — exploración previa)*:** valida la lógica sobre `data/raw/btcusdt_1h.parquet` (`27` huecos reales, `3` velas `volume == 0`), compara retornos antes/después en huecos (incluyendo el de `34h`), cuantifica filas retenidas/descartadas, verifica cero infinitos e invarianza causal y cierra con una celda final de resumen conciso (resultados verificados, hallazgos clave y veredicto para promover a `src/`).
- **`config/config.yaml` y `src/mo_trading/config.py` *(modificar)*:**
  - `TargetConfig`: endurece `horizonte_horas` a `ge=2` (desviación estándar muestral válida).
  - `FeaturesConfig`: añade `ventanas_volatilidad_horas: dict[str, int]` (`vol_6h: 6`, `vol_1d: 24`, `vol_1w: 168`, `vol_1m: 720`, cada valor `>= 2`), `ventana_volumen_horas: int` (`20`, `>= 1`) y `cobertura_minima: float` (`0.90`, `0 < c <= 1`), más validador de modelo que exige `nombres` sin duplicados e igual a `set(ventanas_volatilidad_horas) | {"vol_rel"}`.
- **`src/mo_trading/features/volatility.py` *(modificar — núcleo puro compartido)*:** sin E/S ni imports de `labeling/`. Implementa:
  - `validar_serie_horaria(df, columnas_requeridas)` (`RF-2`): exige no vacío, columnas requeridas, `DatetimeIndex` UTC sin `NaT`, estrictamente creciente sin duplicados, alineado a `1h` exacta usando `.as_unit("ns").asi8 % 3_600_000_000_000 == 0` (inmune a `us`/`ns` en `pandas 3.1`), finitos, `close > 0` y `volume >= 0` si aplica; no muta `df`.
  - `calcular_retornos_log_horarios(df)` y helper interno de malla horaria regular `1h` UTC (`RF-3`): reindexa sobre `pd.date_range(t_0, t_end, freq="1h")` preservando unidad/tz, calcula `np.log(close).diff()` (invalidando automáticamente a `NaN` el retorno tras cualquier hueco `> 1h`) y realinea a `df.index`.
  - `construir_features_volatilidad(df, cfg=None)` (`RF-1, RF-4, RF-5`): calcula volatilidades en `(t - W, t]` con `min_periods = max(2, ceil(W * cobertura_minima))` y `ddof=1`, aplica máscara de warm-up calendario (`t < t_0 + W`), calcula `vol_rel` en `(t - W_vol, t]` con `min_periods = max(1, ceil(W_vol * cobertura_minima))`, máscara de warm-up (`t < t_0 + (W_vol - 1)h`) y protección ante media `== 0` (`NaN`, nunca `inf`), realinea a `df.index` y devuelve `(df_features[nombres], nombres)`.
- **`src/mo_trading/labeling/volatility_target.py` *(modificar — núcleo puro de entrenamiento)*:** importa la validación y el cálculo de retornos en malla desde `features/volatility.py` (dependencia unidireccional `labeling → features`), valida `horizonte >= 2` (por defecto `CONFIG.target.horizonte_horas`), calcula `std_futura` en `(t, t + H]` sobre la malla `1h` con `min_periods=H` y `ddof=1` (`100%` estricto, `RF-6`), realinea a `df.index` y retorna copia de `df` con `retorno_log` y `std_futura` sin mutar la entrada.
- **`src/mo_trading/cli.py` *(modificar — ensamblaje en `ejecutar_train`)*:** calcula `construir_features_volatilidad(df_raw, cfg.features)` y `construir_target_volatilidad(df_raw, horizonte=cfg.target.horizonte_horas)` de forma independiente sobre `df_raw`, alinea por marca temporal (`join`) y aplica `.dropna()` (`RF-7`).

## Interfaz externa y decisiones clave
- **Interfaz externa:** `mo-trading train` mantiene su interfaz CLI y contrato de dataset procesado (`std_futura` + 5 features en orden configurado); `mo-trading info` sigue reportando la configuración activa.
- **Dependencia unidireccional `labeling → features` en lugar de crear un subpaquete `core/`:** cumple Principio 6 (`features/` nunca importa `labeling/`) y Principio 9 (simplicidad proporcional sin nuevos paquetes para dos helpers).
- **Reindexado temporal a malla `1h` regular en vez de `rolling("Xh")` sobre índice irregular:** al reindexar explícitamente a la malla `1h`, `.diff()` invalida de forma natural y vectorizada el primer retorno tras cualquier hueco `> 1h`, y `shift(-1).rolling(H, min_periods=H).std().shift(-(H-1))` garantiza cobertura `100%` exacta en `(t, t + H]` sin bucles.
- **Preservar columna `retorno_log` (ya libre de saltos multi-hora) en el retorno de `construir_target_volatilidad`:** mantiene compatibilidad con diagnósticos/tests del módulo de etiquetado mientras `features/volatility.py` ignora dicha columna y opera directamente sobre OHLCV.

## Bloques de ejecución

- [x] **Bloque 1 — Validación empírica previa sobre el histórico real**
  - **Archivos:** `notebooks/04_validacion_features_gaps_spec002.ipynb` · **RF:** Criterio 1, verificación empírica `RF-3..RF-6`.
  - **Hecho cuando:** el notebook se ejecuta limpio sobre `data/raw/btcusdt_1h.parquet`, demuestra eliminación de los `27` saltos multi-hora (incluido el de `34h`), cuantifica filas retenidas/descartadas por feature y target con `cobertura_minima=0.90` y warm-up completo, verifica las `3` velas `volume == 0`, comprueba cero infinitos e invarianza causal, y cierra con su celda final de resumen conciso y veredicto.

- [x] **Bloque 2 — Configuración externalizada y validada** *(pedir confirmación antes de editar `config/config.yaml`)*
  - **Archivos:** `config/config.yaml`, `src/mo_trading/config.py`, `tests/test_config.py` · **RF:** `RF-7`.
  - **Hecho cuando:** `FeaturesConfig` y `TargetConfig` cargan los nuevos campos por defecto (`cobertura_minima=0.90`, ventanas `6/24/168/720/20`, `horizonte_horas>=2`) y `tests/test_config.py` cubre valores fuera de rango e inconsistencias entre `nombres` y `ventanas_volatilidad_horas`; `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan en verde.

- [x] **Bloque 3 — Retornos horarios compartidos y features causales desacopladas**
  - **Archivos:** `src/mo_trading/features/volatility.py`, `tests/test_feature.py` · **RF:** `RF-1, RF-2, RF-3, RF-4, RF-5`.
  - **Hecho cuando:** `features/volatility.py` no importa `labeling/`, valida precondiciones sin mutar entrada, calcula retornos y las 5 features sobre malla `1h` con warm-up calendario y cobertura mínima; `tests/test_feature.py` verifica paridad directa sobre OHLCV puro, equivalencia exacta sin huecos, retornos `NaN` tras huecos, ventanas en tiempo real con cobertura arriba/abajo del umbral, warm-up calendario completo, `volume == 0` y media móvil `0` sin `inf`, series cortas (`1` vela), precondiciones inválidas e invarianza causal con y sin huecos; `uv run pytest -q` y `uv run ruff` en verde.

- [x] **Bloque 4 — Target estricto ante huecos e integración CLI**
  - **Archivos:** `src/mo_trading/labeling/volatility_target.py`, `tests/test_labeling.py`, `src/mo_trading/cli.py`, `tests/test_cli.py` · **RF:** `RF-2, RF-3, RF-6, RF-7`, Criterios 1–2.
  - **Hecho cuando:** `volatility_target.py` reutiliza los retornos en malla de `features/volatility.py` y exige `100%` de retornos horarios en `(t, t + H]`; `tests/test_labeling.py` cubre serie limpia, hueco en `t + 1h`, hueco intermedio y final de horizonte, fin de serie, `horizonte < 2`, no mutación e igualdad con `calcular_retornos_log_horarios`; `tests/test_cli.py` verifica el cálculo independiente de features y target en `ejecutar_train`; chequeo en frío sobre `data/raw/btcusdt_1h.parquet`, `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .` pasan al 100%.
