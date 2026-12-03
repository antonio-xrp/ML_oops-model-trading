from __future__ import annotations

import pandas as pd
import pytest

from mo_trading.data.validation import (
    HuecoTemporal,
    ResultadoValidacion,
    ResumenAdvertencias,
    combinar_historico_incremental,
    filtrar_velas_cerradas,
    parsear_intervalo,
    parsear_y_validar_desde,
    validar_estructura_y_dominio,
    validar_integridad_temporal,
    verificar_discrepancia_desde,
)

REFERENCIA_UTC = pd.Timestamp("2026-01-10T15:30:00Z")


def _construir_df_ohlcv(
    marcas: list[str],
    precio_base: float = 50000.0,
    volumen: float = 100.0,
    unidad_indice: str | None = None,
) -> pd.DataFrame:
    """Construye un DataFrame OHLCV sintético válido en UTC para pruebas."""
    indice = pd.DatetimeIndex([pd.Timestamp(m) for m in marcas], name="datetime")
    if unidad_indice is not None:
        indice = indice.as_unit(unidad_indice)
    filas = [
        {
            "open": precio_base + i,
            "high": precio_base + i + 50.0,
            "low": precio_base + i - 50.0,
            "close": precio_base + i + 10.0,
            "volume": volumen,
        }
        for i in range(len(marcas))
    ]
    return pd.DataFrame(filas, index=indice)


class TestModelosTipados:
    def test_hueco_temporal_calcula_duracion_en_horas(self) -> None:
        inicio = pd.Timestamp("2026-01-10T01:00:00Z")
        fin = pd.Timestamp("2026-01-10T04:00:00Z")
        hueco = HuecoTemporal(
            marca_anterior=inicio,
            marca_posterior=fin,
            duracion=fin - inicio,
        )

        assert hueco.duracion_horas == pytest.approx(3.0)

    def test_resumen_advertencias_y_resultado_por_defecto(self) -> None:
        resumen = ResumenAdvertencias()
        resultado = ResultadoValidacion(aprobado=True)

        assert resumen.total_huecos == 0
        assert resumen.total_nuevos_huecos_incrementales == 0
        assert resumen.tiene_advertencias is False
        assert resultado.aprobado is True
        assert resultado.errores == ()
        assert resultado.advertencias == resumen


class TestParsearIntervalo:
    @pytest.mark.parametrize(
        ("timeframe", "esperado"),
        [
            ("1h", pd.Timedelta(hours=1)),
            ("4h", pd.Timedelta(hours=4)),
            ("15m", pd.Timedelta(minutes=15)),
            ("1d", pd.Timedelta(days=1)),
        ],
    )
    def test_parsear_intervalo_valido(self, timeframe: str, esperado: pd.Timedelta) -> None:
        assert parsear_intervalo(timeframe) == esperado

    @pytest.mark.parametrize("timeframe_invalido", ["", "0h", "-1h", "1.5h", "abc", "1H", "1x"])
    def test_parsear_intervalo_invalido_lanza_error(self, timeframe_invalido: str) -> None:
        with pytest.raises(ValueError):
            parsear_intervalo(timeframe_invalido)


class TestParsearYValidarDesde:
    def test_desde_valido_iso_utc_con_z_y_offset_cero(self) -> None:
        intervalo = parsear_intervalo("1h")

        ts_z = parsear_y_validar_desde("2018-01-01T00:00:00Z", intervalo, REFERENCIA_UTC)
        ts_offset = parsear_y_validar_desde("2018-01-01T00:00:00+00:00", intervalo, REFERENCIA_UTC)

        assert ts_z == pd.Timestamp("2018-01-01T00:00:00Z")
        assert ts_z == ts_offset
        assert str(ts_z.tz) == "UTC"

    def test_desde_en_frontera_exacta_de_ultima_vela_cerrada_es_valido(self) -> None:
        intervalo = parsear_intervalo("1h")
        referencia_exacta = pd.Timestamp("2026-01-10T15:00:00Z")

        ts = parsear_y_validar_desde("2026-01-10T14:00:00Z", intervalo, referencia_exacta)

        assert ts == pd.Timestamp("2026-01-10T14:00:00Z")

    @pytest.mark.parametrize(
        "desde_invalido",
        [
            "",
            "no-es-una-fecha",
            "NaT",
            "2018-01-01T00:00:00",
            "2018-01-01T00:00:00-05:00",
            "2018-01-01T00:00:00+02:00",
        ],
    )
    def test_desde_formato_o_tz_invalido_lanza_error(self, desde_invalido: str) -> None:
        intervalo = parsear_intervalo("1h")

        with pytest.raises(ValueError):
            parsear_y_validar_desde(desde_invalido, intervalo, REFERENCIA_UTC)

    def test_desde_futuro_o_sin_vela_cerrada_lanza_error(self) -> None:
        intervalo = parsear_intervalo("1h")

        # 15:00 + 1h = 16:00 > 15:30 -> aún no hay vela cerrada desde esa marca
        with pytest.raises(ValueError, match="posterior"):
            parsear_y_validar_desde("2026-01-10T15:00:00Z", intervalo, REFERENCIA_UTC)

        with pytest.raises(ValueError, match="posterior"):
            parsear_y_validar_desde("2027-01-01T00:00:00Z", intervalo, REFERENCIA_UTC)


class TestFiltrarVelasCerradas:
    def test_descarta_vela_abierta_y_conserva_frontera_exacta(self) -> None:
        intervalo = parsear_intervalo("1h")
        referencia = pd.Timestamp("2026-01-10T15:00:00Z")
        df = _construir_df_ohlcv(
            [
                "2026-01-10T13:00:00Z",
                "2026-01-10T14:00:00Z",  # 14:00 + 1h == 15:00 -> cerrada (incluida)
                "2026-01-10T15:00:00Z",  # 15:00 + 1h == 16:00 > 15:00 -> abierta (excluida)
            ]
        )
        original_len = len(df)

        filtrado = filtrar_velas_cerradas(df, intervalo, referencia)

        assert len(df) == original_len
        assert list(filtrado.index) == [
            pd.Timestamp("2026-01-10T13:00:00Z"),
            pd.Timestamp("2026-01-10T14:00:00Z"),
        ]

    def test_dataframe_vacio_devuelve_copia_vacia(self) -> None:
        intervalo = parsear_intervalo("1h")
        vacio = pd.DataFrame(
            columns=["open", "high", "low", "close", "volume"],
            index=pd.DatetimeIndex([], tz="UTC", name="datetime"),
        )

        resultado = filtrar_velas_cerradas(vacio, intervalo, REFERENCIA_UTC)

        assert resultado.empty
        assert resultado is not vacio


class TestCombinarHistoricoIncremental:
    def test_agrega_solo_marcas_estrictamente_posteriores_sin_sobrescribir_historia(self) -> None:
        local = _construir_df_ohlcv(
            ["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"],
            precio_base=50000.0,
            unidad_indice="us",
        )
        lote_nuevo = _construir_df_ohlcv(
            [
                "2026-01-10T11:00:00Z",  # borde ya existente con precio distinto -> debe ignorarse
                "2026-01-10T12:00:00Z",
                "2026-01-10T13:00:00Z",
            ],
            precio_base=99000.0,
            unidad_indice="ms",
        )

        combinado, nuevas = combinar_historico_incremental(local, lote_nuevo)

        assert nuevas == 2
        assert len(combinado) == 4
        # El precio de la vela 11:00 del histórico local no se sobrescribe
        assert combinado.loc[pd.Timestamp("2026-01-10T11:00:00Z"), "open"] == pytest.approx(50001.0)
        assert combinado.loc[pd.Timestamp("2026-01-10T12:00:00Z"), "open"] == pytest.approx(99001.0)

    def test_no_deduplica_marcas_repetidas_dentro_del_lote_nuevo(self) -> None:
        local = _construir_df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])
        lote_con_duplicado = _construir_df_ohlcv(
            [
                "2026-01-10T12:00:00Z",
                "2026-01-10T12:00:00Z",  # duplicado interno -> debe preservarse para RF-3
            ]
        )

        combinado, nuevas = combinar_historico_incremental(local, lote_con_duplicado)

        assert nuevas == 2
        assert len(combinado) == 4
        assert int(combinado.index.duplicated().sum()) == 1

    def test_lote_sin_marcas_nuevas_devuelve_cero_y_copia_intacta(self) -> None:
        local = _construir_df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])
        lote_viejo = _construir_df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])

        combinado, nuevas = combinar_historico_incremental(local, lote_viejo)

        assert nuevas == 0
        assert combinado is not local
        pd.testing.assert_frame_equal(combinado, local)


class TestVerificarDiscrepanciaDesde:
    def test_sin_discrepancia_devuelve_none(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(["2018-01-01T00:00:00Z", "2018-01-01T01:00:00Z"])

        advertencia = verificar_discrepancia_desde(
            df, pd.Timestamp("2018-01-01T00:00:00Z"), intervalo
        )

        assert advertencia is None

    def test_inicio_local_posterior_a_desde_emite_advertencia(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(["2018-01-01T05:00:00Z", "2018-01-01T06:00:00Z"])

        advertencia = verificar_discrepancia_desde(
            df, pd.Timestamp("2018-01-01T00:00:00Z"), intervalo
        )

        assert advertencia is not None
        assert "2018-01-01" in advertencia
        assert "posterior" in advertencia

    def test_inicio_local_anterior_a_desde_emite_advertencia(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(["2017-12-31T20:00:00Z", "2017-12-31T21:00:00Z"])

        advertencia = verificar_discrepancia_desde(
            df, pd.Timestamp("2018-01-01T00:00:00Z"), intervalo
        )

        assert advertencia is not None
        assert "anterior" in advertencia


class TestValidarEstructuraYDominio:
    def test_dataset_valido_base_sin_errores(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])

        errores = validar_estructura_y_dominio(df)

        assert errores == []

    def test_dataset_vacio_es_rechazado(self) -> None:
        df = pd.DataFrame(
            columns=["open", "high", "low", "close", "volume"],
            index=pd.DatetimeIndex([], tz="UTC", name="datetime"),
        )

        errores = validar_estructura_y_dominio(df)

        assert len(errores) == 1
        assert "vacío" in errores[0].lower()

    def test_columna_faltante_es_rechazada(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"]).drop(columns=["volume"])

        errores = validar_estructura_y_dominio(df)

        assert any("faltan" in e.lower() and "volume" in e for e in errores)

    def test_columna_extra_inesperada_es_rechazada(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df["extra"] = 1.0

        errores = validar_estructura_y_dominio(df)

        assert any("adicional" in e.lower() and "extra" in e for e in errores)

    def test_indice_naive_y_no_utc_son_rechazados(self) -> None:
        df_naive = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df_naive.index = df_naive.index.tz_localize(None)

        df_ny = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df_ny.index = df_ny.index.tz_convert("America/New_York")

        errores_naive = validar_estructura_y_dominio(df_naive)
        errores_ny = validar_estructura_y_dominio(df_ny)

        assert any("zona horaria" in e.lower() for e in errores_naive)
        assert any("utc" in e.lower() for e in errores_ny)

    def test_columna_no_numerica_es_rechazada(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df["close"] = ["50010.0"]

        errores = validar_estructura_y_dominio(df)

        assert any("no numérico" in e.lower() and "close" in e for e in errores)

    @pytest.mark.parametrize("valor_malo", [float("nan"), float("inf"), float("-inf")])
    def test_nan_e_infinito_son_rechazados(self, valor_malo: float) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df.iloc[0, df.columns.get_loc("close")] = valor_malo

        errores = validar_estructura_y_dominio(df)

        assert len(errores) >= 1

    @pytest.mark.parametrize("columna", ["open", "high", "low", "close"])
    @pytest.mark.parametrize("precio_invalido", [0.0, -10.0])
    def test_precios_cero_o_negativos_son_rechazados(
        self, columna: str, precio_invalido: float
    ) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df.iloc[0, df.columns.get_loc(columna)] = precio_invalido

        errores = validar_estructura_y_dominio(df)

        assert any("menores o iguales a cero" in e.lower() for e in errores)

    @pytest.mark.parametrize(
        ("open_", "high", "low", "close"),
        [
            (100.0, 99.0, 90.0, 95.0),  # high < open
            (100.0, 105.0, 90.0, 110.0),  # high < close
            (100.0, 110.0, 105.0, 108.0),  # low > open
            (100.0, 110.0, 98.0, 95.0),  # low > close
            (100.0, 95.0, 105.0, 100.0),  # high < low
        ],
    )
    def test_inconsistencias_ohlc_son_rechazadas(
        self, open_: float, high: float, low: float, close: float
    ) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df.iloc[0] = [open_, high, low, close, 10.0]

        errores = validar_estructura_y_dominio(df)

        assert any("inconsistencia ohlc" in e.lower() for e in errores)

    def test_volumen_negativo_es_rechazado(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"], volumen=-0.01)

        errores = validar_estructura_y_dominio(df)

        assert any("volumen" in e.lower() and "negativo" in e.lower() for e in errores)

    def test_vela_rango_nulo_con_volumen_positivo_es_valida_sin_errores(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z"])
        df.iloc[0] = [50000.0, 50000.0, 50000.0, 50000.0, 12.5]

        errores = validar_estructura_y_dominio(df)

        assert errores == []

    def test_acumula_multiples_errores_simultaneos(self) -> None:
        df = _construir_df_ohlcv(["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z"])
        df.iloc[0, df.columns.get_loc("open")] = -5.0
        df.iloc[0, df.columns.get_loc("volume")] = -1.0
        df.iloc[1, df.columns.get_loc("close")] = float("nan")
        df["sobrante"] = 42.0

        errores = validar_estructura_y_dominio(df)

        texto = " | ".join(errores).lower()
        assert "adicional" in texto
        assert "nulos" in texto
        assert "menores o iguales a cero" in texto
        assert "volumen" in texto
        assert len(errores) >= 4


class TestValidarIntegridadTemporal:
    def test_serie_temporal_valida_en_unidades_us_ms_ns_sin_errores(self) -> None:
        intervalo = parsear_intervalo("1h")
        for unidad in ("ms", "us", "ns"):
            df = _construir_df_ohlcv(
                ["2026-01-10T13:00:00Z", "2026-01-10T14:00:00Z"],
                unidad_indice=unidad,
            )
            assert validar_integridad_temporal(df, intervalo, REFERENCIA_UTC) == []

    def test_frontera_exacta_de_cierre_es_aprobada(self) -> None:
        intervalo = parsear_intervalo("1h")
        referencia = pd.Timestamp("2026-01-10T15:00:00Z")
        df = _construir_df_ohlcv(["2026-01-10T14:00:00Z"])

        assert validar_integridad_temporal(df, intervalo, referencia) == []

    def test_timestamps_duplicados_son_rechazados(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(
            ["2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z", "2026-01-10T11:00:00Z"]
        )

        errores = validar_integridad_temporal(df, intervalo, REFERENCIA_UTC)

        assert any("duplicad" in e.lower() for e in errores)

    def test_timestamps_desordenados_son_rechazados(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(["2026-01-10T12:00:00Z", "2026-01-10T11:00:00Z"])

        errores = validar_integridad_temporal(df, intervalo, REFERENCIA_UTC)

        assert any("orden cronológico" in e.lower() for e in errores)

    @pytest.mark.parametrize(
        "marca_desalineada",
        [
            "2026-01-10T12:30:00Z",
            "2026-01-10T12:00:01Z",
            "2026-01-10T12:00:00.500Z",
        ],
    )
    def test_timestamps_desalineados_o_subhorarios_son_rechazados(
        self, marca_desalineada: str
    ) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(["2026-01-10T12:00:00Z", marca_desalineada])

        errores = validar_integridad_temporal(df, intervalo, REFERENCIA_UTC)

        assert any("desalinead" in e.lower() for e in errores)

    def test_vela_abierta_o_futura_es_rechazada_como_defensa_en_profundidad(self) -> None:
        intervalo = parsear_intervalo("1h")
        df_abierta = _construir_df_ohlcv(["2026-01-10T14:00:00Z", "2026-01-10T15:00:00Z"])
        df_futura = _construir_df_ohlcv(["2026-01-10T14:00:00Z", "2026-01-10T18:00:00Z"])

        errores_abierta = validar_integridad_temporal(df_abierta, intervalo, REFERENCIA_UTC)
        errores_futura = validar_integridad_temporal(df_futura, intervalo, REFERENCIA_UTC)

        assert any("abiertas o futuras" in e.lower() for e in errores_abierta)
        assert any("abiertas o futuras" in e.lower() for e in errores_futura)

    def test_acumula_multiples_errores_temporales_simultaneos(self) -> None:
        intervalo = parsear_intervalo("1h")
        df = _construir_df_ohlcv(
            [
                "2026-01-10T12:00:00Z",
                "2026-01-10T11:30:00Z",  # desordenado + desalineado
                "2026-01-10T11:30:00Z",  # duplicado + desalineado
                "2026-01-10T16:00:00Z",  # futura
            ]
        )

        errores = validar_integridad_temporal(df, intervalo, REFERENCIA_UTC)

        texto = " | ".join(errores).lower()
        assert "duplicad" in texto
        assert "orden cronológico" in texto
        assert "desalinead" in texto
        assert "abiertas o futuras" in texto
        assert len(errores) == 4
