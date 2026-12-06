# mo_trading

MVP de Machine Learning y ciclo MLOps para predecir la **volatilidad realizada futura (24h)** de **BTC/USDT** a partir de velas horarias (`1h`), orientado a ejecutarse en local mediante CLI, API REST y contenedor Docker.

> El modelo estima la **magnitud** esperada del movimiento, no su dirección.

## Stack MVP

- Python 3.13 + `uv`
- Datos y ML: `ccxt`, `pandas`, `numpy`, `pyarrow`, `scikit-learn`, `joblib`
- Tracking y configuración: `mlflow`, `pydantic`, `pyyaml`
- Calidad: `pytest`, `ruff`

## Inicio Rápido

```bash
# Instalar dependencias
uv sync

# Ver configuración activa y rutas resueltas
uv run mo-trading info

# Ejecutar pruebas automatizadas
uv run pytest -v

# Verificar linting y formato
uv run ruff check .
uv run ruff format --check .
```

## Comandos del CLI

| Comando | Descripción |
| --- | --- |
| `uv run mo-trading info` | Muestra configuración activa (exchange, activo, features y rutas). |
| `uv run mo-trading ingest` | Descarga velas OHLCV y guarda el dataset raw. |
| `uv run mo-trading train` | Ejecuta el pipeline completo de entrenamiento y registro en MLflow. |

Se puede indicar un archivo de configuración alternativo mediante `--config <ruta>` o la variable de entorno `MO_TRADING_CONFIG`.

## Documentación

- [Constitución del proyecto (v2.0)](docs/constitucion.md) — Principios innegociables de ML, calidad y MLOps.
- [Arquitectura y roadmap](docs/architecture.md) — Estructura de módulos, flujo de datos y fases 0–3.
- [Contrato de la API](docs/api_contract.md) — Especificación de endpoints y formato JSON de predicción.
