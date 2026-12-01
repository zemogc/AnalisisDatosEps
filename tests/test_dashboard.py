"""Dashboard (requiere el extra `dashboard`; sin streamlit se omite)."""

import base64
import codecs
import io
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


def _descargas(app, monkeypatch) -> dict[str, bytes]:
    """Ejecuta la app y devuelve el contenido de cada st.download_button por nombre de archivo."""
    from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage
    from streamlit.testing.v1 import app_test

    archivos: dict[str, bytes] = {}

    class Registro(MemoryMediaFileStorage):
        def load_and_get_id(self, path_or_data, mimetype, kind, filename=None):
            archivos[filename] = path_or_data
            return super().load_and_get_id(path_or_data, mimetype, kind, filename)

    monkeypatch.setattr(app_test, "MemoryMediaFileStorage", Registro)
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    return archivos


def test_csv_no_ejecuta_textos_como_formulas_en_excel(tmp_path, monkeypatch):
    """Una ciudad o un diagnóstico que empieza con "=" llegaba tal cual al CSV: Excel lo ejecutaba."""
    tablas = synthetic.generar_datos(n_pacientes=200)
    tablas["Pacientes"].loc[0, "Ciudad"] = '=HYPERLINK("http://ejemplo.invalid","Ver")'
    tablas["ConsultasMedicas"].loc[0, "Diagnostico"] = "@SUMA(A1)"
    app = _crear_app(tmp_path, monkeypatch, tablas)
    csv = _descargas(app, monkeypatch)["consultas_eps.csv"]
    texto = pd.read_csv(io.BytesIO(csv), encoding="utf-8-sig")
    for columna in ("Ciudad", "Diagnostico"):
        celdas = texto[columna].dropna().astype(str)
        assert not celdas.str.match(r"[=+\-@]").any(), celdas[celdas.str.match(r"[=+\-@]")].head().tolist()
    assert '\'=HYPERLINK("http://ejemplo.invalid","Ver")' in set(texto["Ciudad"])


def test_csv_conserva_las_tildes_al_abrirlo_en_excel(tmp_path, monkeypatch):
    """Sin BOM, Excel lee el CSV como ANSI y muestra «BogotÃ¡» e «InfecciÃ³n respiratoria aguda»."""
    app = _crear_app(tmp_path, monkeypatch, synthetic.generar_datos(n_pacientes=200))
    csv = _descargas(app, monkeypatch)["consultas_eps.csv"]
    assert csv.startswith(codecs.BOM_UTF8)
    assert "Bogotá" in set(pd.read_csv(io.BytesIO(csv), encoding="utf-8-sig")["Ciudad"])
