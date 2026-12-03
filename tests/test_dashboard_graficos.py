"""Gráficos del dashboard con filtros que dejan pocos datos (requiere el extra `dashboard`)."""

import base64
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from eps_analytics.adaptadores import persistencia as database
from eps_analytics.adaptadores import sinteticos as synthetic

pytest.importorskip("streamlit")

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
MAPA = "Costo promedio por consulta: diagnóstico × EPS (color en escala log)"


@pytest.fixture
def crear_app(tmp_path, monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    def crear(tablas=None):
        # `cargar` se cachea en el proceso: sin limpiar se verían los datos de otra prueba
        st.cache_data.clear()
        url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
        eng = database.get_engine(url)
        database.crear_esquema(eng)
        database.cargar_tablas(eng, tablas if tablas is not None else synthetic.generar_datos())
        eng.dispose()
        monkeypatch.setenv("EPS_DB_URL", url)
        return AppTest.from_file(str(APP), default_timeout=120)

    yield crear
    st.cache_data.clear()  # que las pruebas siguientes no hereden estos datos


def _valores(datos) -> np.ndarray:
    """Valores de una traza o eje de plotly, sea lista JSON o arreglo binario (``bdata``)."""
    if isinstance(datos, dict):
        return np.frombuffer(base64.b64decode(datos["bdata"]), dtype=np.dtype(datos["dtype"])).astype(float)
    return np.array([np.nan if v is None else v for v in datos], dtype=float)


def _figura(app, titulo: str) -> dict:
    for elemento in app.get("plotly_chart"):
        spec = json.loads(elemento.proto.spec)
        if spec["layout"].get("title", {}).get("text") == titulo:
            return spec
    raise AssertionError(f"No se encontró el gráfico {titulo!r}")


def _marcas_de_color(app) -> tuple[np.ndarray, list[str], np.ndarray]:
    mapa = _figura(app, MAPA)
    barra = mapa["layout"]["coloraxis"]["colorbar"]
    z = _valores(mapa["data"][0]["z"])
    return _valores(barra.get("tickvals", [])), barra.get("ticktext", []), z[np.isfinite(z)]


def test_mapa_de_calor_con_tarifas_planas_tiene_escala(crear_app):
    """Tarifas planas (120-210 mil): ninguna marca fija caía en el rango y la escala quedaba vacía."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    c = tablas["ConsultasMedicas"]
    c["Costo"] = 120_000.0 + (c["ID_Consulta"] % 7) * 15_000
    tablas["Medicamentos"] = tablas["Medicamentos"].iloc[0:0]
    app = crear_app(tablas)
    app.run()
    assert not app.exception, [e.message for e in app.exception]

    marcas, textos, z = _marcas_de_color(app)
    assert len(marcas) >= 2, textos
    assert all(t.startswith("$ ") and "mil" in t for t in textos), textos
    # Las marcas quedan dentro del rango coloreado: si no, plotly no las dibuja
    assert ((marcas >= z.min() - 1e-9) & (marcas <= z.max() + 1e-9)).all()


def test_mapa_de_calor_filtrado_a_urgencias_de_una_eps_tiene_escala(crear_app):
    """Con filtros reales (urgencias de hombres del contributivo en una EPS) la escala quedaba vacía."""
    app = crear_app()
    app.run()
    app.sidebar.multiselect[0].set_value(["EPS Sura"])  # EPS
    app.sidebar.multiselect[1].set_value(["Contributivo"])  # Régimen
    app.sidebar.multiselect[2].set_value(["Urgencias"])  # Tipo de atención
    app.sidebar.radio[0].set_value("Hombres")
    app.run()
    assert not app.exception, [e.message for e in app.exception]

    marcas, textos, z = _marcas_de_color(app)
    assert len(marcas) >= 1, textos
    assert ((marcas >= z.min() - 1e-9) & (marcas <= z.max() + 1e-9)).all()


def test_costo_por_mes_muestra_en_cero_el_mes_sin_consultas(crear_app):
    """Un mes sin consultas no aparecía: la línea unía febrero con abril y la media móvil (que sí lo
    cuenta en 0) bajaba sin razón visible."""
    tablas = synthetic.generar_datos(n_pacientes=300)
    c = tablas["ConsultasMedicas"]
    marzo = pd.to_datetime(c["Fecha_Consulta"]).dt.to_period("M") == pd.Period("2024-03", "M")
    assert marzo.any()
    m = tablas["Medicamentos"]
    tablas["Medicamentos"] = m[~m["ID_Consulta"].isin(c.loc[marzo, "ID_Consulta"])]
    tablas["ConsultasMedicas"] = c[~marzo]
    app = crear_app(tablas)
    app.run()
    assert not app.exception, [e.message for e in app.exception]

    fig = _figura(app, "Costo total por mes")
    costo, media = fig["data"][0], fig["data"][1]
    meses = pd.to_datetime(costo["x"])
    assert pd.Timestamp("2024-03-01") in meses
    # Todos los meses calendario del periodo, sin huecos
    assert (meses == pd.date_range(meses.min(), meses.max(), freq="MS")).all()
    y = _valores(costo["y"])
    assert y[meses.get_loc(pd.Timestamp("2024-03-01"))] == 0
    np.testing.assert_array_equal(pd.to_datetime(media["x"]), meses)
    assert np.isfinite(_valores(media["y"])).all()

    barras = _figura(app, "Consultas por mes")
    assert len(barras["data"][0]["x"]) == len(meses)
