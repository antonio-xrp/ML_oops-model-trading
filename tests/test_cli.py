from __future__ import annotations

import pytest

from mo_trading import cli
from mo_trading.config import Config


def test_cli_info_muestra_configuracion_activa(capsys: pytest.CaptureFixture[str]) -> None:
    """`mo-trading info` debe salir con código 0 e imprimir exchange y activo."""
    codigo = cli.main(["info"])
    salida = capsys.readouterr().out

    assert codigo == 0
    assert "binance" in salida
    assert "BTC/USDT" in salida
    assert "24h" in salida


def test_cli_help_termina_limpiamente() -> None:
    """`mo-trading --help` debe mostrar ayuda y salir con SystemExit(0)."""
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--help"])
    assert exc_info.value.code == 0


def test_cli_despacha_subcomando_ingest(monkeypatch: pytest.MonkeyPatch) -> None:
    """El subcomando `ingest` debe invocar `ejecutar_ingest` con Config válida."""
    llamado: list[Config] = []

    def _fake_ingest(cfg: Config) -> None:
        llamado.append(cfg)

    monkeypatch.setattr(cli, "ejecutar_ingest", _fake_ingest)
    codigo = cli.main(["ingest"])

    assert codigo == 0
    assert len(llamado) == 1
    assert llamado[0].data.symbol == "BTC/USDT"


def test_cli_despacha_subcomando_train(monkeypatch: pytest.MonkeyPatch) -> None:
    """El subcomando `train` debe invocar `ejecutar_train` con Config válida."""
    llamado: list[Config] = []

    def _fake_train(cfg: Config) -> None:
        llamado.append(cfg)

    monkeypatch.setattr(cli, "ejecutar_train", _fake_train)
    codigo = cli.main(["train"])

    assert codigo == 0
    assert len(llamado) == 1
    assert llamado[0].data.exchange_id == "binance"
