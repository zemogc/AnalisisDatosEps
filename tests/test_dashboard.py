"""Pruebas de humo del dashboard con el runner de Streamlit (sin navegador)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")

from streamlit.testing.v1 import AppTest  # noqa: E402

from eps_analytics.aplicacion.casos_uso import ParametrosDemo  # noqa: E402
from eps_analytics.contenedor import contenedor  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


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
