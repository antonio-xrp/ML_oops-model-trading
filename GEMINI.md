# mo_trading

MVP en Python para predecir la volatilidad realizada futura de BTC/USDT (velas 1h, horizonte 24h; estima magnitud, no dirección), con evolución hacia MLOps y API REST.

## Criterio y particularidades del repo
- Escribe código conciso, modular y tipado en español (DRY, sin boilerplate, código muerto ni abstracciones innecesarias; proporcional al problema), comentando solo el porqué cuando no sea obvio; si existe código previo, adapta tus cambios a su estilo.
- Ejecuta comandos vía `uv run` (`uv run mo-trading`, `uv run pytest`, `uv run ruff check .`).
- La configuración central vive en `config/config.yaml` (sobreescribible con `MO_TRADING_CONFIG`) y `features/` debe mantenerse desacoplado de `labeling/`.
- Al concluir cada tarea o bloque con cambios en archivos, sugiere un mensaje de commit conciso (estilo Conventional Commits en español) sin ejecutar `git commit` automáticamente.

## Seguridad y verificación
- Pide confirmación antes de cambiar dependencias (`pyproject.toml`), modificar `config/config.yaml` o `docs/api_contract.md`, descargar datos en vivo, o sobrescribir/borrar `data/`, `models/`, `mlflow.db` o `mlruns/`.
- Verifica afirmaciones, métricas y resultados contra salidas reales de comandos o archivos primarios en lugar de suponerlos.
