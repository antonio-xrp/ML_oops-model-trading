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


def test_cli_despacha_train_sin_ingesta(monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-7: `mo-trading train --sin-ingesta` pasa `omitir_ingesta=True`."""
    llamadas: list[tuple[Config, bool]] = []

    def _fake_train(cfg: Config, *, omitir_ingesta: bool = False) -> int:
        llamadas.append((cfg, omitir_ingesta))
        return 0

    monkeypatch.setattr(cli, "ejecutar_train", _fake_train)
    codigo = cli.main(["train", "--sin-ingesta"])

    assert codigo == 0
    assert len(llamadas) == 1
    assert llamadas[0][1] is True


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

    datos_entrenamiento: list[tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str | None]] = []

    def _fake_entrenar(dev_in, ho_in, data_full, feats, cfg=None, *, huella_raw=None):  # type: ignore[no-untyped-def]
        datos_entrenamiento.append((dev_in, ho_in, data_full, huella_raw))
        assert feats == cfg.features.nombres
        return None

    monkeypatch.setattr(train_mod, "entrenar_y_registrar", _fake_entrenar)

    codigo = cli.ejecutar_train(cfg)

    assert codigo == 0
    assert len(columnas_vistas_por_features) == 1
    assert horizonte_visto == [cfg.target.horizonte_horas]
    assert processed_path.exists()
    assert len(datos_entrenamiento) == 1
    dev_out, ho_out, ds, huella_recibida = datos_entrenamiento[0]
    assert huella_recibida == "sha256-ok"
    assert isinstance(dev_out.index, pd.DatetimeIndex)
    assert dev_out.index[-1] + pd.Timedelta(hours=cfg.training.gap_holdout) <= ho_out.index[0]
    assert list(ds.columns) == ["std_futura", *cfg.features.nombres]
    assert ds.notna().all().all()
    assert len(ds) == n - 720 - cfg.target.horizonte_horas


def test_cli_train_sin_ingesta_valida_crudo_local_sin_descargar(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-7: `--sin-ingesta` valida el parquet local y no invoca la ingesta en vivo."""
    from pathlib import Path

    import numpy as np

    from mo_trading.config import cargar_config
    from mo_trading.training import train as train_mod

    ruta_base = Path(str(tmp_path))
    raw_path = ruta_base / "raw.parquet"
    processed_path = ruta_base / "processed.parquet"

    rng = np.random.default_rng(19)
    n = 850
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

    def _prohibido_ingesta(_cfg: Config) -> None:
        raise AssertionError("No debe invocarse la ingesta en vivo con --sin-ingesta.")

    monkeypatch.setattr(ingest_mod, "ejecutar_ingesta_validada", _prohibido_ingesta)

    huellas: list[str | None] = []

    def _fake_entrenar(dev_in, ho_in, _data, _feats, cfg=None, *, huella_raw=None):  # type: ignore[no-untyped-def]
        assert dev_in.index[-1] + pd.Timedelta(hours=cfg.training.gap_holdout) <= ho_in.index[0]
        huellas.append(huella_raw)
        return None

    monkeypatch.setattr(train_mod, "entrenar_y_registrar", _fake_entrenar)

    codigo = cli.ejecutar_train(
        cfg,
        omitir_ingesta=True,
        referencia_utc=fechas[-1] + pd.Timedelta(hours=2),
    )

    assert codigo == 0
    assert processed_path.exists()
    assert len(huellas) == 1
    assert isinstance(huellas[0], str) and len(huellas[0]) == 64


def test_cli_train_sin_ingesta_aborta_si_falta_o_es_invalido_el_crudo(
    tmp_path: object, capsys: pytest.CaptureFixture[str]
) -> None:
    """RF-7: `--sin-ingesta` retorna 1 si el crudo no existe o falla `validar_ohlcv`."""
    from pathlib import Path

    from mo_trading.config import cargar_config

    ruta_base = Path(str(tmp_path))
    raw_inexistente = ruta_base / "no_existe.parquet"
    cfg = cargar_config()
    cfg_faltante = cfg.model_copy(
        update={"data": cfg.data.model_copy(update={"raw_path": raw_inexistente})}
    )

    assert cli.ejecutar_train(cfg_faltante, omitir_ingesta=True) == 1
    assert "No se encontró" in capsys.readouterr().out

    # Archivo existente pero con precio <= 0 (inválido para validar_ohlcv).
    raw_corrupto = ruta_base / "corrupto.parquet"
    idx = pd.date_range("2024-01-01", periods=5, freq="1h", tz="UTC")
    pd.DataFrame(
        {
            "open": [10.0, -1.0, 10.0, 10.0, 10.0],
            "high": [11.0, 11.0, 11.0, 11.0, 11.0],
            "low": [9.0, -2.0, 9.0, 9.0, 9.0],
            "close": [10.0, -1.0, 10.0, 10.0, 10.0],
            "volume": [100.0] * 5,
        },
        index=idx,
    ).to_parquet(raw_corrupto)
    cfg_corrupto = cfg.model_copy(
        update={"data": cfg.data.model_copy(update={"raw_path": raw_corrupto})}
    )

    assert (
        cli.ejecutar_train(
            cfg_corrupto, omitir_ingesta=True, referencia_utc=idx[-1] + pd.Timedelta(hours=2)
        )
        == 1
    )
    salida = capsys.readouterr().out
    assert "rechazada" in salida.lower()


def test_cli_models_list_y_promote_e2e_sin_red(
    tmp_path: object, capsys: pytest.CaptureFixture[str]
) -> None:
    """RF-4: `models list` y `models promote --version N` gestionan @champion y errores."""
    from datetime import UTC, datetime
    from pathlib import Path

    import mlflow
    import numpy as np
    import yaml

    from mo_trading.config import DEFAULT_CONFIG_PATH, cargar_config
    from mo_trading.training import train as train_mod
    from mo_trading.training.splits import hold_out_split

    ruta_base = Path(str(tmp_path))
    tracking_uri = f"sqlite:///{ruta_base / 'mlflow_cli.db'}"
    exp_name = "test_cli_models"
    client = mlflow.tracking.MlflowClient(tracking_uri=tracking_uri)
    client.create_experiment(exp_name, artifact_location=(ruta_base / "mlruns").as_uri())

    datos_yaml = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    datos_yaml["models_dir"] = str(ruta_base / "models")
    datos_yaml["training"]["champion_dir"] = str(ruta_base / "models" / "champion")
    datos_yaml["training"]["n_splits_walkforward"] = 3
    datos_yaml["mlflow"]["tracking_uri"] = tracking_uri
    datos_yaml["mlflow"]["experiment_name"] = exp_name
    cfg_path = ruta_base / "config_cli.yaml"
    cfg_path.write_text(yaml.safe_dump(datos_yaml), encoding="utf-8")
    cfg = cargar_config(cfg_path)

    # Sin versiones registradas aún -> retorna 0 con mensaje informativo.
    assert cli.main(["--config", str(cfg_path), "models", "list"]) == 0
    assert "No hay versiones aprobadas" in capsys.readouterr().out

    # Entrenar una versión aprobada v1 (bootstrap @champion).
    rng = np.random.default_rng(77)
    n = 400
    idx = pd.date_range("2024-01-01T00:00:00Z", periods=n, freq="1h", tz="UTC")
    vol_1w = rng.uniform(0.003, 0.012, n)
    vol_1m = vol_1w * rng.uniform(0.9, 1.1, n)
    vol_1d = np.clip(vol_1w + rng.normal(0.0, 0.003, n), 0.001, 0.05)
    df = pd.DataFrame(
        {
            "std_futura": np.clip(0.85 * vol_1w + 0.15 * vol_1m, 0.001, 0.1),
            "vol_6h": vol_1d,
            "vol_1d": vol_1d,
            "vol_1w": vol_1w,
            "vol_1m": vol_1m,
            "vol_rel": rng.uniform(0.5, 2.0, n),
        },
        index=idx,
    )
    dev, holdout = hold_out_split(df, cfg.training.holdout_frac, cfg.training.gap_holdout)
    res = train_mod.entrenar_y_registrar(
        dev,
        holdout,
        df,
        cfg.features.nombres,
        cfg,
        referencia_utc=datetime(2026, 12, 6, 15, 0, 0, tzinfo=UTC),
    )
    assert res is not None

    assert cli.main(["--config", str(cfg_path), "models", "list"]) == 0
    salida_list = capsys.readouterr().out
    assert "v1" in salida_list
    assert "@champion" in salida_list

    assert cli.main(["--config", str(cfg_path), "models", "promote", "--version", "1"]) == 0
    assert "Promovido v1 -> @champion" in capsys.readouterr().out

    assert cli.main(["--config", str(cfg_path), "models", "promote", "--version", "999"]) == 1
    assert "Error al promover versión 999" in capsys.readouterr().out


def test_ci_workflow_valido_y_cubre_checks_requeridos() -> None:
    """RF-5: verifica sintaxis YAML y pasos obligatorios de `.github/workflows/ci.yml`."""
    import yaml

    from mo_trading.config import PROJECT_ROOT

    ci_path = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.is_file()
    ci = yaml.safe_load(ci_path.read_text(encoding="utf-8"))

    pasos = ci["jobs"]["calidad-y-pruebas"]["steps"]
    comandos = "\n".join(str(p.get("run", "")) for p in pasos)
    assert "uv sync --locked" in comandos
    assert "uv run ruff check ." in comandos
    assert "uv run ruff format --check ." in comandos
    assert "uv run pytest -q" in comandos
    assert "uv run mo-trading info" in comandos
