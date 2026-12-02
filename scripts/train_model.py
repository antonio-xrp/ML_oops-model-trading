"""Script de compatibilidad para ejecutar el entrenamiento.

Uso recomendado: uv run mo-trading train
Uso alternativo: uv run python scripts/train_model.py
"""

from __future__ import annotations

from mo_trading.cli import ejecutar_train
from mo_trading.config import CONFIG


def main() -> None:
    ejecutar_train(CONFIG)


if __name__ == "__main__":
    main()
