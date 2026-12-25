"""Dashboard (requiere el extra `dashboard`; sin streamlit se omite).

Pruebas de contenido (heatmap, histograma, exportación) y pruebas de humo con el runner de Streamlit.
"""

from __future__ import annotations

import base64
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")

from streamlit.testing.v1 import AppTest  # noqa: E402

from eps_analytics.adaptadores import persistencia as database  # noqa: E402
from eps_analytics.adaptadores import sinteticos as synthetic  # noqa: E402
from eps_analytics.aplicacion.casos_uso import ParametrosDemo  # noqa: E402
from eps_analytics.contenedor import contenedor  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


def _crear_app(tmp_path, monkeypatch, tablas=None):
    import streamlit as st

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


def test_descarga_excel_con_mas_filas_de_las_que_caben_en_una_hoja(tmp_path, monkeypatch):
    """Más consultas de las que caben en una hoja hacían fallar la descarga y con ella el dashboard."""
    from pandas.io.formats.excel import ExcelFormatter

    from eps_analytics.adaptadores.reportes import excel

    # Límite simulado de 200 filas en lugar de 1.048.576 (pandas lanza «This sheet is too large!»)
    monkeypatch.setattr(ExcelFormatter, "max_rows", 200)
    monkeypatch.setattr(excel, "FILAS_MAX_HOJA", 200)
    tablas = synthetic.generar_datos(n_pacientes=300)
    assert len(tablas["ConsultasMedicas"]) > 2 * 199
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


@pytest.fixture
def base_demo(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
    monkeypatch.setenv("EPS_DB_URL", url)
    with contenedor() as app:
        app.poblar_base.ejecutar(
            ParametrosDemo(n_pacientes=150, seed=5, inicio=date(2024, 1, 1), fin=date(2024, 12, 31))
        )
    return url


def _correr() -> AppTest:
    import streamlit as st

    st.cache_data.clear()  # `cargar` se cachea en el proceso: sin esto se verían los datos de otra prueba
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.run()
    return at


def test_carga_sin_errores_con_indicadores_y_pestanas(base_demo):
    at = _correr()
    assert not at.exception
    assert len(at.metric) >= 5
    etiquetas = [t.label for t in at.tabs]
    for nombre in ("Resumen", "EPS", "Diagnósticos", "Pacientes", "Medicamentos", "Pronóstico", "Datos"):
        assert any(nombre in e for e in etiquetas), nombre
    html = "".join(m.value for m in at.markdown)
    assert "Costos de atención en salud por EPS" in html
    assert "EPS con mayor gasto" in html


def test_filtro_por_eps_recalcula_sin_errores(base_demo):
    at = _correr()
    filtro = next(m for m in at.sidebar.multiselect if m.label == "EPS")
    filtro.select(filtro.options[0]).run()
    assert not at.exception
    html = "".join(m.value for m in at.markdown)
    assert f"<b>{filtro.options[0]}</b>" in html


def test_seleccion_sin_datos_muestra_aviso_y_no_falla(base_demo):
    with contenedor() as app:
        edades = set(app.repositorio.consultas()["Edad"])
    at = _correr()
    edad = next(s for s in at.sidebar.slider if s.label == "Edad")
    # Una edad sin pacientes en la demo deja la selección vacía.
    vacia = next(e for e in range(int(edad.min), int(edad.max) + 1) if e not in edades)
    edad.set_range(vacia, vacia).run()
    assert not at.exception
    assert at.warning and "Ningún registro cumple los filtros" in at.warning[0].value


def test_el_dashboard_no_carga_fuentes_ni_recursos_externos():
    css = (APP.parent / "estilos.css").read_text(encoding="utf-8")
    assert "http://" not in css and "https://" not in css and "@import" not in css


@pytest.mark.parametrize(
    ("url", "variable", "esperado"),
    [
        ("sqlite:///x.db", None, True),
        ("mssql+pyodbc://@srv/ProyectoEPS", None, False),
        ("mssql+pyodbc://@srv/ProyectoEPS", "1", True),
        ("mssql+pyodbc://@srv/ProyectoEPS", "0", False),
    ],
)
def test_el_tablero_solo_siembra_con_sqlite_o_con_la_variable(monkeypatch, url, variable, esperado):
    from eps_analytics.config import Settings

    if variable is None:
        monkeypatch.delenv("EPS_SEMBRAR_DEMO", raising=False)
    else:
        monkeypatch.setenv("EPS_SEMBRAR_DEMO", variable)
    assert Settings(db_url=url, output_dir=Path("output")).sembrar_demo_en_tablero is esperado


def test_base_vacia_sin_permiso_de_sembrar_muestra_aviso_y_no_inserta_nada(tmp_path, monkeypatch):
    from eps_analytics.config import Settings

    url = f"sqlite:///{(tmp_path / 'vacia.db').as_posix()}"
    monkeypatch.setenv("EPS_DB_URL", url)
    monkeypatch.setattr(Settings, "sembrar_demo_en_tablero", property(lambda self: False))
    with contenedor() as app:
        app.repositorio.preparar_esquema()
    at = _correr()
    assert not at.exception
    assert at.error and "eps-analytics seed" in at.error[0].value
    with contenedor() as app:
        assert not app.repositorio.tiene_datos()
