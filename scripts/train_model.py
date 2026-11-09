"""Uso: uv run python scripts/entrenar_modelo.py"""

from mo_trading.config import CONFIG
from mo_trading.data.ingest import descargar_ohlcv
from mo_trading.features.volatility import construir_features_volatilidad
from mo_trading.labeling.volatility_target import construir_target_volatilidad
from mo_trading.training.splits import hold_out_split
from mo_trading.training.train import entrenar_y_registrar


def main():
    print("1. Descargando datos...")
    df = descargar_ohlcv(
        symbol=CONFIG.data.symbol, timeframe=CONFIG.data.timeframe, desde=CONFIG.data.desde
    )
    CONFIG.data.raw_path_abs.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(CONFIG.data.raw_path_abs)

    print("2. Construyendo target y features...")
    df = construir_target_volatilidad(df, horizonte=CONFIG.target.horizonte_horas)
    f, feats = construir_features_volatilidad(df)
    data = df[["std_futura"]].join(f).dropna()
    CONFIG.data.processed_path_abs.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(CONFIG.data.processed_path_abs)

    print("3. Hold-out...")
    dev, holdout = hold_out_split(data, CONFIG.training.holdout_frac)
    print(f"   dev={len(dev)}, holdout={len(holdout)}")

    print("4. Entrenando y registrando...")
    resultado = entrenar_y_registrar(dev, holdout, data, feats)

    if resultado is None:
        print("Modelo NO pasó la puerta de aceptación. No se actualizó producción.")
        return

    modelo, meta = resultado
    print(f"   Modelo guardado: {meta['version']}")


if __name__ == "__main__":
    main()