import warnings

import pandas as pd
import pytest

from eps_analytics import analysis as an
from eps_analytics import database


@pytest.fixture
def mini(mini_db):
    return an.preparar(database.cargar_dataset(mini_db))


@pytest.fixture(scope="module")
def resultado(engine):
    return an.ejecutar_analisis(database.cargar_dataset(engine), database.cargar_medicamentos(engine))


def test_preparar_valida_columnas():
    with pytest.raises(ValueError, match="Faltan columnas"):
        an.preparar(pd.DataFrame({"EPS": ["Sanitas"]}))


def test_preparar_campos_derivados(mini):
    assert mini.set_index("ID_Consulta").loc[10, "Costo_Total"] == 69_000
    assert list(mini["Grupo_Etario"].astype(str)) == ["30-44", "30-44", "60+"]
    assert mini["Mes"].dt.day.eq(1).all()


def test_kpis_calculados_a_mano(mini):
    k = an.calcular_kpis(mini)
    assert k["pacientes"] == 2
    assert k["consultas"] == 3
    assert k["costo_total"] == 69_000 + 120_000 + 310_000
    assert k["costo_por_paciente"] == pytest.approx(499_000 / 2)
    assert k["consultas_por_paciente"] == pytest.approx(1.5)
    assert k["participacion_medicamentos"] == pytest.approx(29_000 / 499_000)


def test_kpis_dataset_vacio(mini):
    assert all(v == 0 for v in an.calcular_kpis(mini.iloc[0:0]).values())


def test_por_eps_suma_total(resultado):
    assert resultado.por_eps["Costo_Total"].sum() == pytest.approx(resultado.kpis["costo_total"])
    assert resultado.por_eps["Participacion"].sum() == pytest.approx(1)
    assert resultado.por_eps["Costo_Total"].is_monotonic_decreasing


def test_pareto_acumulado_termina_en_100(resultado):
    acumulado = resultado.por_diagnostico["Participacion_Acumulada"]
    assert acumulado.is_monotonic_increasing
    assert acumulado.iloc[-1] == pytest.approx(1)


def test_tendencia_mensual(resultado):
    m = resultado.mensual
    assert m["Consultas"].sum() == resultado.kpis["consultas"]
    assert len(m) == 12
    assert pd.isna(m["Variacion_Costo"].iloc[0])


def test_grupo_etario_cubre_todos_los_pacientes(resultado):
    assert resultado.por_grupo_etario["Consultas"].sum() == resultado.kpis["consultas"]


def test_matriz_eps_diagnostico(mini):
    mat = an.matriz_eps_diagnostico(mini)
    assert mat.loc["Hipertensión esencial", "Nueva EPS"] == 310_000
    assert pd.isna(mat.loc["Hipertensión esencial", "Sanitas"])


def test_top_medicamentos(mini_db):
    top = an.top_medicamentos(database.cargar_medicamentos(mini_db), n=2)
    assert len(top) == 2
    assert top.index[0] == "Loratadina 10 mg"
    assert top.loc["Loratadina 10 mg", "Costo_Unitario_Promedio"] == 7_000


def test_detectar_atipicos_marca_valor_extremo():
    base = pd.DataFrame({"Costo_Total": [100_000.0] * 50 + [110_000.0] * 50 + [50_000_000.0]})
    atipicos = an.detectar_atipicos(base)
    assert list(atipicos["Costo_Total"]) == [50_000_000.0]


def test_concentracion_gasto(mini):
    # 2 pacientes: el 5 % redondea a 1 paciente, el de mayor gasto (310.000 de 499.000)
    assert an.concentracion_gasto(mini, 0.05) == pytest.approx(310_000 / 499_000)


def test_pacientes_alto_costo(resultado):
    alto = resultado.alto_costo
    assert not alto.empty
    assert alto["Gasto_Total"].is_monotonic_decreasing


def _consultas_por_mes(costos: dict[str, float]) -> pd.DataFrame:
    """Una consulta por mes con el costo dado (fecha ``AAAA-MM`` -> costo)."""
    filas = [
        {
            "ID_Consulta": i,
            "ID_Paciente": i,
            "Edad": 30,
            "Sexo": "F",
            "EPS": "Sanitas",
            "Fecha_Consulta": f"{mes}-10",
            "Diagnostico": "Lumbalgia",
            "Costo_Consulta": costo,
            "Costo_Medicamentos": 0.0,
        }
        for i, (mes, costo) in enumerate(costos.items(), start=1)
    ]
    return an.preparar(pd.DataFrame(filas))


def test_tendencia_mensual_cuenta_meses_sin_consultas():
    # Marzo sin consultas (p. ej. con filtros de EPS, régimen y tipo de atención en el dashboard)
    m = an.tendencia_mensual(_consultas_por_mes({"2024-01": 100.0, "2024-02": 100.0, "2024-04": 100.0}))
    assert list(m.index.strftime("%Y-%m")) == ["2024-01", "2024-02", "2024-04"]
    # Abril no se compara con febrero: el mes anterior (marzo) costó 0, no hay base de comparación
    assert pd.isna(m.loc["2024-04-01", "Variacion_Costo"])
    # La media móvil de abril abarca febrero, marzo (0) y abril
    assert m.loc["2024-04-01", "Media_Movil_3M"] == pytest.approx(200 / 3)


def test_tendencia_mensual_sin_variacion_infinita_tras_mes_en_cero():
    # El esquema admite consultas gratuitas (Costo >= 0): un mes puede sumar 0
    m = an.tendencia_mensual(_consultas_por_mes({"2024-01": 100.0, "2024-02": 0.0, "2024-03": 100.0}))
    assert m.loc["2024-02-01", "Variacion_Costo"] == pytest.approx(-1)
    assert pd.isna(m.loc["2024-03-01", "Variacion_Costo"])


def test_tendencia_mensual_vacia(mini):
    m = an.tendencia_mensual(mini.iloc[0:0])
    assert m.empty
    assert {"Variacion_Costo", "Media_Movil_3M"} <= set(m.columns)


def test_kpis_sin_gasto_no_dan_nan():
    # Solo consultas gratuitas (p. ej. un programa de vacunación filtrado en el dashboard)
    df = _consultas_por_mes({"2024-01": 0.0, "2024-02": 0.0})
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        k = an.calcular_kpis(df)
        concentracion = an.concentracion_gasto(df, 0.05)
    assert k["participacion_medicamentos"] == 0.0
    assert concentracion == 0.0


def test_ejecutar_analisis_con_un_mes_sin_costo_omite_el_pronostico():
    # El pronóstico trabaja en escala log: un mes de costo 0 lanzaba ValueError y tumbaba el reporte
    costos = {f"2024-{m:02d}": 100.0 for m in range(1, 9)} | {"2024-05": 0.0}
    df = _consultas_por_mes(costos).assign(Tipo_Atencion="Medicina general", Codigo_CIE10="M54.5")
    meds = pd.DataFrame(columns=["ID_Medicamento", "ID_Consulta", "Nombre_Medicamento", "Cantidad", "Costo"])
    res = an.ejecutar_analisis(df, meds)
    assert res.pronostico == {}


def _consultas_dx(filas: list[tuple[str, str, float]]) -> pd.DataFrame:
    return an.preparar(
        pd.DataFrame(
            [
                {
                    "ID_Consulta": i,
                    "ID_Paciente": i,
                    "Edad": 50,
                    "Sexo": "F",
                    "EPS": "Sanitas",
                    "Fecha_Consulta": "2024-01-10",
                    "Codigo_CIE10": codigo,
                    "Diagnostico": nombre,
                    "Costo_Consulta": costo,
                    "Costo_Medicamentos": 0.0,
                }
                for i, (codigo, nombre, costo) in enumerate(filas, start=1)
            ]
        )
    )


def test_pareto_no_parte_un_codigo_registrado_con_descripciones_distintas():
    # El mismo I10 escrito por dos IPS distintas: es un solo diagnóstico y encabeza el gasto
    df = _consultas_dx(
        [
            ("I10", "Hipertensión esencial", 100.0),
            ("I10", "Hipertensión esencial", 100.0),
            ("I10", "HIPERTENSION ESENCIAL (PRIMARIA)", 400.0),
            ("J06.9", "Infección respiratoria aguda", 250.0),
        ]
    )
    pareto = an.costos_por_diagnostico(df)
    assert list(pareto.index) == [("I10", "Hipertensión esencial"), ("J06.9", "Infección respiratoria aguda")]
    assert list(pareto["Costo_Total"]) == [600.0, 250.0]
    assert pareto["Participacion_Acumulada"].iloc[-1] == pytest.approx(1.0)
    # El heatmap usa las filas del Pareto: el promedio de I10 incluye las tres consultas
    matriz = an.matriz_eps_diagnostico(df)
    assert list(matriz.index) == ["Hipertensión esencial", "Infección respiratoria aguda"]
    assert matriz.loc["Hipertensión esencial", "Sanitas"] == pytest.approx(200.0)


def test_matriz_no_mezcla_codigos_distintos_con_la_misma_descripcion():
    # Dos códigos con el mismo texto genérico: el heatmap promediaba ambos en una sola fila y
    # el Pareto mostraba dos barras con la misma etiqueta, una encima de la otra en el dashboard
    df = _consultas_dx(
        [
            ("J06.9", "Infección respiratoria", 100.0),
            ("J22", "Infección respiratoria", 900.0),
            ("M54.5", "Lumbalgia", 50.0),
        ]
    )
    pareto = an.costos_por_diagnostico(df)
    etiquetas = pareto.index.get_level_values("Diagnostico")
    assert etiquetas.is_unique
    matriz = an.matriz_eps_diagnostico(df)
    assert sorted(matriz.index) == sorted(etiquetas)
    assert matriz.loc[etiquetas[0], "Sanitas"] == pytest.approx(900.0)  # J22, sin mezclar con J06.9
    assert matriz.loc[etiquetas[1], "Sanitas"] == pytest.approx(100.0)


def test_pareto_sin_codigo_cie10_agrupa_por_descripcion():
    pareto = an.costos_por_diagnostico(_consultas_por_mes({"2024-01": 100.0, "2024-02": 50.0}))
    assert list(pareto.index) == ["Lumbalgia"]
    assert pareto["Costo_Total"].iloc[0] == 150.0
