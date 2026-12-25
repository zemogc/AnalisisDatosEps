"""Dashboard interactivo de costos de atención en salud por EPS.

Ejecutar con:  eps-analytics dashboard   (o)   streamlit run dashboard/app.py
"""

from __future__ import annotations

import html
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from eps_analytics import __version__
from eps_analytics.adaptadores import formato as fmt
from eps_analytics.adaptadores.reportes import excel as reporte_excel
from eps_analytics.adaptadores.reportes.excel import sin_caracteres_de_control
from eps_analytics.aplicacion.casos_uso import BaseSinDatos
from eps_analytics.config import load_settings
from eps_analytics.contenedor import contenedor
from eps_analytics.dominio import indicadores as an
from eps_analytics.dominio import pronostico as fc
from eps_analytics.dominio import riesgo

AZUL = "#2a78d6"
NARANJA = "#eb6834"
TEXTO_2 = "#52514e"
GRID = "#e4e3df"
SECUENCIAL = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
COLOR_SEXO = {"Mujeres": AZUL, "Hombres": NARANJA}

st.set_page_config(page_title="EPS Analytics", page_icon="🏥", layout="wide")

ESTILOS = (Path(__file__).parent / "estilos.css").read_text(encoding="utf-8")
st.markdown(f"<style>{ESTILOS}</style>", unsafe_allow_html=True)


@st.cache_data(show_spinner="Cargando datos…")
def cargar() -> tuple[pd.DataFrame, pd.DataFrame]:
    # Primer arranque con la base vacía: se siembra la demo para que el tablero funcione de inmediato,
    # pero solo con SQLite (o EPS_SEMBRAR_DEMO=1): en un SQL Server real no se insertan pacientes ficticios.
    settings = load_settings()
    with contenedor(settings) as app:
        return app.cargar_tablero(sembrar_si_vacia=settings.sembrar_demo_en_tablero).ejecutar()


def _sin_cortes(texto: str) -> str:
    """Espacios duros dentro de cifras para que "28,2 %" o "$ 358,6 M" no se partan en dos líneas."""
    return re.sub(r"(?<=[\d$]) (?=[\d%M]|mil)", "\u00a0", texto)


def tarjeta(icono: str, titulo: str, texto: str, tono: str = "azul") -> str:
    return (
        f'<div class="insight insight-{tono}"><div class="insight-icono">{icono}</div>'
        f'<div><div class="insight-titulo">{html.escape(titulo)}</div>'
        f'<div class="insight-texto">{_sin_cortes(texto)}</div>'
        "</div></div>"
    )


def estilo(fig: go.Figure, alto: int = 380) -> go.Figure:
    fig.update_layout(
        height=alto,
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, Segoe UI, sans-serif", "size": 13, "color": TEXTO_2},
        title={"x": 0, "xanchor": "left", "font": {"size": 16, "color": "#0f1b2d"}},
        legend={"orientation": "h", "y": 1.08, "x": 1, "xanchor": "right", "title": None},
        hoverlabel={"bgcolor": "white", "bordercolor": GRID, "font": {"family": "Inter, sans-serif"}},
        bargap=0.25,
    )
    fig.update_xaxes(gridcolor=GRID, zeroline=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def a_excel(df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    datos = sin_caracteres_de_control(df)
    # Lo que no cabe en una hoja de Excel sigue en «Consultas (2)», «Consultas (3)»…
    por_hoja = reporte_excel.FILAS_MAX_HOJA - 1
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for parte, inicio in enumerate(range(0, max(len(datos), 1), por_hoja), start=1):
            nombre = "Consultas" if parte == 1 else f"Consultas ({parte})"
            datos.iloc[inicio : inicio + por_hoja].to_excel(writer, index=False, sheet_name=nombre)
        # Un texto que empieza con "=" (diagnóstico, ciudad...) no debe quedar como fórmula
        reporte_excel.textos_literales(writer.book)
    return buffer.getvalue()


try:
    datos, meds = cargar()
except BaseSinDatos as error:
    st.error(f"{error}. Para probar con datos sintéticos usa SQLite o define EPS_SEMBRAR_DEMO=1.")
    st.stop()

# ----------------------------------------------------------------- filtros
with st.sidebar:
    st.markdown(
        '<div class="marca"><span class="marca-logo">✚</span><div><b>EPS Analytics</b>'
        f"<small>v{__version__} · costos en salud</small></div></div>",
        unsafe_allow_html=True,
    )
    st.markdown("##### Filtros")
    fecha_min, fecha_max = datos["Fecha_Consulta"].min().date(), datos["Fecha_Consulta"].max().date()
    rango = st.date_input("Periodo", (fecha_min, fecha_max), min_value=fecha_min, max_value=fecha_max)
    eps_sel = st.multiselect("EPS", sorted(datos["EPS"].unique()), placeholder="Todas")
    regimen_sel = st.multiselect("Régimen", sorted(datos["Regimen"].unique()), placeholder="Todos")
    tipo_sel = st.multiselect(
        "Tipo de atención", sorted(datos["Tipo_Atencion"].unique()), placeholder="Todos"
    )
    sexo_sel = st.radio("Sexo", ["Todos", "Mujeres", "Hombres"], horizontal=True)
    edad_sel = st.slider("Edad", 0, int(datos["Edad"].max()), (0, int(datos["Edad"].max())))
    st.divider()
    st.caption(
        "Datos sintéticos generados con `eps-analytics seed`. Ninguna fila corresponde a una persona real."
    )

df = datos
if isinstance(rango, tuple) and len(rango) == 2:
    df = df[df["Fecha_Consulta"].dt.date.between(*rango)]
if eps_sel:
    df = df[df["EPS"].isin(eps_sel)]
if regimen_sel:
    df = df[df["Regimen"].isin(regimen_sel)]
if tipo_sel:
    df = df[df["Tipo_Atencion"].isin(tipo_sel)]
if sexo_sel != "Todos":
    df = df[df["Sexo"] == ("F" if sexo_sel == "Mujeres" else "M")]
df = df[df["Edad"].between(*edad_sel)]
meds_f = meds[meds["ID_Consulta"].isin(df["ID_Consulta"])]

# ----------------------------------------------------------------- encabezado
if df.empty:
    chips = ["Sin datos para los filtros seleccionados"]
else:
    chips = [
        f"📅 {df['Fecha_Consulta'].min():%d/%m/%Y} – {df['Fecha_Consulta'].max():%d/%m/%Y}",
        f"🩺 {fmt.numero(len(df))} de {fmt.numero(len(datos))} consultas",
        f"🏢 {df['EPS'].nunique()} EPS · {df['Ciudad'].nunique()} ciudades",
    ]
st.markdown(
    '<section class="hero"><div class="hero-kicker">Tablero de costos · Sistema de salud colombiano</div>'
    "<h1>Costos de atención en salud por EPS</h1>"
    "<p>Dónde se va el gasto, quiénes lo concentran y cuánto viene en los próximos meses.</p>"
    '<div class="hero-chips">'
    + "".join(f"<span>{html.escape(c)}</span>" for c in chips)
    + "</div></section>",
    unsafe_allow_html=True,
)

if df.empty:
    st.warning("Ningún registro cumple los filtros. Ajusta la selección en la barra lateral.")
    st.stop()

k = an.calcular_kpis(df)
mensual = an.tendencia_mensual(df).reset_index()
# Para graficar, meses calendario: un mes sin consultas con los filtros va en 0. Si no, la línea unía
# febrero con abril y escondía el mes vacío que la media móvil sí cuenta (en 0, como tendencia_mensual)
calendario = (
    mensual.set_index("Mes")[["Consultas", "Costo_Total"]]
    .reindex(pd.date_range(mensual["Mes"].min(), mensual["Mes"].max(), freq="MS", name="Mes"), fill_value=0)
    .reset_index()
)
calendario["Media_Movil_3M"] = calendario["Costo_Total"].rolling(3, min_periods=1).mean()
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric(
    "Costo total",
    fmt.cop_compacto(k["costo_total"]),
    chart_data=calendario["Costo_Total"].tolist(),
    chart_type="area",
)
c2.metric("Pacientes", fmt.numero(k["pacientes"]))
c3.metric(
    "Consultas",
    fmt.numero(k["consultas"]),
    f"{fmt.numero(k['consultas_por_paciente'], 1)} por paciente",
    delta_color="off",
    delta_arrow="off",
)
c4.metric(
    "Costo por consulta",
    fmt.cop_compacto(k["costo_promedio_consulta"]),
    f"mediana {fmt.cop_compacto(k['costo_mediano_consulta'])}",
    delta_color="off",
    delta_arrow="off",
)
c5.metric(
    "Top 5 % pacientes",
    fmt.porcentaje(an.concentracion_gasto(df, 0.05)),
    "del gasto total",
    delta_color="off",
    delta_arrow="off",
)

# Hallazgos clave, calculados sobre la selección actual
eps_top = an.costos_por_eps(df).iloc[0]
dx_top = an.costos_por_diagnostico(df).iloc[0]
# El índice de diagnósticos es (código CIE-10, nombre)
nombre_dx = str(dx_top.name[-1] if isinstance(dx_top.name, tuple) else dx_top.name)
piramide_sel = riesgo.resumen_piramide(riesgo.estratificar(df)).iloc[-1]
i1, i2, i3 = st.columns(3)
i1.markdown(
    tarjeta(
        "🏢",
        "EPS con mayor gasto",
        f"<b>{html.escape(str(eps_top.name))}</b> concentra {fmt.porcentaje(eps_top['Participacion'])} "
        f"del costo, {fmt.cop_compacto(eps_top['Costo_Por_Paciente'])} por paciente.",
    ),
    unsafe_allow_html=True,
)
i2.markdown(
    tarjeta(
        "🩺",
        "Diagnóstico más costoso",
        f"<b>{html.escape(nombre_dx)}</b> suma {fmt.cop_compacto(dx_top['Costo_Total'])} "
        f"({fmt.porcentaje(dx_top['Participacion'])} del total).",
        "violeta",
    ),
    unsafe_allow_html=True,
)
i3.markdown(
    tarjeta(
        "⚠️",
        "Riesgo alto (nivel 3)",
        f"{fmt.porcentaje(piramide_sel['Participacion_Pacientes'])} de los pacientes explica "
        f"<b>{fmt.porcentaje(piramide_sel['Participacion_Gasto'])}</b> del gasto.",
        "naranja",
    ),
    unsafe_allow_html=True,
)

tab_res, tab_eps, tab_dx, tab_pac, tab_med, tab_pron, tab_datos = st.tabs(
    [
        "📈 Resumen",
        "🏢 EPS",
        "🩺 Diagnósticos",
        "👥 Pacientes",
        "💊 Medicamentos",
        "🔮 Pronóstico",
        "📄 Datos",
    ]
)

# ----------------------------------------------------------------- resumen
with tab_res:
    izq, der = st.columns(2)
    fig = px.line(
        calendario,
        x="Mes",
        y="Costo_Total",
        markers=True,
        title="Costo total por mes",
        color_discrete_sequence=[AZUL],
    )
    fig.add_scatter(
        x=calendario["Mes"],
        y=calendario["Media_Movil_3M"],
        mode="lines",
        name="Media móvil 3M",
        line={"color": "#184f95", "width": 3, "dash": "dot"},
    )
    fig.update_traces(hovertemplate="%{x|%b %Y}<br>$ %{y:,.0f}<extra></extra>")
    fig.data[0].update(name="Costo mensual", showlegend=True)
    fig.update_yaxes(title=None, tickprefix="$ ", rangemode="tozero")
    fig.update_xaxes(title=None)
    izq.plotly_chart(estilo(fig), width="stretch")

    fig = px.bar(
        calendario, x="Mes", y="Consultas", title="Consultas por mes", color_discrete_sequence=[AZUL]
    )
    fig.update_traces(hovertemplate="%{x|%b %Y}<br>%{y:,} consultas<extra></extra>")
    fig.update_yaxes(title=None)
    fig.update_xaxes(title=None)
    der.plotly_chart(estilo(fig), width="stretch")

    izq, der = st.columns(2)
    tipo = an.costos_por_tipo_atencion(df).reset_index()
    fig = px.bar(
        tipo,
        x="Costo_Total",
        y="Tipo_Atencion",
        orientation="h",
        title="Costo por tipo de atención",
        color_discrete_sequence=[AZUL],
        custom_data=["Consultas", "Costo_Promedio"],
    )
    fig.update_traces(
        hovertemplate="%{y}<br>Total: $ %{x:,.0f}<br>Consultas: %{customdata[0]:,}"
        "<br>Promedio: $ %{customdata[1]:,.0f}<extra></extra>"
    )
    fig.update_layout(
        yaxis={"categoryorder": "total ascending", "title": None}, xaxis={"title": None, "tickprefix": "$ "}
    )
    izq.plotly_chart(estilo(fig, 320), width="stretch")

    # Histograma sobre log10(costo): los costos en salud tienen cola larga. La escala log no admite 0
    # (el esquema permite consultas gratuitas): como en charts.py, van a la primera barra
    costos = df["Costo_Total"]
    minimo = costos[costos > 0].min()
    if pd.isna(minimo):
        der.info("Todas las consultas seleccionadas tienen costo 0: no hay distribución que mostrar.")
    else:
        fig = px.histogram(
            x=np.log10(costos.clip(lower=minimo)),
            nbins=60,
            title="Distribución del costo por consulta (escala log)",
            color_discrete_sequence=[AZUL],
        )
        marcas = [1e4, 3e4, 1e5, 3e5, 1e6, 3e6, 1e7, 3e7]
        fig.update_xaxes(
            title=None, tickvals=np.log10(marcas), ticktext=[fmt.cop_compacto(m) for m in marcas]
        )
        fig.update_traces(
            hovertemplate="%{y:,} consultas<extra></extra>", marker_line={"width": 1, "color": "white"}
        )
        fig.update_yaxes(title="Consultas")
        fig.add_vline(
            x=np.log10(max(costos.median(), minimo)),
            line_color="#0b0b0b",
            annotation_text=f"Mediana {fmt.cop_compacto(costos.median())}",
            annotation_position="top right",
        )
        der.plotly_chart(estilo(fig, 320), width="stretch")

# ----------------------------------------------------------------- EPS
with tab_eps:
    por_eps = an.costos_por_eps(df).reset_index()
    izq, der = st.columns([1.1, 1])
    fig = px.bar(
        por_eps,
        x="Costo_Total",
        y="EPS",
        orientation="h",
        title="Costo total por EPS",
        color_discrete_sequence=[AZUL],
        text=por_eps["Participacion"].map(fmt.porcentaje),
    )
    fig.update_traces(
        textposition="outside", cliponaxis=False, hovertemplate="%{y}<br>$ %{x:,.0f}<extra></extra>"
    )
    fig.update_layout(
        yaxis={"categoryorder": "total ascending", "title": None},
        xaxis={"title": None, "tickprefix": "$ ", "range": [0, por_eps["Costo_Total"].max() * 1.18]},
    )
    izq.plotly_chart(estilo(fig, 420), width="stretch")

    fig = px.scatter(
        por_eps,
        x="Consultas",
        y="Costo_Por_Paciente",
        size="Pacientes",
        text="EPS",
        title="Volumen vs. costo por paciente",
        color_discrete_sequence=[AZUL],
        size_max=48,
    )
    fig.update_traces(
        textposition="top center",
        marker={"line": {"width": 2, "color": "white"}},
        hovertemplate="%{text}<br>Consultas: %{x:,}<br>Costo/paciente: $ %{y:,.0f}<extra></extra>",
    )
    fig.update_yaxes(title="Costo por paciente", tickprefix="$ ")
    der.plotly_chart(estilo(fig, 420), width="stretch")

    tabla = por_eps.assign(
        Costo_Total=por_eps["Costo_Total"].map(fmt.cop),
        Costo_Promedio=por_eps["Costo_Promedio"].map(fmt.cop),
        Costo_Mediano=por_eps["Costo_Mediano"].map(fmt.cop),
        Costo_Por_Paciente=por_eps["Costo_Por_Paciente"].map(fmt.cop),
        Participacion=por_eps["Participacion"].map(fmt.porcentaje),
    )
    st.dataframe(tabla, hide_index=True, width="stretch")

# ----------------------------------------------------------------- diagnósticos
with tab_dx:
    por_dx = an.costos_por_diagnostico(df).reset_index()
    fig = go.Figure()
    fig.add_bar(
        x=por_dx["Diagnostico"],
        y=por_dx["Costo_Total"],
        marker_color=AZUL,
        name="Costo total",
        text=por_dx["Participacion"].map(fmt.porcentaje),
        textposition="outside",
        cliponaxis=False,
        customdata=por_dx["Participacion_Acumulada"],
        hovertemplate="%{x}<br>$ %{y:,.0f}<br>Acumulado: %{customdata:.1%}<extra></extra>",
    )
    fig.update_layout(
        title="Pareto de costos por diagnóstico",
        showlegend=False,
        yaxis={"tickprefix": "$ "},
        xaxis={"tickangle": -30},
    )
    st.plotly_chart(estilo(fig, 420), width="stretch")

    orden_eps = an.costos_por_eps(df).index
    matriz = an.matriz_eps_diagnostico(df).reindex(index=por_dx["Diagnostico"], columns=orden_eps)
    # Color en escala logarítmica para que un caso extremo no aplane el resto. Una celda con
    # promedio 0 (solo consultas gratuitas) toma el color del menor promedio positivo, como en el
    # histograma; el texto y el detalle muestran el valor real
    piso = matriz[matriz > 0].min().min()
    piso = piso if pd.notna(piso) else 1.0
    fig = px.imshow(
        np.log10(matriz.clip(lower=piso)),
        color_continuous_scale=SECUENCIAL,
        aspect="auto",
        title="Costo promedio por consulta: diagnóstico × EPS (color en escala log)",
    )
    fig.update_traces(
        customdata=matriz.to_numpy(),
        text=matriz.map(lambda v: "" if pd.isna(v) else fmt.cop_compacto(v)[2:]),
        texttemplate="%{text}",
        hovertemplate="%{y}<br>%{x}<br>$ %{customdata:,.0f}<extra></extra>",
    )
    escala = [v for v in (5e4, 1e5, 2.5e5, 5e5, 1e6, 2.5e6, 5e6) if piso <= v <= np.nanmax(matriz.to_numpy())]
    fig.update_layout(
        coloraxis_colorbar={
            "title": None,
            "tickvals": np.log10(escala),
            "ticktext": [fmt.cop_compacto(v) for v in escala],
        }
    )
    if not escala:
        # Con costos en un rango estrecho (p. ej. urgencias de una sola EPS) ninguna marca fija cae
        # dentro y la escala de color quedaba sin valores: se marcan el menor y el mayor promedio,
        # como en reporting/charts.py
        valores = matriz.to_numpy(dtype=float)
        positivos = valores[valores > 0]
        extremos = np.unique([positivos.min(), positivos.max()]) if positivos.size else []
        fig.update_coloraxes(
            colorbar={"tickvals": np.log10(extremos), "ticktext": [fmt.cop_compacto(v) for v in extremos]}
        )
    fig.update_xaxes(title=None, gridcolor="rgba(0,0,0,0)")
    fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
    st.plotly_chart(estilo(fig, 520), width="stretch")

# ----------------------------------------------------------------- pacientes
with tab_pac:
    grupo = an.costos_por_grupo_etario(df).reset_index()
    grupo["Sexo"] = grupo["Sexo"].map({"F": "Mujeres", "M": "Hombres"})
    izq, der = st.columns(2)
    fig = px.bar(
        grupo,
        x="Grupo_Etario",
        y="Costo_Por_Paciente",
        color="Sexo",
        barmode="group",
        title="Costo por paciente según edad y sexo",
        color_discrete_map=COLOR_SEXO,
        category_orders={"Grupo_Etario": an.GRUPOS_ETARIOS, "Sexo": ["Mujeres", "Hombres"]},
    )
    fig.update_traces(hovertemplate="%{x} años<br>$ %{y:,.0f}<extra>%{fullData.name}</extra>")
    fig.update_layout(xaxis_title="Grupo etario", yaxis={"title": None, "tickprefix": "$ "})
    izq.plotly_chart(estilo(fig), width="stretch")

    regimen = (
        df.groupby("Regimen")
        .agg(Pacientes=("ID_Paciente", "nunique"), Costo_Total=("Costo_Total", "sum"))
        .reset_index()
    )
    regimen["Costo_Por_Paciente"] = regimen["Costo_Total"] / regimen["Pacientes"]
    fig = px.bar(
        regimen,
        x="Regimen",
        y="Costo_Por_Paciente",
        title="Costo por paciente según régimen",
        color_discrete_sequence=[AZUL],
        text=regimen["Costo_Por_Paciente"].map(fmt.cop_compacto),
    )
    fig.update_traces(
        textposition="outside", cliponaxis=False, hovertemplate="%{x}<br>$ %{y:,.0f}<extra></extra>"
    )
    fig.update_layout(xaxis_title=None, yaxis={"title": None, "tickprefix": "$ "})
    der.plotly_chart(estilo(fig), width="stretch")

    st.subheader("Pacientes de alto costo (percentil 99)")
    alto = an.pacientes_alto_costo(df)
    st.dataframe(alto.assign(Gasto_Total=alto["Gasto_Total"].map(fmt.cop)), hide_index=True, width="stretch")

    st.subheader("Pirámide de riesgo")
    estratos = riesgo.estratificar(df)
    piramide = riesgo.resumen_piramide(estratos).reset_index()
    izq, der = st.columns([1.3, 1])
    largo = piramide.melt(
        id_vars="Nivel",
        value_vars=["Participacion_Pacientes", "Participacion_Gasto"],
        var_name="Medida",
        value_name="Participacion",
    )
    largo["Medida"] = largo["Medida"].map(
        {"Participacion_Pacientes": "% de pacientes", "Participacion_Gasto": "% del gasto"}
    )
    fig = px.bar(
        largo,
        x="Participacion",
        y="Nivel",
        color="Medida",
        barmode="group",
        orientation="h",
        title="Pacientes frente a gasto por nivel de riesgo",
        color_discrete_map={"% de pacientes": AZUL, "% del gasto": NARANJA},
        category_orders={"Nivel": riesgo.NIVELES[::-1]},
        text=largo["Participacion"].map(fmt.porcentaje),
    )
    fig.update_traces(
        textposition="outside", cliponaxis=False, hovertemplate="%{y}<br>%{x:.1%}<extra></extra>"
    )
    fig.update_layout(xaxis={"title": None, "tickformat": ".0%", "range": [0, 1]}, yaxis_title=None)
    izq.plotly_chart(estilo(fig, 360), width="stretch")

    with der:
        st.markdown(
            "**Cómo se calcula.** Puntaje explicable: edad, condiciones crónicas (más peso a las de "
            "alto costo), multimorbilidad, urgencias, frecuencia de uso y percentil de gasto. "
            f"Nivel 3 desde {riesgo.CORTE_NIVEL_3} puntos, nivel 2 desde {riesgo.CORTE_NIVEL_2}."
        )
        if df["Mes"].nunique() >= 6:
            razon = riesgo.validar_prospectivo(df)["Razon_vs_Nivel_1"].iloc[-1]
            st.metric(
                "Validación prospectiva",
                # NaN cuando el nivel 1 o el 3 quedan sin pacientes con los filtros
                f"{fmt.numero(razon, 1)}x" if pd.notna(razon) else "—",
                "gasto futuro del nivel 3 frente al nivel 1",
                delta_color="off",
                delta_arrow="off",
            )
            st.caption(
                "Se estratifica con la primera mitad del periodo y se mide el gasto de la segunda mitad."
            )

    casos = estratos[estratos["Nivel"] == riesgo.NIVELES[-1]].reset_index()
    st.markdown(f"**Pacientes para gestión de caso ({fmt.numero(len(casos))})**")
    st.dataframe(
        casos[
            ["ID_Paciente", "EPS", "Edad", "Sexo", "Puntaje", "Factores", "Consultas", "Gasto_Total"]
        ].assign(Gasto_Total=casos["Gasto_Total"].map(fmt.cop)),
        hide_index=True,
        width="stretch",
        height=300,
    )

# ----------------------------------------------------------------- medicamentos
with tab_med:
    if meds_f.empty:
        st.info("No hay medicamentos formulados para la selección actual.")
    else:
        top = an.top_medicamentos(meds_f, 12).reset_index()
        izq, der = st.columns([1.2, 1])
        fig = px.bar(
            top,
            x="Costo_Total",
            y="Nombre_Medicamento",
            orientation="h",
            title="Top 12 medicamentos por costo",
            color_discrete_sequence=[AZUL],
            custom_data=["Formulaciones"],
        )
        fig.update_traces(
            hovertemplate="%{y}<br>$ %{x:,.0f}<br>%{customdata[0]:,} formulaciones<extra></extra>"
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending", "title": None},
            xaxis={"title": None, "tickprefix": "$ "},
        )
        izq.plotly_chart(estilo(fig, 460), width="stretch")
        der.metric(
            "Participación de medicamentos en el costo", fmt.porcentaje(k["participacion_medicamentos"])
        )
        der.metric("Formulaciones", fmt.numero(len(meds_f)))
        der.metric("Consultas con fórmula", fmt.porcentaje((df["Num_Medicamentos"] > 0).mean()))

# ----------------------------------------------------------------- pronóstico
with tab_pron:
    horizonte = st.slider("Meses a pronosticar", 1, 12, 6)
    if len(mensual) < 4:
        st.info("Se necesitan al menos 4 meses de datos con los filtros actuales para pronosticar.")
    elif not fc.pronosticable(mensual):
        st.info(
            "Con los filtros actuales hay meses con costo 0 (consultas gratuitas) y el modelo trabaja "
            "en escala logarítmica: amplía la selección para pronosticar."
        )
    else:
        pronosticos = fc.pronosticar_mensual(mensual.set_index("Mes"), horizonte)
        costo = pronosticos["Costo_Total"]
        m1, m2, m3 = st.columns(3)
        m1.metric(
            f"Costo esperado próximos {horizonte} meses",
            fmt.cop_compacto(costo.tabla["Pronostico"].sum()),
        )
        if costo.mape_modelo is not None:
            m2.metric(
                "Error del modelo (backtest)",
                fmt.porcentaje(costo.mape_modelo),
                f"ingenuo estacional {fmt.porcentaje(costo.mape_ingenuo)}",
                delta_color="off",
                delta_arrow="off",
            )
        m3.metric(
            "Consultas esperadas",
            fmt.numero(pronosticos["Consultas"].tabla["Pronostico"].sum()),
        )

        izq, der = st.columns(2)
        for col, clave, titulo, prefijo in (
            (izq, "Costo_Total", "Costo total mensual", "$ "),
            (der, "Consultas", "Consultas por mes", ""),
        ):
            p = pronosticos[clave]
            t = p.tabla
            fig = go.Figure()
            fig.add_scatter(
                x=list(t.index) + list(t.index[::-1]),
                y=list(t["Limite_Superior"]) + list(t["Limite_Inferior"][::-1]),
                mode="lines",
                fill="toself",
                fillcolor="rgba(235,104,52,0.18)",
                line={"width": 0},
                name="Intervalo 90 %",
                hoverinfo="skip",
            )
            fig.add_scatter(
                x=p.historico.index,
                y=p.historico,
                mode="lines+markers",
                name="Histórico",
                line={"color": AZUL, "width": 2.5},
            )
            fig.add_scatter(
                x=[p.historico.index[-1], *t.index],
                y=[p.historico.iloc[-1], *t["Pronostico"]],
                mode="lines+markers",
                name="Pronóstico",
                line={"color": NARANJA, "width": 2.5, "dash": "dash"},
            )
            fig.update_traces(
                hovertemplate="%{x|%b %Y}<br>" + prefijo + "%{y:,.0f}<extra>%{fullData.name}</extra>"
            )
            fig.update_layout(title=titulo, yaxis={"tickprefix": prefijo, "rangemode": "tozero"})
            col.plotly_chart(estilo(fig, 400), width="stretch")

        st.caption(
            "Costo = consultas (tendencia + estacionalidad mensual) × costo promedio por consulta "
            "(tendencia robusta de Huber). El backtest reajusta el modelo sin los últimos meses y lo "
            "compara contra lo observado y contra repetir el mismo mes del año anterior."
        )
        tabla = fc.tabla_pronostico(pronosticos).reset_index()
        tabla["Mes"] = tabla["Mes"].dt.strftime("%Y-%m")
        for columna in tabla.columns[1:]:
            formato = fmt.cop if columna.startswith("Costo") else fmt.numero
            tabla[columna] = tabla[columna].map(formato)
        st.dataframe(tabla, hide_index=True, width="stretch")

# ----------------------------------------------------------------- datos
with tab_datos:
    st.subheader("Consultas atípicas (Tukey sobre log-costo, k = 3)")
    st.dataframe(an.detectar_atipicos(df).head(50), hide_index=True, width="stretch")
    st.subheader("Detalle de consultas")
    columnas = [
        "ID_Consulta",
        "Fecha_Consulta",
        "EPS",
        "Regimen",
        "Ciudad",
        "Sexo",
        "Edad",
        "Tipo_Atencion",
        "Codigo_CIE10",
        "Diagnostico",
        "Costo_Consulta",
        "Costo_Medicamentos",
        "Costo_Total",
    ]
    st.dataframe(df[columnas], hide_index=True, width="stretch", height=360)
    d1, d2, _ = st.columns([1, 1, 4])
    d1.download_button(
        "⬇️ CSV", df[columnas].to_csv(index=False).encode("utf-8"), "consultas_eps.csv", "text/csv"
    )
    d2.download_button(
        "⬇️ Excel",
        a_excel(df[columnas]),
        "consultas_eps.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

st.markdown(
    '<footer class="pie">EPS Analytics v' + __version__ + " · arquitectura hexagonal · "
    "datos 100 % sintéticos · hecho en Colombia por <b>ZemZysteM</b></footer>",
    unsafe_allow_html=True,
)
