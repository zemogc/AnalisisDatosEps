import numpy as np
import pandas as pd
import pytest

from eps_analytics.dominio import pronostico as fc


def serie_sintetica(meses: int = 36, ruido: float = 0.0, seed: int = 0) -> pd.Series:
    """Tendencia +1 %/mes y pico de +40 % en abril, en escala multiplicativa."""
    fechas = pd.date_range("2022-01-01", periods=meses, freq="MS")
    t = np.arange(meses)
    estacional = np.where(fechas.month == 4, np.log(1.4), 0.0)
    log_y = np.log(1000) + 0.01 * t + estacional
    log_y += np.random.default_rng(seed).normal(0, ruido, meses)
    return pd.Series(np.exp(log_y), index=fechas)


def mensual_desde(consultas: pd.Series, costo_promedio: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"Consultas": consultas, "Costo_Total": consultas * costo_promedio})


def test_recupera_tendencia_y_estacionalidad_exactas():
    serie = serie_sintetica(36)
    pron = fc.pronosticar_consultas(serie, horizonte=12)
    esperado = serie_sintetica(48).iloc[-12:].to_numpy()
    np.testing.assert_allclose(pron.tabla["Pronostico"].to_numpy(), esperado, rtol=1e-6)
    pd.testing.assert_series_equal(pron.ajuste, serie, check_names=False, rtol=1e-6)


def test_intervalos_contienen_pronostico_y_crecen_con_horizonte():
    pron = fc.pronosticar_consultas(serie_sintetica(36, ruido=0.05), horizonte=24)
    t = pron.tabla
    assert (t["Limite_Inferior"] < t["Pronostico"]).all()
    assert (t["Pronostico"] < t["Limite_Superior"]).all()
    assert (t["Limite_Inferior"] > 0).all()
    # Mismo mes calendario un año después: solo cambia la distancia al último dato
    ancho = np.log(t["Limite_Superior"] / t["Limite_Inferior"])
    assert ancho.iloc[12] > ancho.iloc[0]


def test_fechas_del_pronostico_continuan_la_serie():
    pron = fc.pronosticar_consultas(serie_sintetica(24), horizonte=3)
    assert list(pron.tabla.index) == list(pd.date_range("2024-01-01", periods=3, freq="MS"))


def test_serie_corta_usa_solo_tendencia():
    serie = serie_sintetica(8)
    pron = fc.pronosticar_consultas(serie, horizonte=2)
    assert len(pron.tabla) == 2
    assert np.isfinite(pron.tabla.to_numpy()).all()


def test_tolera_meses_sin_registros():
    serie = serie_sintetica(30).drop(pd.Timestamp("2023-02-01"))
    pron = fc.pronosticar_consultas(serie, horizonte=1)
    assert pron.tabla.index[0] == pd.Timestamp("2024-07-01")


@pytest.mark.parametrize(
    ("serie", "horizonte"),
    [
        (pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2024-01-01", periods=3, freq="MS")), 1),
        (pd.Series([1.0, 0.0, 3.0, 4.0], index=pd.date_range("2024-01-01", periods=4, freq="MS")), 1),
        (serie_sintetica(12), 0),
    ],
)
def test_entradas_invalidas(serie, horizonte):
    with pytest.raises(ValueError):
        fc.pronosticar_consultas(serie, horizonte)


def test_costo_robusto_ante_evento_extremo():
    """Un evento catastrófico aislado no debe trasladarse al mismo mes de años siguientes."""
    consultas = serie_sintetica(36)
    severidad = pd.Series(100_000.0, index=consultas.index)
    severidad.iloc[12] *= 8  # enero del segundo año
    pron = fc.pronosticar_costo(mensual_desde(consultas, severidad), horizonte=1)
    esperado = serie_sintetica(37).iloc[-1] * 100_000
    assert pron.tabla["Pronostico"].iloc[0] == pytest.approx(esperado, rel=0.02)


def test_backtest_le_gana_al_ingenuo_con_tendencia():
    consultas = serie_sintetica(36, ruido=0.02, seed=3) * np.exp(0.03 * np.arange(36))
    mensual = mensual_desde(consultas, pd.Series(50_000.0, index=consultas.index))
    resultado = fc.pronosticar_mensual(mensual, horizonte=6)
    for pron in resultado.values():
        assert pron.mape_modelo is not None
        assert pron.mape_modelo < pron.mape_ingenuo


def test_sin_backtest_si_no_hay_historia_suficiente():
    consultas = serie_sintetica(10)
    resultado = fc.pronosticar_mensual(mensual_desde(consultas, consultas * 0 + 1_000), horizonte=3)
    assert resultado["Costo_Total"].mape_modelo is None


def test_mape():
    assert fc.mape([100, 200], [110, 180]) == pytest.approx(0.1)


def test_tabla_pronostico_une_columnas():
    consultas = serie_sintetica(24)
    tabla = fc.tabla_pronostico(
        fc.pronosticar_mensual(mensual_desde(consultas, consultas * 0 + 1_000), horizonte=4)
    )
    assert len(tabla) == 4
    assert {"Consultas_Pronostico", "Costo_Pronostico", "Costo_Limite_Superior"} <= set(tabla.columns)


def _mensual_estacional(meses_faltantes=()):
    """Serie exactamente estacional: el ingenuo estacional acierta al 100 %."""
    idx = pd.date_range("2023-01-01", periods=30, freq="MS")
    consultas = 100.0 + 10.0 * idx.month
    m = pd.DataFrame({"Consultas": consultas, "Costo_Total": consultas * 50_000.0}, index=idx)
    m.index.name = "Mes"
    return m.drop(pd.DatetimeIndex(meses_faltantes))


def test_backtest_compara_meses_calendario_aunque_falte_un_mes():
    # Un mes sin consultas (filtros EPS + régimen + tipo) no debe correr la comparación.
    res = fc.pronosticar_mensual(_mensual_estacional(["2024-08-01"]), horizonte=6)
    assert res["Consultas"].mape_ingenuo == 0.0
    assert res["Costo_Total"].mape_ingenuo == 0.0
    # Con el hueco dentro de la ventana de prueba, el modelo se compara mes a mes.
    hueco = fc.pronosticar_mensual(_mensual_estacional(["2025-03-01"]), horizonte=6)
    assert hueco["Consultas"].mape_modelo < 1e-6


def test_backtest_mide_modelo_e_ingenuo_en_los_mismos_meses():
    # Sin consultas en octubre de 2023, el ingenuo no tiene dato para octubre de 2024 (en la
    # ventana de prueba). Ese mes, con un costo atípico que el modelo no puede anticipar, no debe
    # contar solo contra el modelo.
    mensual = _mensual_estacional(["2023-10-01"])
    mensual.loc["2024-10-01", "Costo_Total"] *= 5
    entrenamiento = mensual.loc[:"2024-08-01"]
    prueba = mensual.loc["2024-09-01":"2025-02-01"]
    pred = fc.pronosticar_costo(entrenamiento, 6).tabla["Pronostico"].reindex(prueba.index)
    comparables = prueba.index != pd.Timestamp("2024-10-01")

    res = fc.pronosticar_mensual(mensual.loc[:"2025-02-01"], horizonte=6)["Costo_Total"]
    assert res.mape_ingenuo == 0.0
    assert res.mape_modelo == pytest.approx(fc.mape(prueba["Costo_Total"][comparables], pred[comparables]))
    assert res.mape_modelo < 0.05


def test_pronosticable_exige_costo_positivo_en_todos_los_meses():
    m = _mensual_estacional()
    assert fc.pronosticable(m)
    assert not fc.pronosticable(m.iloc[:3])
    m.loc[m.index[5], "Costo_Total"] = 0.0  # un mes con solo consultas gratuitas
    assert not fc.pronosticable(m)


def test_sin_backtest_si_el_ingenuo_no_tiene_ningun_mes_comparable():
    # Sin consultas de enero a junio de 2024, el ingenuo estacional no tiene referencia para
    # ningún mes de la ventana de prueba (enero-junio de 2025). Un MAPE del modelo sin contra
    # qué compararlo no dice si el pronóstico sirve: no se reporta ninguno de los dos.
    mensual = _mensual_estacional(pd.date_range("2024-01-01", "2024-06-01", freq="MS"))
    assert len(mensual) >= 6 + fc.PERIODO  # hay historia suficiente para el backtest
    for pron in fc.pronosticar_mensual(mensual, horizonte=6).values():
        assert pron.mape_modelo is None
        assert pron.mape_ingenuo is None
        assert len(pron.tabla) == 6  # el pronóstico en sí se calcula igual
