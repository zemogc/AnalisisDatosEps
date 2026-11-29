"""Dashboard (requiere el extra `dashboard`; sin streamlit se omite)."""

from pathlib import Path

import pytest

from eps_analytics import database, synthetic

pytest.importorskip("streamlit")

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


@pytest.fixture
def app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
    eng = database.get_engine(url)
    database.crear_esquema(eng)
    database.cargar_tablas(eng, synthetic.generar_datos())
    eng.dispose()
    monkeypatch.setenv("EPS_DB_URL", url)
    return AppTest.from_file(str(APP), default_timeout=120)


def test_validacion_prospectiva_sin_pacientes_de_nivel_3_no_muestra_nan(app):
    app.run()
    app.sidebar.slider[0].set_value((0, 17))  # Edad
    app.sidebar.multiselect[2].set_value(["Medicina general"])  # Tipo de atención
    app.run()
    assert not app.exception
    metrica = next(m for m in app.metric if m.label == "Validación prospectiva")
    assert "nan" not in metrica.value.lower(), metrica.value
