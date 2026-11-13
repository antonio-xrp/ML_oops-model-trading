from __future__ import annotations

import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score

from mo_trading.config import CONFIG
from mo_trading.training.model import construir_pipeline
from mo_trading.training.splits import walk_forward_splits


def walk_forward_evaluacion(dev: pd.DataFrame, feats: list[str]) -> dict:
    """Corre walk-forward, compara contra el baseline naive, y evalúa la puerta de aceptación."""
    
    X, y = dev[feats], dev["std_futura"]
    
    resultados = []

    for k, (train_idx, test_idx) in enumerate(
        walk_forward_splits(
            X, CONFIG.training.n_splits_walkforward, CONFIG.training.gap_walkforward
        )
    ):
        modelo = construir_pipeline()
        modelo.fit(X.iloc[train_idx], y.iloc[train_idx])
        pred = modelo.predict(X.iloc[test_idx])

        y_te = y.iloc[test_idx]
        
        baseline_te = dev["vol_1d"].iloc[test_idx]

        resultados.append(
            {
                "ventana": k + 1,
                "MAE": mean_absolute_error(y_te, pred),
                "MAE_baseline": mean_absolute_error(y_te, baseline_te),
                "R2": r2_score(y_te, pred),
            }
        )

    df_res = pd.DataFrame(resultados)
    frac_ganadas = (df_res["MAE"] < df_res["MAE_baseline"]).mean()
    aprobado = frac_ganadas >= CONFIG.training.min_ventanas_positivas_frac

    return {
        "detalle": df_res,
        "frac_ventanas_ganadas": frac_ganadas,
        "aprobado": aprobado,
    }
