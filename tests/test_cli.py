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


def test_cli_train_calcula_features_y_target_de_forma_independiente(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-7: `ejecutar_train` pasa `df_raw` sin target/retorno_log a features y alinea por fecha."""
    from pathlib import Path

    import numpy as np

    from mo_trading.config import cargar_config
    from mo_trading.features import volatility as feat_mod
    from mo_trading.labeling import volatility_target as tgt_mod
    from mo_trading.training import train as train_mod

    ruta_base = Path(str(tmp_path))
    raw_path = ruta_base / "raw.parquet"
    processed_path = ruta_base / "processed.parquet"

    rng = np.random.default_rng(7)
    n = 800
    fechas = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    df_raw = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "close": close,
            "volume": rng.uniform(100, 1000, n),
        },
        index=fechas,
    )
    df_raw.to_parquet(raw_path)

    cfg = cargar_config()
    cfg = cfg.model_copy(
        update={
            "data": cfg.data.model_copy(
                update={"raw_path": raw_path, "processed_path": processed_path}
            )
        }
    )

    ok_ingesta = ResultadoIngesta(
        estado="sin_cambios",
        exchange_id="binance",
        symbol="BTC/USDT",
        timeframe="1h",
        desde="2018-01-01T00:00:00Z",
        total_velas=n,
        huella_sha256="sha256-ok",
    )
    monkeypatch.setattr(ingest_mod, "ejecutar_ingesta_validada", lambda _cfg: ok_ingesta)

    columnas_vistas_por_features: list[list[str]] = []
    orig_features = feat_mod.construir_features_volatilidad

    def _spy_features(df_in: pd.DataFrame, cfg_feat=None):  # type: ignore[no-untyped-def]
        columnas_vistas_por_features.append(list(df_in.columns))
        assert "retorno_log" not in df_in.columns
        assert "std_futura" not in df_in.columns
        assert cfg_feat == cfg.features
        return orig_features(df_in, cfg_feat)

    monkeypatch.setattr(feat_mod, "construir_features_volatilidad", _spy_features)

    horizonte_visto: list[int | None] = []
    orig_target = tgt_mod.construir_target_volatilidad

    def _spy_target(df_in: pd.DataFrame, horizonte: int | None = None) -> pd.DataFrame:
        horizonte_visto.append(horizonte)
        return orig_target(df_in, horizonte=horizonte)

    monkeypatch.setattr(tgt_mod, "construir_target_volatilidad", _spy_target)

    datos_entrenamiento: list[pd.DataFrame] = []

    def _fake_entrenar(_dev, _holdout, data_full, feats):  # type: ignore[no-untyped-def]
        datos_entrenamiento.append(data_full)
        assert feats == cfg.features.nombres
        return None

    monkeypatch.setattr(train_mod, "entrenar_y_registrar", _fake_entrenar)

    codigo = cli.ejecutar_train(cfg)

    assert codigo == 0
    assert len(columnas_vistas_por_features) == 1
    assert horizonte_visto == [cfg.target.horizonte_horas]
    assert processed_path.exists()
    assert len(datos_entrenamiento) == 1
    ds = datos_entrenamiento[0]
    assert list(ds.columns) == ["std_futura", *cfg.features.nombres]
    assert ds.notna().all().all()
    assert len(ds) == n - 720 - cfg.target.horizonte_horas
