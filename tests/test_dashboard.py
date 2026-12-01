"""Dashboard (requiere el extra `dashboard`; sin streamlit se omite)."""

import base64
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from eps_analytics import database, synthetic

pytest.importorskip("streamlit")

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


def _crear_app(tmp_path, monkeypatch, tablas=None):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    st.cache_data.clear()  # `cargar` se cachea en el proceso: sin esto se verían los datos de otra prueba

    url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
    eng = database.get_engine(url)
    database.crear_esquema(eng)
    database.cargar_tablas(eng, tablas if tablas is not None else synthetic.generar_datos())
    eng.dispose()
    monkeypatch.setenv("EPS_DB_URL", url)
    return AppTest.from_file(str(APP), default_timeout=120)


@pytest.fixture
def app(tmp_path, monkeypatch):
    return _crear_app(tmp_path, monkeypatch)


def _gratuitas(tablas, mascara):
    """Deja en costo 0 y sin fórmula las consultas de la máscara (el esquema permite costo 0)."""
    c = tablas["ConsultasMedicas"]
    c.loc[mascara, "Costo"] = 0.0
    m = tablas["Medicamentos"]
    tablas["Medicamentos"] = m[~m["ID_Consulta"].isin(c.loc[mascara, "ID_Consulta"])]
    return tablas


def _valores(datos) -> np.ndarray:
    """Valores de una traza de plotly, sea lista JSON o arreglo binario (``bdata``)."""
    if isinstance(datos, dict):
        valores = np.frombuffer(base64.b64decode(datos["bdata"]), dtype=np.dtype(datos["dtype"]))
        forma = datos.get("shape")
        return valores.reshape([int(n) for n in forma.split(",")]) if forma else valores
    return np.array(datos, dtype=float)  # None (NaN o infinito en JSON) pasa a NaN


def _figura(app, titulo: str) -> dict:
    for elemento in app.get("plotly_chart"):
        spec = json.loads(elemento.proto.spec)
        if spec["layout"].get("title", {}).get("text") == titulo:
            return spec
    raise AssertionError(f"No se encontró el gráfico {titulo!r}")


def test_validacion_prospectiva_sin_pacientes_de_nivel_3_no_muestra_nan(app):
    app.run()
    app.sidebar.slider[0].set_value((0, 17))  # Edad
    app.sidebar.multiselect[2].set_value(["Medicina general"])  # Tipo de atención
    app.run()
    assert not app.exception
    metrica = next(m for m in app.metric if m.label == "Validación prospectiva")
    assert "nan" not in metrica.value.lower(), metrica.value


def test_histograma_cuenta_las_consultas_gratuitas(tmp_path, monkeypatch):
    """Con log10(0) = -inf las consultas de costo 0 desaparecían del histograma del dashboard."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    c = tablas["ConsultasMedicas"]
    tablas = _gratuitas(tablas, c.index[:25])
    app = _crear_app(tmp_path, monkeypatch, tablas)
    app.run()
    assert not app.exception
    hist = _figura(app, "Distribución del costo por consulta (escala log)")
    x = _valores(hist["data"][0]["x"])
    assert len(x) == len(c)
    assert np.isfinite(x).all()
    assert np.isfinite(hist["layout"]["shapes"][0]["x0"])  # línea de la mediana


def test_pronostico_con_un_mes_sin_costo_no_lanza_excepcion(tmp_path, monkeypatch):
    """Un mes con solo consultas gratuitas para los filtros elegidos rompía la pestaña Pronóstico."""
    tablas = synthetic.generar_datos(n_pacientes=600)
    c = tablas["ConsultasMedicas"]
    fechas = pd.to_datetime(c["Fecha_Consulta"])
    marzo = (c["Tipo_Atencion"] == "Medicina general") & (fechas.dt.month == 3) & (fechas.dt.year == 2024)
    assert marzo.any()
    app = _crear_app(tmp_path, monkeypatch, _gratuitas(tablas, marzo))
    app.run()
    app.sidebar.multiselect[2].set_value(["Medicina general"])  # Tipo de atención
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("costo 0" in i.value for i in app.info), [i.value for i in app.info]


def test_descarga_excel_con_caracteres_de_control(tmp_path, monkeypatch):
    """Un tabulador vertical en un diagnóstico hacía fallar openpyxl y con él todo el dashboard."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    c = tablas["ConsultasMedicas"]
    c.loc[c.index[0], "Diagnostico"] = "Lumbalgia\x0bcrónica"
    tablas["Pacientes"].loc[tablas["Pacientes"].index[0], "Ciudad"] = "Cali\x1f"
    app = _crear_app(tmp_path, monkeypatch, tablas)
    app.run()
    assert not app.exception, [e.message for e in app.exception]


def test_mapa_de_calor_colorea_celdas_de_promedio_cero(tmp_path, monkeypatch):
    """Una celda diagnóstico × EPS con solo consultas gratuitas daba log10(0) = -inf (sin color)."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    c = tablas["ConsultasMedicas"]
    eps = tablas["Pacientes"].set_index("ID_Paciente")["EPS"]
    celda = (c["Diagnostico"] == c["Diagnostico"].iloc[0]) & (c["ID_Paciente"].map(eps) == eps.iloc[0])
    app = _crear_app(tmp_path, monkeypatch, _gratuitas(tablas, celda))
    app.run()
    assert not app.exception
    mapa = _figura(app, "Costo promedio por consulta: diagnóstico × EPS (color en escala log)")
    z = _valores(mapa["data"][0]["z"]).astype(float)
    reales = _valores(mapa["data"][0]["customdata"]).astype(float)
    assert (reales == 0).any()
    # Toda celda con consultas tiene color (finito); solo quedan vacías las combinaciones sin datos
    np.testing.assert_array_equal(np.isfinite(z), ~np.isnan(reales))


def test_filtro_mujeres_incluye_el_sexo_en_minuscula(tmp_path, monkeypatch):
    """SQL Server con su intercalación por defecto acepta 'f' en el CHECK de Sexo: el filtro las perdía."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    p = tablas["Pacientes"]
    mujeres = p["Sexo"] == "F"
    p.loc[mujeres, "Sexo"] = "f"
    app = _crear_app(tmp_path, monkeypatch, tablas)
    app.run()
    app.sidebar.radio[0].set_value("Mujeres")  # Sexo
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    assert not app.warning, [w.value for w in app.warning]
    pacientes = next(m for m in app.metric if m.label == "Pacientes")
    consultas_mujeres = tablas["ConsultasMedicas"]["ID_Paciente"].isin(p.loc[mujeres, "ID_Paciente"])
    assert consultas_mujeres.sum() > 0
    assert app.caption[0].value.startswith(f"{consultas_mujeres.sum():,}".replace(",", "."))
    assert pacientes.value != "0"
