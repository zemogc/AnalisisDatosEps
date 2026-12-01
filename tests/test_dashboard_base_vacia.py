"""Dashboard sobre una base con el esquema creado pero sin datos (requiere el extra `dashboard`)."""

from pathlib import Path

import pytest

from eps_analytics import database, synthetic

pytest.importorskip("streamlit")

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


@pytest.fixture
def base_vacia(tmp_path, monkeypatch):
    """Como tras ``sqlcmd -i sql/01_schema.sql``: las tres tablas existen y están vacías."""
    import streamlit as st

    st.cache_data.clear()  # `cargar` se cachea en el proceso: sin esto se verían los datos de otra prueba
    url = f"sqlite:///{(tmp_path / 'vacia.db').as_posix()}"
    eng = database.get_engine(url)
    database.crear_esquema(eng)
    eng.dispose()
    monkeypatch.setenv("EPS_DB_URL", url)
    yield url
    st.cache_data.clear()


def test_base_sin_consultas_muestra_aviso_y_no_se_cae(base_vacia):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(APP), default_timeout=120)
    app.run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("no tiene consultas" in i.value for i in app.info)
    # No se cargan datos de demostración sobre un esquema que ya existe
    eng = database.get_engine(base_vacia)
    assert not database.tiene_datos(eng)
    eng.dispose()


def test_al_cargar_datos_la_recarga_los_muestra(base_vacia):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(APP), default_timeout=120)
    app.run()
    eng = database.get_engine(base_vacia)
    database.cargar_tablas(eng, synthetic.generar_datos(n_pacientes=200, seed=3))
    eng.dispose()

    app.run()  # el usuario recarga la página después de `eps-analytics seed`
    assert not app.exception, [e.message for e in app.exception]
    assert not any("no tiene consultas" in i.value for i in app.info)
    assert next(m for m in app.metric if m.label == "Pacientes").value == "200"
