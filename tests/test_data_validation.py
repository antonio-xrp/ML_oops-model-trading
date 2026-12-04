from __future__ import annotations

import pandas as pd
import pytest

from mo_trading.data.validation import (
    HuecoTemporal,
    ResultadoIngesta,
    ResumenAdvertencias,
    calcular_huella_dataset,
    combinar_historico_incremental,
    detectar_anomalias_mercado,
    filtrar_velas_cerradas,
    formatear_resumen_ingesta,
    parsear_intervalo,
    parsear_y_validar_desde,
    validar_ohlcv,
)

REF_UTC = pd.Timestamp("2026-01-10T15:30:00Z")
H1 = parsear_intervalo("1h")


def _df_ohlcv(
    marcas: list[str],
    precio: float = 50000.0,
    volumen: float = 100.0,
    unidad: str | None = None,
) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp(m) for m in marcas], name="datetime")
    if unidad is not None:
        idx = idx.as_unit(unidad)
    filas = [
        {
            "open": precio + i,
            "high": precio + i + 50.0,
            "low": precio + i - 50.0,
            "close": precio + i + 10.0,
            "volume": volumen,
        }
        for i in range(len(marcas))
    ]
    return pd.DataFrame(filas, index=idx)


@pytest.mark.parametrize(
    ("tf", "esperado"),
    [
        ("1h", pd.Timedelta(hours=1)),
        ("15m", pd.Timedelta(minutes=15)),
        ("1d", pd.Timedelta(days=1)),
    ],
)
def test_parsear_intervalo_valido(tf: str, esperado: pd.Timedelta) -> None:
    assert parsear_intervalo(tf) == esperado


@pytest.mark.parametrize("tf", ["", "0h", "-1h", "1.5h", "1H", "abc"])
def test_parsear_intervalo_invalido(tf: str) -> None:
    with pytest.raises(ValueError):
        parsear_intervalo(tf)


def test_parsear_y_validar_desde_frontera_y_errores() -> None:
    assert parsear_y_validar_desde(
        "2026-01-10T14:00:00Z", H1, pd.Timestamp("2026-01-10T15:00:00Z")
    ) == pd.Timestamp("2026-01-10T14:00:00Z")

    for invalido in ("", "no-fecha", "2026-01-10T10:00:00", "2026-01-10T10:00:00-05:00"):
        with pytest.raises(ValueError):
            parsear_y_validar_desde(invalido, H1, REF_UTC)

    with pytest.raises(ValueError, match="posterior"):
        parsear_y_validar_desde("2026-01-10T15:00:00Z", H1, REF_UTC)


def test_filtrar_velas_cerradas_y_combinacion_incremental() -> None:
    ref = pd.Timestamp("2026-01-10T15:00:00Z")
    df = _df_ohlcv(["2026-01-10T13:00:00Z", "2026-01-10T14:00:00Z", "2026-01-10T15:00:00Z"])
    cerradas = filtrar_velas_cerradas(df, H1, ref)
    assert list(cerradas.index) == [
        pd.Timestamp("2026-01-10T13:00:00Z"),
        pd.Timestamp("2026-01-10T14:00:00Z"),
    ]

    local = _df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"], precio=50000.0, unidad="us")
    lote = _df_ohlcv(
        ["2026-01-10T11:00:00Z", "2026-01-10T12:00:00Z", "2026-01-10T12:00:00Z"],
        precio=99000.0,
        unidad="ms",
    )
    combinado, nuevas = combinar_historico_incremental(local, lote)
    assert nuevas == 2
    assert combinado.loc[pd.Timestamp("2026-01-10T11:00:00Z"), "open"] == pytest.approx(50001.0)
    assert int(combinado.index.duplicated().sum()) == 1  # No deduplica duplicados del lote nuevo


@pytest.mark.parametrize(
    ("mutacion", "patron"),
    [
        ("vacio", "vacío"),
        ("falta_col", "faltan"),
        ("extra_col", "adicionales"),
        ("naive_tz", "utc"),
        ("otra_tz", "utc"),
        ("no_numerica", "no numérico"),
        ("nan", "nulos"),
        ("inf", "infinitos"),
        ("precio_cero", "menores o iguales a cero"),
        ("precio_neg", "menores o iguales a cero"),
        ("ohlc_high", "inconsistencia ohlc"),
        ("ohlc_low", "inconsistencia ohlc"),
        ("vol_neg", "volumen negativo"),
        ("duplicado", "duplicadas"),
        ("desordenado", "orden cronológico"),
        ("desalineado", "desalineadas"),
        ("abierta", "abiertas o futuras"),
    ],
)
def test_validar_ohlcv_reglas_bloqueantes(mutacion: str, patron: str) -> None:
    df = _df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])
    if mutacion == "vacio":
        df = df.iloc[0:0]
    elif mutacion == "falta_col":
        df = df.drop(columns=["volume"])
    elif mutacion == "extra_col":
        df["extra"] = 1.0
    elif mutacion == "naive_tz":
        df.index = df.index.tz_localize(None)
    elif mutacion == "otra_tz":
        df.index = df.index.tz_convert("America/New_York")
    elif mutacion == "no_numerica":
        df["close"] = ["50000", "50001"]
    elif mutacion == "nan":
        df.iloc[0, df.columns.get_loc("close")] = float("nan")
    elif mutacion == "inf":
        df.iloc[0, df.columns.get_loc("high")] = float("inf")
    elif mutacion == "precio_cero":
        df.iloc[0, df.columns.get_loc("open")] = 0.0
    elif mutacion == "precio_neg":
        df.iloc[0, df.columns.get_loc("low")] = -1.0
    elif mutacion == "ohlc_high":
        df.iloc[0] = [100.0, 99.0, 90.0, 95.0, 10.0]
    elif mutacion == "ohlc_low":
        df.iloc[0] = [100.0, 110.0, 105.0, 108.0, 10.0]
    elif mutacion == "vol_neg":
        df.iloc[0, df.columns.get_loc("volume")] = -0.1
    elif mutacion == "duplicado":
        df = _df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T10:00:00Z"])
    elif mutacion == "desordenado":
        df = _df_ohlcv(["2026-01-10T12:00:00Z", "2026-01-10T11:00:00Z"])
    elif mutacion == "desalineado":
        df = _df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T10:30:00Z"])
    elif mutacion == "abierta":
        df = _df_ohlcv(["2026-01-10T14:00:00Z", "2026-01-10T15:00:00Z"])

    res = validar_ohlcv(df, H1, max_gap_horas=1, referencia_utc=REF_UTC)
    assert res.aprobado is False
    assert any(patron in e.lower() for e in res.errores)


def test_validar_ohlcv_acumula_errores_y_acepta_rango_nulo_y_una_vela() -> None:
    # Acumulación simultánea de RF-4 y RF-5
    df_malo = _df_ohlcv(["2026-01-10T11:00:00Z", "2026-01-10T10:30:00Z", "2026-01-10T15:00:00Z"])
    df_malo.iloc[0, df_malo.columns.get_loc("open")] = -5.0
    df_malo.iloc[0, df_malo.columns.get_loc("volume")] = -1.0
    res_malo = validar_ohlcv(df_malo, H1, max_gap_horas=1, referencia_utc=REF_UTC)
    assert not res_malo.aprobado
    assert len(res_malo.errores) >= 5

    # 1 vela con rango nulo y volume > 0 -> aprobada sin advertencias ni mutación
    df_uno = _df_ohlcv(["2026-01-10T14:00:00Z"])
    df_uno.iloc[0] = [50000.0, 50000.0, 50000.0, 50000.0, 5.0]
    copia = df_uno.copy(deep=True)
    res_uno = validar_ohlcv(df_uno, H1, max_gap_horas=1, referencia_utc=REF_UTC)
    assert res_uno.aprobado is True
    assert res_uno.advertencias.total_huecos == 0
    assert res_uno.advertencias.tiene_advertencias is False
    pd.testing.assert_frame_equal(df_uno, copia)


def test_anomalias_huecos_volumen_cero_tramo_incremental_y_desde() -> None:
    df = _df_ohlcv(
        [
            "2026-01-10T01:00:00Z",
            "2026-01-10T04:00:00Z",  # hueco previo de 3h
            "2026-01-10T05:00:00Z",  # corte incremental
            "2026-01-10T09:00:00Z",  # hueco nuevo de 4h en la unión
        ]
    )
    df.iloc[0, df.columns.get_loc("volume")] = 0.0  # previo
    df.iloc[3, df.columns.get_loc("volume")] = 0.0  # nuevo incremental

    res = validar_ohlcv(
        df,
        H1,
        max_gap_horas=1,
        referencia_utc=REF_UTC,
        marca_corte_incremental=pd.Timestamp("2026-01-10T05:00:00Z"),
        desde_utc=pd.Timestamp("2026-01-10T00:00:00Z"),
    )
    adv = res.advertencias
    assert res.aprobado is True
    assert adv.total_huecos == 2
    assert adv.duracion_max_hueco == pd.Timedelta(hours=4)
    assert adv.velas_volumen_cero == 2
    assert adv.total_nuevos_huecos_incrementales == 1
    assert adv.nuevos_huecos_incrementales[0].duracion_horas == pytest.approx(4.0)
    assert adv.nuevas_velas_volumen_cero_incrementales == 1
    assert adv.discrepancia_desde is not None

    # Cambiar max_gap_horas altera detección sin tocar código
    adv_umbral = detectar_anomalias_mercado(df, max_gap_horas=4)
    assert adv_umbral.total_huecos == 0


def test_huella_deterministica_entre_unidades_y_sensibilidad() -> None:
    marcas = ["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"]
    df_us = _df_ohlcv(marcas, unidad="us")
    df_ns = _df_ohlcv(marcas, unidad="ns")[["volume", "close", "low", "high", "open"]]
    h_us = calcular_huella_dataset(df_us)
    h_ns = calcular_huella_dataset(df_ns)
    assert h_us == h_ns

    df_mod = df_us.copy()
    df_mod.iloc[0, df_mod.columns.get_loc("close")] += 0.01
    assert calcular_huella_dataset(df_mod) != h_us


def test_formatear_resumen_ingesta_en_los_tres_estados() -> None:
    hueco = HuecoTemporal(
        pd.Timestamp("2026-01-10T01:00:00Z"),
        pd.Timestamp("2026-01-10T04:00:00Z"),
        pd.Timedelta(hours=3),
    )
    adv = ResumenAdvertencias(
        huecos=(hueco,),
        duracion_max_hueco=pd.Timedelta(hours=3),
        velas_volumen_cero=1,
        discrepancia_desde="Inicio local distinto a desde",
    )
    aprobado = formatear_resumen_ingesta(
        ResultadoIngesta(
            estado="aprobado",
            exchange_id="binance",
            symbol="BTC/USDT",
            timeframe="1h",
            desde="2018-01-01T00:00:00Z",
            total_velas=10,
            velas_nuevas=2,
            rango_inicio=pd.Timestamp("2026-01-10T01:00:00Z"),
            rango_fin=pd.Timestamp("2026-01-10T10:00:00Z"),
            huella_sha256="abc123",
            advertencias=adv,
        )
    )
    assert "aprobado" in aprobado and "abc123" in aprobado and "huecos=1" in aprobado
    assert "Inicio local distinto" in aprobado

    sin_cambios = formatear_resumen_ingesta(
        ResultadoIngesta(
            estado="sin_cambios",
            exchange_id="binance",
            symbol="BTC/USDT",
            timeframe="1h",
            desde="2018-01-01T00:00:00Z",
            total_velas=10,
            velas_nuevas=0,
            huella_sha256="abc123",
        )
    )
    assert "sin_cambios" in sin_cambios and "abc123" in sin_cambios

    rechazado = formatear_resumen_ingesta(
        ResultadoIngesta(
            estado="rechazado",
            exchange_id="binance",
            symbol="BTC/USDT",
            timeframe="1h",
            desde="2018-01-01T00:00:00Z",
            errores=("Error 1", "Error 2"),
        )
    )
    assert "rechazado" in rechazado and "Error 1" in rechazado and "Error 2" in rechazado
    assert "SHA-256" not in rechazado
