"""Las versiones mínimas declaradas en pyproject.toml alcanzan para lo que usa el dashboard."""

import ast
import inspect
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]

# Argumentos de st.metric y la versión de Streamlit que los introdujo
ARGUMENTOS_METRIC = {"chart_data": (1, 49), "chart_type": (1, 49), "delta_arrow": (1, 52)}


def _minimo_declarado(paquete: str) -> tuple[int, ...]:
    # Expresión regular en vez de tomllib: el CI también corre en Python 3.10
    texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(rf'"{paquete}>=([\d.]+)"', texto)
    assert version, f"pyproject.toml no declara un mínimo para {paquete}"
    return tuple(int(parte) for parte in version.group(1).split("."))


def _argumentos_usados(funcion: str) -> set[str]:
    arbol = ast.parse((RAIZ / "dashboard" / "app.py").read_text(encoding="utf-8"))
    return {
        argumento.arg
        for nodo in ast.walk(arbol)
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) and nodo.func.attr == funcion
        for argumento in nodo.keywords
    }


def test_streamlit_minimo_admite_los_argumentos_de_metric():
    """Con streamlit 1.35-1.51 (permitido por ">=1.35") el dashboard caía con TypeError en st.metric."""
    usados = _argumentos_usados("metric") & ARGUMENTOS_METRIC.keys()
    assert usados
    requerido = max(ARGUMENTOS_METRIC[a] for a in usados)
    assert _minimo_declarado("streamlit")[:2] >= requerido


def test_argumentos_de_metric_existen_en_streamlit_instalado():
    st = pytest.importorskip("streamlit")
    parametros = inspect.signature(st.metric).parameters
    assert _argumentos_usados("metric") <= parametros.keys()
