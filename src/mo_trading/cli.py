from __future__ import annotations

import argparse
from collections.abc import Sequence

from mo_trading import __version__
from mo_trading.config import CONFIG, Config, cargar_config


def ejecutar_info(cfg: Config) -> None:
    """Imprime un resumen de la configuración activa del proyecto."""
    print(f"mo-trading v{__version__}")
    print(f"  Exchange:      {cfg.data.exchange_id}")
    print(f"  Activo:        {cfg.data.symbol} ({cfg.data.timeframe})")
    print(f"  Horizonte:     {cfg.target.horizonte_horas}h")
    print(f"  Features:      {', '.join(cfg.features.nombres)}")
    print(f"  Raw path:      {cfg.data.raw_path_abs}")
    print(f"  Processed:     {cfg.data.processed_path_abs}")
    print(f"  Models dir:    {cfg.models_dir_abs}")
    print(f"  MLflow URI:    {cfg.mlflow.tracking_uri_abs}")


def ejecutar_ingest(cfg: Config) -> None:
    """Descarga velas OHLCV según la configuración activa y las guarda en raw_path."""
    from mo_trading.data.ingest import descargar_ohlcv

    print(
        f"Descargando {cfg.data.symbol} ({cfg.data.timeframe}) "
        f"desde {cfg.data.exchange_id} a partir de {cfg.data.desde}..."
    )
    df = descargar_ohlcv(
        exchange_id=cfg.data.exchange_id,
        symbol=cfg.data.symbol,
        timeframe=cfg.data.timeframe,
        desde=cfg.data.desde,
    )
    cfg.data.raw_path_abs.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cfg.data.raw_path_abs)
    print(f"Dataset raw guardado en {cfg.data.raw_path_abs} ({len(df):,} filas)")


def ejecutar_train(cfg: Config) -> None:
    """Ejecuta el pipeline completo: ingesta, target, features, splits y entrenamiento."""
    from mo_trading.data.ingest import descargar_ohlcv
    from mo_trading.features.volatility import construir_features_volatilidad
    from mo_trading.labeling.volatility_target import construir_target_volatilidad
    from mo_trading.training.splits import hold_out_split
    from mo_trading.training.train import entrenar_y_registrar

    print("1. Descargando datos...")
    df = descargar_ohlcv(
        exchange_id=cfg.data.exchange_id,
        symbol=cfg.data.symbol,
        timeframe=cfg.data.timeframe,
        desde=cfg.data.desde,
    )
    cfg.data.raw_path_abs.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cfg.data.raw_path_abs)

    print("2. Construyendo target y features...")
    df = construir_target_volatilidad(df, horizonte=cfg.target.horizonte_horas)
    f, feats = construir_features_volatilidad(df)
    data = df[["std_futura"]].join(f).dropna()

    cfg.data.processed_path_abs.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(cfg.data.processed_path_abs)

    print("3. Hold-out...")
    dev, holdout = hold_out_split(data, cfg.training.holdout_frac)
    print(f"   dev={len(dev)}, holdout={len(holdout)}")

    print("4. Entrenando y registrando...")
    resultado = entrenar_y_registrar(dev, holdout, data, feats)

    if resultado is None:
        print("Modelo NO pasó la puerta de aceptación. No se actualizó producción.")
        return

    _modelo, meta = resultado
    print(f"   Modelo guardado: {meta['version']}")


def construir_parser() -> argparse.ArgumentParser:
    """Construye el parser CLI de `mo-trading`."""
    parser = argparse.ArgumentParser(
        prog="mo-trading",
        description="CLI de mo_trading: predicción de volatilidad realizada (24h) para BTC/USDT.",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta opcional a un archivo YAML de configuración.",
    )
    subparsers = parser.add_subparsers(dest="comando", required=True)
    subparsers.add_parser("info", help="Muestra la configuración activa y rutas resueltas.")
    subparsers.add_parser("ingest", help="Descarga y guarda los datos OHLCV raw.")
    subparsers.add_parser("train", help="Ejecuta el pipeline completo de entrenamiento.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal del CLI `mo-trading`."""
    parser = construir_parser()
    args = parser.parse_args(argv)
    cfg = cargar_config(args.config) if args.config else CONFIG

    if args.comando == "info":
        ejecutar_info(cfg)
    elif args.comando == "ingest":
        ejecutar_ingest(cfg)
    elif args.comando == "train":
        ejecutar_train(cfg)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
