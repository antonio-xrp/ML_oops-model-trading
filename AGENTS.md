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

## Machine Learning Rules

- Evitar cualquier forma de **data leakage**: las features deben ser estrictamente causales y el target debe utilizar información futura.
- Respetar las dependencias y el orden de construcción entre target y features.
- Si la puerta de aceptación falla, no guardar el artefacto del modelo ni registrarlo como modelo válido; la run de MLflow puede conservar las métricas y quedar marcada como `rechazado`.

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

1. Leer `docs/constitution.md` y la spec activa (`specs/NNN-*/`) antes de tocar código.
2. Inspeccionar el código afectado antes de modificarlo.
3. Planificar los cambios que involucren target, features o validación temporal.
4. Mantener los cambios pequeños y enfocados.
5. Ejecutar los tests relevantes y verificar la configuración cuando corresponda.
6. Ejecutar Ruff sobre los archivos modificados.
7. Revisar `git status --short`.

Al finalizar, informar archivos modificados, cambios realizados, verificaciones y resultados, necesidad de regenerar datos o modelos e impacto sobre métricas y artefactos.

## Memoria

- Al empezar, lee `MEMORY.md` para conocer el estado del proyecto y las decisiones
  tomadas.
- Al terminar una tarea, actualízalo: estado actual, decisiones importantes (con su
  porqué) y errores a evitar.
- Mantenlo breve (máximo ~50 líneas): resume o elimina lo que ya no aporte.
- Si algo se convierte en una regla permanente, propón moverlo a `AGENTS.md` en lugar de
  dejarlo en la memoria.
- No guardes nunca datos sensibles (claves, tokens, datos personales).
