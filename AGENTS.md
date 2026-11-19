# AGENTS.md — mo_trading

## Project Context

Pipeline de machine learning para predecir la volatilidad futura de BTC/USDT mediante velas de 1h y un horizonte de 24h. Estima la magnitud del movimiento, no su dirección.

**Stack:** Python 3.13, uv, pandas, scikit-learn, MLflow 3, ccxt, Pydantic, PyYAML.

## Conventions

- Código, identificadores, comentarios, docstrings y tests en español.
- Mantener las convenciones y patrones existentes.
- Evitar el uso de `Any`; preferir tipos específicos.

## Architecture

- `config/config.yaml` es la única fuente de configuración. Validar cambios también en `src/mo_trading/config.py` (Pydantic).
- Mantener separadas ingesta, etiquetado, features y entrenamiento.
- Reutilizar `training/model.py:construir_pipeline` como única factoría del modelo.
- No duplicar lógica del pipeline en notebooks.
- Consultar el código existente antes de introducir nuevas abstracciones.

## Machine Learning Rules

- Evitar cualquier forma de **data leakage**: las features deben ser estrictamente causales y el target debe utilizar información futura.
- Respetar las dependencias y el orden de construcción entre target y features.
- Si la puerta de aceptación falla, no guardar el artefacto del modelo ni registrarlo como modelo válido; la run de MLflow puede conservar las métricas y quedar marcada como `rechazado`.
- No modificar horizonte, features, splits, baseline ni criterios de aceptación sin autorización.

## Commands

| Operación         | Comando                                                                    |
| ----------------- | -------------------------------------------------------------------------- |
| Instalar          | `uv sync`                                                                  |
| Tests             | `uv run pytest`                                                            |
| Test específico   | `uv run pytest tests/test_feature.py::test_features_no_usan_datos_futuros` |
| Lint              | `uv run ruff check .`                                                      |
| Formato           | `uv run ruff format --check .`                                             |
| Pipeline completo | `uv run python scripts/train_model.py`                                     |

## Restrictions

**Solicitar autorización antes de:**

- Añadir dependencias o crear archivos y directorios nuevos.
- Modificar esquemas, formatos de datos o configuración.
- Cambiar features, target, horizonte, splits, baseline o criterios de aceptación.
- Ejecutar procesos que descarguen datos, sobrescriban datasets o generen modelos y registros de MLflow.
- Borrar o sobrescribir `data/`, `models/`, `mlflow.db` o `mlruns/`.

**Nunca:**

- Introducir data leakage o shuffle en splits temporales.
- Versionar artefactos generados.
- Tratar los notebooks como fuente de verdad.

## Workflow

1. Inspeccionar el código afectado antes de modificarlo.
2. Planificar los cambios que involucren target, features o validación temporal.
3. Mantener los cambios pequeños y enfocados.
4. Ejecutar los tests relevantes y verificar la configuración cuando corresponda.
5. Ejecutar Ruff sobre los archivos modificados.
6. Revisar `git status --short`.

Al finalizar, informar:

- Archivos modificados.
- Cambios realizados.
- Verificaciones ejecutadas y resultados.
- Necesidad de regenerar datos o modelos.
- Impacto sobre métricas y artefactos.
