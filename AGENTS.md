# AGENTS.md — mo_trading

## Contexto del Proyecto

MVP minimalista de machine learning para predecir la volatilidad realizada futura de **BTC/USDT** mediante velas de **1h** y horizonte de **24h**, diseñado para evolucionar hacia un ciclo MLOps y una API REST (local primero, portable a VPS). Estima la magnitud del movimiento, no su dirección.

**Stack MVP:** Python 3.13, `uv`, `ccxt`, `pandas`, `numpy`, `pyarrow`, `scikit-learn`, `joblib`, `mlflow`, `pydantic`, `pyyaml`, `pytest`, `ruff`.

## Documentos de Referencia

Antes de tocar código, consultar:
- [docs/constitucion.md](docs/constitucion.md) — Principios innegociables (v2.0).
- [docs/architecture.md](docs/architecture.md) — Estructura del proyecto y roadmap por fases.
- [docs/api_contract.md](docs/api_contract.md) — Contrato oficial de endpoints y respuestas JSON.
- `specs/NNN-*/spec.md` — Especificación activa aprobada (metodología SDD).
- [MEMORY.md](MEMORY.md) — Estado actual y decisiones tomadas.

## Convenciones

- Código, identificadores, comentarios, docstrings, logs y tests en **español**.
- Mantener las convenciones y patrones existentes.
- Evitar el uso de `Any`; preferir tipos específicos.
- Dependencias mínimas: instalar únicamente librerías usadas en la fase activa.

## Arquitectura

- `config/config.yaml` es la única fuente de configuración, validada con Pydantic en `src/mo_trading/config.py` y sobreescribible vía `MO_TRADING_CONFIG`.
- Interfaz única de ejecución vía CLI `uv run mo-trading <subcomando>`.
- Mantener separadas ingesta, validación, etiquetado, features, entrenamiento (y las capas futuras de inferencia, API y monitoreo).
- `features/` debe ser independiente de `labeling/` para garantizar paridad entre entrenamiento e inferencia.
- Reutilizar `training/model.py:construir_pipeline` como única factoría del modelo y `features/volatility.py:construir_features_volatilidad` como única fuente de features.
- Durante la exploración en notebook, los parámetros pueden quedar hardcodeados para iterar rápido. Al promover la lógica a `src/`, todo parámetro (horizonte, umbral, hiperparámetro) debe moverse a `config/config.yaml` antes de considerarse terminado.

## Reglas de Machine Learning

- **Cero data leakage:** las features deben ser estrictamente causales y el target debe utilizar únicamente información futura.
- **Splits temporales limpios:** prohibido `shuffle=True`; aplicar `gap >= horizonte_horas` en walk-forward y hold-out.
- **Puerta de aceptación:** si falla contra el baseline o los criterios de promoción, no guardar el artefacto del modelo ni registrarlo como válido; la run de MLflow conserva las métricas marcada como `rechazado`.

## Comandos

| Operación | Comando |
| --- | --- |
| Instalar / sincronizar | `uv sync` |
| Ver configuración activa | `uv run mo-trading info` |
| Tests completos | `uv run pytest -v` |
| Test específico | `uv run pytest tests/test_feature.py::test_features_no_usan_datos_futuros` |
| Lint | `uv run ruff check .` |
| Formato | `uv run ruff format --check .` |
| Ingesta | `uv run mo-trading ingest` |
| Entrenamiento | `uv run mo-trading train` |

## Restricciones

**Solicitar autorización antes de:**
- Añadir o quitar dependencias en `pyproject.toml`, o crear archivos y directorios nuevos.
- Modificar esquemas, formatos de datos, `config/config.yaml` o el contrato de la API.
- Cambiar features, target, horizonte, splits, baseline o criterios de aceptación.
- Ejecutar procesos que descarguen datos, sobrescriban datasets o generen modelos y registros de MLflow.
- Borrar o sobrescribir `data/`, `models/`, `mlflow.db` o `mlruns/`.

**Nunca:**
- Introducir data leakage o `shuffle` en splits temporales.
- Versionar artefactos generados (`data/`, `models/`, `mlflow.db`, `mlruns/`, `.env`).
- Dejar archivos de test vacíos en `tests/`.
- Retro-editar notebooks para "sincronizarlos" con `src/`: el notebook se conserva como registro histórico de exploración, pero deja de ser fuente de verdad una vez promovida la lógica.

## Flujo de Trabajo

### Desarrollo e Implementación
1. Leer `docs/constitucion.md` y `MEMORY.md` antes de tocar código.
2. Acordar el plan y esperar aprobación antes de implementar cambios no triviales.
3. Implementar la lógica validada en módulos reutilizables en `src/`, sin duplicarla en notebooks.
4. **Validación obligatoria después de cada paso o proceso:** ejecutar las pruebas automatizadas relevantes (`uv run pytest`) y `uv run ruff check` tras cada paso antes de avanzar al siguiente.

### Verificación y Cierre
1. Ejecutar `uv run pytest -v`.
2. Ejecutar `uv run ruff check .` y `uv run ruff format --check .`.
3. Revisar `git status --short`.
4. Actualizar `MEMORY.md` con el estado y las decisiones relevantes.

Al finalizar, informar archivos modificados, cambios realizados, verificaciones y resultados, necesidad de regenerar datos o modelos e impacto sobre métricas y artefactos.

## Memoria

- Al empezar, leer `MEMORY.md` para conocer el estado del proyecto y las decisiones tomadas.
- Al terminar una tarea, actualizarlo: estado actual, decisiones importantes (con su porqué) y deuda/errores a evitar.
- Mantenerlo breve (máximo ~50 líneas): resumir o eliminar lo que ya no aporte.
- Si algo se convierte en una regla permanente, proponer moverlo a `AGENTS.md` en lugar de dejarlo en `MEMORY.md`.
- No guardar nunca datos sensibles (claves, tokens, datos personales).
