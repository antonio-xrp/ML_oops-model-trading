from __future__ import annotations

import pandas as pd
import pytest

from mo_trading import cli
from mo_trading.config import Config
from mo_trading.data import ingest as ingest_mod
from mo_trading.data.validation import EstadoIngesta, ResultadoIngesta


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

    def _fake_ingest(cfg: Config) -> int:
        llamado.append(cfg)
        return 0

    monkeypatch.setattr(cli, "ejecutar_ingest", _fake_ingest)
    codigo = cli.main(["ingest"])

    assert codigo == 0
    assert len(llamado) == 1
    assert llamado[0].data.symbol == "BTC/USDT"


def test_cli_despacha_subcomando_train(monkeypatch: pytest.MonkeyPatch) -> None:
    """El subcomando `train` debe invocar `ejecutar_train` con Config válida."""
    llamado: list[Config] = []

    def _fake_train(cfg: Config) -> int:
        llamado.append(cfg)
        return 0

    monkeypatch.setattr(cli, "ejecutar_train", _fake_train)
    codigo = cli.main(["train"])

    assert codigo == 0
    assert len(llamado) == 1
    assert llamado[0].data.exchange_id == "binance"


@pytest.mark.parametrize(
    ("estado", "codigo_esperado", "texto_esperado"),
    [
        ("aprobado", 0, "sha256-demo"),
        ("sin_cambios", 0, "sha256-demo"),
        ("rechazado", 1, "error bloqueante demo"),
    ],
)
def test_cli_ingest_codigos_salida_y_resumen(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    estado: EstadoIngesta,
    codigo_esperado: int,
    texto_esperado: str,
) -> None:
    """`mo-trading ingest` imprime el resumen observable y retorna 0 (ok) o 1 (rechazado)."""
    res = ResultadoIngesta(
        estado=estado,
        exchange_id="binance",
        symbol="BTC/USDT",
        timeframe="1h",
        desde="2018-01-01T00:00:00Z",
        total_velas=10 if estado != "rechazado" else 0,
        velas_nuevas=2 if estado == "aprobado" else 0,
        rango_inicio=pd.Timestamp("2026-01-10T01:00:00Z") if estado != "rechazado" else None,
        rango_fin=pd.Timestamp("2026-01-10T10:00:00Z") if estado != "rechazado" else None,
        huella_sha256="sha256-demo" if estado != "rechazado" else None,
        errores=("error bloqueante demo",) if estado == "rechazado" else (),
    )
    monkeypatch.setattr(ingest_mod, "ejecutar_ingesta_validada", lambda _cfg: res)

    codigo = cli.main(["ingest"])
    salida = capsys.readouterr().out

    assert codigo == codigo_esperado
    assert estado in salida
    assert texto_esperado in salida


def test_cli_train_aborta_si_ingesta_es_rechazada(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`mo-trading train` debe detenerse con código 1 sin construir target ni entrenar."""
    rechazo = ResultadoIngesta(
        estado="rechazado",
        exchange_id="binance",
        symbol="BTC/USDT",
        timeframe="1h",
        desde="2018-01-01T00:00:00Z",
        errores=("histórico corrupto",),
    )
    monkeypatch.setattr(ingest_mod, "ejecutar_ingesta_validada", lambda _cfg: rechazo)

    def _no_debe_ejecutarse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("No debe continuar tras una ingesta rechazada.")

    monkeypatch.setattr(
        "mo_trading.labeling.volatility_target.construir_target_volatilidad",
        _no_debe_ejecutarse,
    )

    codigo = cli.main(["train"])
    salida = capsys.readouterr().out

    assert codigo == 1
    assert "histórico corrupto" in salida
    assert "detiene el pipeline" in salida.lower()
