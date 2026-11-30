"""Gráficos estáticos del reporte."""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd

from eps_analytics import database
from eps_analytics.analysis import ejecutar_analisis
from eps_analytics.reporting import charts


def test_tendencia_muestra_en_cero_un_mes_sin_consultas(engine, tmp_path, monkeypatch):
    """Sin consultas en marzo, la línea unía febrero con abril como si no hubiera hueco."""
    consultas = database.cargar_dataset(engine)
    consultas = consultas[consultas["Fecha_Consulta"].dt.month != 3]
    res = ejecutar_analisis(consultas, database.cargar_medicamentos(engine))
    assert pd.Timestamp("2024-03-01") not in res.mensual.index

    figuras = []
    monkeypatch.setattr(charts, "_guardar", lambda fig, ruta: figuras.append(fig) or ruta)
    charts.grafico_tendencia(res, tmp_path / "t.png")
    consultas_ax, costo_ax = figuras[0].axes
    plt.close("all")

    def serie(linea):
        return pd.Series(linea.get_ydata(), index=pd.to_datetime(linea.get_xdata()))

    marzo = pd.Timestamp("2024-03-01")
    assert len(serie(consultas_ax.lines[0])) == 12
    assert serie(consultas_ax.lines[0])[marzo] == 0
    assert serie(costo_ax.lines[0])[marzo] == 0
    # La media móvil por meses calendario es la misma de analysis.tendencia_mensual
    media = serie(costo_ax.lines[1])
    pd.testing.assert_series_equal(
        media.reindex(res.mensual.index), res.mensual["Media_Movil_3M"], check_names=False, check_freq=False
    )
