from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from mo_trading.config import CONFIG
from mo_trading.training.model import ModeloVolatilidad, construir_pipeline


def _datos_sinteticos(n: int = 300, semilla: int = 42) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(semilla)
    vol_1d = rng.uniform(0.002, 0.015, n)
    vol_1w = vol_1d * rng.uniform(0.8, 1.2, n)
    X = pd.DataFrame({"vol_1d": vol_1d, "vol_1w": vol_1w})
    ruido = rng.normal(0.0, 0.25, n)
    y = pd.Series(np.exp(np.log(0.6 * vol_1d + 0.4 * vol_1w) + ruido), name="std_futura")
    return X, y


def test_construir_pipeline_usa_configuracion_activa_y_overrides() -> None:
    """RF-7: el pipeline lee defaults de CONFIG y respeta overrides explícitos."""
    modelo = construir_pipeline()
    assert isinstance(modelo, ModeloVolatilidad)
    assert modelo.alpha == CONFIG.training.ridge_alpha
    assert modelo.target_transform == CONFIG.training.target_transform
    assert modelo.min_prediccion == CONFIG.training.min_prediccion

    custom = construir_pipeline(alpha=5.0, target_transform="log_smearing", min_prediccion=1e-5)
    assert custom.alpha == 5.0
    assert custom.target_transform == "log_smearing"
    assert custom.min_prediccion == 1e-5


@pytest.mark.parametrize("transform", ["none", "log", "log_smearing"])
def test_modelo_produce_predicciones_finitas_y_estrictamente_positivas(
    transform: str,
) -> None:
    """RF-4: todas las variantes soportadas producen predicciones finitas y > 0."""
    X, y = _datos_sinteticos()
    modelo = construir_pipeline(target_transform=transform)  # type: ignore[arg-type]
    modelo.fit(X, y)
    pred = modelo.predict(X)

    assert pred.shape == (len(X),)
    assert np.all(np.isfinite(pred))
    assert np.all(pred > 0.0)


def test_log_smearing_corrige_sesgo_de_retransformacion() -> None:
    """RF-4: `log_smearing` ajusta factor > 1 con residuos no nulos y corrige sesgo hacia abajo."""
    X, y = _datos_sinteticos()
    m_log = construir_pipeline(target_transform="log").fit(X, y)
    m_smear = construir_pipeline(target_transform="log_smearing").fit(X, y)

    assert m_log.factor_correccion_ == pytest.approx(1.0)
    assert m_smear.factor_correccion_ > 1.0
    assert m_smear.predict(X).mean() > m_log.predict(X).mean()


def test_modelo_lineal_garantiza_positividad_ante_extrapolacion_negativa() -> None:
    """Caso límite: incluso si la extrapolación lineal es <= 0, se aplica `min_prediccion > 0`."""
    X_tr = pd.DataFrame({"vol_1d": [1.0, 2.0, 3.0, 4.0]})
    y_tr = pd.Series([0.001, 0.002, 0.003, 0.004])
    modelo = construir_pipeline(alpha=0.01, target_transform="none", min_prediccion=1e-6).fit(
        X_tr, y_tr
    )

    pred_extrema = modelo.predict(pd.DataFrame({"vol_1d": [-100.0]}))
    assert pred_extrema[0] == pytest.approx(1e-6)
    assert pred_extrema[0] > 0.0


def test_modelo_rechaza_parametros_o_targets_invalidos() -> None:
    X, y = _datos_sinteticos(50)
    y_con_cero = y.copy()
    y_con_cero.iloc[0] = 0.0

    with pytest.raises(ValueError, match="target > 0"):
        construir_pipeline(target_transform="log").fit(X, y_con_cero)
    with pytest.raises(ValueError, match="finito"):
        y_nan = y.copy()
        y_nan.iloc[0] = np.nan
        construir_pipeline().fit(X, y_nan)
    with pytest.raises(ValueError, match="alpha"):
        ModeloVolatilidad(alpha=0.0).fit(X, y)
    with pytest.raises(ValueError, match="min_prediccion"):
        ModeloVolatilidad(min_prediccion=0.0).fit(X, y)


def test_modelo_serializable_con_joblib(tmp_path: Path) -> None:
    """El estimador debe sobrevivir a joblib.dump/load con predicciones idénticas."""
    X, y = _datos_sinteticos()
    modelo = construir_pipeline(target_transform="none").fit(X, y)
    pred_antes = modelo.predict(X.iloc[:10])

    ruta = tmp_path / "modelo.pkl"
    joblib.dump(modelo, ruta)
    cargado = joblib.load(ruta)
    pred_despues = cargado.predict(X.iloc[:10])

    np.testing.assert_allclose(pred_antes, pred_despues, rtol=0.0, atol=1e-15)
