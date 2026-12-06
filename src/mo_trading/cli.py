from __future__ import annotations

import argparse
from collections.abc import Sequence

import pandas as pd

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


def ejecutar_ingest(cfg: Config) -> int:
    """Ejecuta la ingesta incremental validada, imprime el resumen y retorna 0 o 1."""
    from mo_trading.data.ingest import ejecutar_ingesta_validada
    from mo_trading.data.validation import formatear_resumen_ingesta

    resultado = ejecutar_ingesta_validada(cfg)
    print(formatear_resumen_ingesta(resultado))
    return 0 if resultado.estado in {"aprobado", "sin_cambios"} else 1


def ejecutar_train(
    cfg: Config,
    *,
    omitir_ingesta: bool = False,
    referencia_utc: pd.Timestamp | None = None,
) -> int:
    """Ejecuta el pipeline de entrenamiento con ingesta validada o modo reproducible local."""
    from mo_trading.data.ingest import ejecutar_ingesta_validada
    from mo_trading.data.validation import (
        calcular_huella_dataset,
        formatear_resumen_ingesta,
        parsear_intervalo,
        validar_ohlcv,
    )
    from mo_trading.features.volatility import construir_features_volatilidad
    from mo_trading.labeling.volatility_target import construir_target_volatilidad
    from mo_trading.training.splits import hold_out_split
    from mo_trading.training.train import entrenar_y_registrar

    if omitir_ingesta:
        print("1. Validando datos crudos locales (--sin-ingesta)...")
        if not cfg.data.raw_path_abs.exists():
            print(f"No se encontró el archivo crudo local: {cfg.data.raw_path_abs}")
            return 1
        df_raw = pd.read_parquet(cfg.data.raw_path_abs)
        ref = referencia_utc if referencia_utc is not None else pd.Timestamp.now(tz="UTC")
        validacion = validar_ohlcv(
            df_raw,
            intervalo=parsear_intervalo(cfg.data.timeframe),
            max_gap_horas=cfg.data.max_gap_horas,
            referencia_utc=ref,
        )
        if not validacion.aprobado:
            print("Validación de datos crudos locales rechazada:")
            for err in validacion.errores:
                print(f"  - {err}")
            print("Se detiene el pipeline de entrenamiento.")
            return 1
        huella_raw = calcular_huella_dataset(df_raw)
        print(f"   Crudo local aprobado: {len(df_raw):,} velas | SHA-256={huella_raw}")
    else:
        print("1. Ejecutando ingesta validada...")
        resultado_ingesta = ejecutar_ingesta_validada(cfg)
        print(formatear_resumen_ingesta(resultado_ingesta))
        if resultado_ingesta.estado == "rechazado":
            print("Ingesta rechazada. Se detiene el pipeline de entrenamiento.")
            return 1
        df_raw = pd.read_parquet(cfg.data.raw_path_abs)
        huella_raw = resultado_ingesta.huella_sha256 or calcular_huella_dataset(df_raw)

    print("2. Construyendo features y target de forma independiente...")
    f, feats = construir_features_volatilidad(df_raw, cfg.features)
    df_target = construir_target_volatilidad(df_raw, horizonte=cfg.target.horizonte_horas)
    data = df_target[["std_futura"]].join(f).dropna()

    cfg.data.processed_path_abs.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(cfg.data.processed_path_abs)

    print("3. Hold-out con purga temporal...")
    dev, holdout = hold_out_split(
        data,
        cfg.training.holdout_frac,
        gap_horas=cfg.training.gap_holdout,
        horizonte_horas=cfg.target.horizonte_horas,
    )
    print(f"   dev={len(dev)}, holdout={len(holdout)}, gap={cfg.training.gap_holdout}h")

    print("4. Entrenando y registrando...")
    resultado = entrenar_y_registrar(dev, holdout, data, feats, cfg=cfg, huella_raw=huella_raw)

    if resultado is None:
        print("Modelo NO pasó la puerta de aceptación. No se actualizó producción.")
        return 0

    _modelo, meta = resultado
    promocion = meta.get("promocion", "aprobado")
    print(f"   Modelo guardado: {meta['nombre']} ({meta['version']}) | promocion={promocion}")
    return 0


def ejecutar_models_list(cfg: Config) -> int:
    """Lista las versiones aprobadas registradas identificando `@champion`."""
    from mo_trading.training.registry import listar_versiones_modelo

    versiones = listar_versiones_modelo(cfg)
    if not versiones:
        print(f"No hay versiones aprobadas registradas para '{cfg.training.modelo_nombre}'.")
        return 0

    print(
        f"Versiones aprobadas de '{cfg.training.modelo_nombre}' "
        f"(alias activo: @{cfg.training.alias_champion}):"
    )
    for item in versiones:
        marca = f"@{cfg.training.alias_champion}" if item.es_champion else "         "
        mae = f"{item.mae_holdout:.6f}" if item.mae_holdout is not None else "N/A"
        qlike = f"{item.qlike_holdout:.4f}" if item.qlike_holdout is not None else "N/A"
        art = item.version_artefacto or "N/A"
        prom = item.promocion or "-"
        print(
            f"  v{item.version:<3} [{marca}] | artefacto={art:<15} | "
            f"MAE_ho={mae} | QLIKE_ho={qlike} | promocion={prom}"
        )
    return 0


def ejecutar_models_promote(cfg: Config, version: str) -> int:
    """Promueve o revierte manualmente `@champion` hacia una versión aprobada."""
    from mo_trading.training.registry import promover_version_a_champion

    try:
        manifest = promover_version_a_champion(version, cfg)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error al promover versión {version}: {exc}")
        return 1

    sha_modelo = manifest["artefactos"]["modelo"]["sha256"]
    print(
        f"Promovido v{manifest['version_registro']} -> @{manifest['alias']} "
        f"({manifest['nombre']} {manifest['version']}) | SHA-256={sha_modelo}"
    )
    return 0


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
    train_parser = subparsers.add_parser(
        "train", help="Ejecuta el pipeline completo de entrenamiento."
    )
    train_parser.add_argument(
        "--sin-ingesta",
        action="store_true",
        default=False,
        help="Entrena sobre los datos crudos locales validados sin descargar datos en vivo.",
    )
    models_parser = subparsers.add_parser(
        "models", help="Gestiona versiones registradas y el bundle @champion."
    )
    models_sub = models_parser.add_subparsers(dest="accion_models", required=True)
    models_sub.add_parser("list", help="Lista versiones aprobadas e identifica @champion.")
    promote_parser = models_sub.add_parser(
        "promote", help="Promueve o revierte @champion hacia una versión aprobada."
    )
    promote_parser.add_argument(
        "--version",
        required=True,
        help="Número de versión en MLflow Registry (p. ej. 4).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal del CLI `mo-trading`."""
    parser = construir_parser()
    args = parser.parse_args(argv)
    cfg = cargar_config(args.config) if args.config else CONFIG

    if args.comando == "info":
        ejecutar_info(cfg)
        return 0
    if args.comando == "ingest":
        return ejecutar_ingest(cfg)
    if args.comando == "train":
        if args.sin_ingesta:
            return ejecutar_train(cfg, omitir_ingesta=True)
        return ejecutar_train(cfg)
    if args.comando == "models":
        if args.accion_models == "list":
            return ejecutar_models_list(cfg)
        if args.accion_models == "promote":
            return ejecutar_models_promote(cfg, args.version)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
