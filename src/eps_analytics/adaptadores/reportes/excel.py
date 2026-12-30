"""Reporte Excel multi-hoja con formato y gráficos nativos de Excel."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from eps_analytics.dominio.indicadores import ResultadoAnalisis
from eps_analytics.dominio.pronostico import tabla_pronostico

FORMATO_COP = '"$" #,##0'
FORMATO_PCT = "0.0%"
FORMATO_NUM = "#,##0"
FORMATO_DEC = "#,##0.00"

# La fecha de generación va en hora de Colombia aunque el servidor o el contenedor estén en UTC
ZONA_REPORTE = ZoneInfo("America/Bogota")

# Filas de una hoja de Excel, encabezado incluido
FILAS_MAX_HOJA = 1_048_576

_RELLENO_ENCABEZADO = PatternFill("solid", fgColor="184F95")
_FUENTE_ENCABEZADO = Font(bold=True, color="FFFFFF")
_BORDE = Border(bottom=Side(style="thin", color="D9D9D9"))

_KPIS = [
    ("pacientes", "Pacientes atendidos", FORMATO_NUM),
    ("consultas", "Consultas registradas", FORMATO_NUM),
    ("costo_total", "Costo total", FORMATO_COP),
    ("costo_promedio_consulta", "Costo promedio por consulta", FORMATO_COP),
    ("costo_mediano_consulta", "Costo mediano por consulta", FORMATO_COP),
    ("costo_por_paciente", "Costo promedio por paciente", FORMATO_COP),
    ("consultas_por_paciente", "Consultas por paciente", FORMATO_DEC),
    ("participacion_medicamentos", "Participación de medicamentos en el costo", FORMATO_PCT),
]


def _formato_columna(nombre: str) -> str | None:
    n = nombre.lower()
    if "participacion" in n or "variacion" in n:
        return FORMATO_PCT
    if "costo" in n or "gasto" in n or "media_movil" in n:
        return FORMATO_COP
    if "promedio" in n:
        return FORMATO_DEC
    if n in {"pacientes", "consultas", "formulaciones", "unidades", "num_medicamentos"} or n.startswith(
        "consultas_"
    ):
        return FORMATO_NUM
    return None


def _dar_formato(ws: Worksheet, df: pd.DataFrame, fila_encabezado: int = 1) -> None:
    for celda in ws[fila_encabezado]:
        celda.fill = _RELLENO_ENCABEZADO
        celda.font = _FUENTE_ENCABEZADO
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[fila_encabezado].height = 30
    ws.freeze_panes = ws.cell(row=fila_encabezado + 1, column=1)
    ws.auto_filter.ref = ws.dimensions

    for idx, celda in enumerate(ws[fila_encabezado], start=1):
        nombre = str(celda.value or "")
        formato = _formato_columna(nombre)
        letra = get_column_letter(idx)
        valores = [nombre] + [str(c.value) for c in ws[letra][fila_encabezado : fila_encabezado + 200]]
        ws.column_dimensions[letra].width = min(max(len(v) for v in valores) + 3, 45)
        if formato:
            for c in ws[letra][fila_encabezado:]:
                c.number_format = formato
                ws.column_dimensions[letra].width = max(ws.column_dimensions[letra].width, 16)
        if "fecha" in nombre.lower() or nombre == "Mes":
            for c in ws[letra][fila_encabezado:]:
                c.number_format = "yyyy-mm-dd" if nombre != "Mes" else "mmm yyyy"
            ws.column_dimensions[letra].width = 13


def textos_literales(libro: Workbook) -> None:
    """Guarda como texto las celdas que openpyxl tomó por fórmulas.

    openpyxl convierte en fórmula todo texto que empieza con "=": un nombre o un diagnóstico
    como ``=HYPERLINK(...)`` se ejecutaría al abrir el reporte. El reporte no escribe
    fórmulas propias, así que toda fórmula viene de los datos.
    """
    for hoja in libro.worksheets:
        for fila in hoja.iter_rows():
            for celda in fila:
                if celda.data_type == "f":
                    celda.data_type = "s"


def sin_caracteres_de_control(df: pd.DataFrame) -> pd.DataFrame:
    """Quita de los textos los caracteres de control que openpyxl rechaza.

    Un tabulador vertical o un ``\\x1f`` pegado en un nombre o un diagnóstico (texto copiado
    de otro sistema) hace que openpyxl lance ``IllegalCharacterError`` y no se genera el archivo.
    """

    def limpiar(valor):
        return ILLEGAL_CHARACTERS_RE.sub("", valor) if isinstance(valor, str) else valor

    out = df.rename(columns=limpiar)
    for i, tipo in enumerate(out.dtypes):
        # object en pandas 2, str (StringDtype) en pandas 3; las categorías y los números no cambian
        if pd.api.types.is_object_dtype(tipo) or pd.api.types.is_string_dtype(tipo):
            out.isetitem(i, out.iloc[:, i].map(limpiar))
    return out


def _hoja(writer: pd.ExcelWriter, nombre: str, df: pd.DataFrame, index: bool = True) -> Worksheet:
    datos = sin_caracteres_de_control(df.reset_index() if index else df)
    datos.to_excel(writer, sheet_name=nombre, index=False)
    ws = writer.sheets[nombre]
    _dar_formato(ws, datos)
    return ws


def _hojas(writer: pd.ExcelWriter, nombre: str, df: pd.DataFrame, index: bool = True) -> None:
    """Como ``_hoja``, pero reparte en «Nombre (2)», «Nombre (3)»… lo que no cabe en una hoja.

    Una base real (cientos de miles de pacientes, varios años) supera el millón de consultas:
    el detalle no cabe en una hoja y pandas lanzaba «This sheet is too large!» al final del
    reporte, sin escribir el archivo.
    """
    datos = df.reset_index() if index else df
    por_hoja = FILAS_MAX_HOJA - 1
    for parte, inicio in enumerate(range(0, max(len(datos), 1), por_hoja), start=1):
        _hoja(
            writer,
            nombre if parte == 1 else f"{nombre} ({parte})",
            datos.iloc[inicio : inicio + por_hoja],
            index=False,
        )


def _hoja_resumen(writer: pd.ExcelWriter, res: ResultadoAnalisis) -> None:
    ws = writer.book.create_sheet("Resumen", 0)
    ws["A1"] = "Reporte de costos de atención en salud por EPS"
    ws["A1"].font = Font(bold=True, size=16, color="184F95")
    periodo = res.datos["Fecha_Consulta"]
    ws["A2"] = (
        f"Periodo: {periodo.min():%Y-%m-%d} a {periodo.max():%Y-%m-%d}  ·  "
        f"Generado: {datetime.now(ZONA_REPORTE):%Y-%m-%d %H:%M}"
    )
    ws["A2"].font = Font(italic=True, color="52514E")

    ws["A4"], ws["B4"] = "Indicador", "Valor"
    for c in ws[4][:2]:
        c.fill, c.font = _RELLENO_ENCABEZADO, _FUENTE_ENCABEZADO
    for i, (clave, etiqueta, formato) in enumerate(_KPIS, start=5):
        ws.cell(row=i, column=1, value=etiqueta).border = _BORDE
        celda = ws.cell(row=i, column=2, value=res.kpis[clave])
        celda.number_format, celda.border = formato, _BORDE
    fila = 5 + len(_KPIS)
    ws.cell(row=fila, column=1, value="Gasto concentrado en el 5 % de pacientes más costosos")
    ws.cell(row=fila, column=2, value=res.concentracion_top5).number_format = FORMATO_PCT
    for nombre, etiqueta in (("Costo_Total", "costo"), ("Consultas", "consultas")):
        pron = res.pronostico.get(nombre)
        if pron is None or pron.mape_modelo is None:
            continue
        for texto, valor in (
            (f"Error del pronóstico de {etiqueta} (MAPE, backtest)", pron.mape_modelo),
            (f"Error del ingenuo estacional de {etiqueta} (MAPE)", pron.mape_ingenuo),
        ):
            fila += 1
            ws.cell(row=fila, column=1, value=texto)
            ws.cell(row=fila, column=2, value=valor).number_format = FORMATO_PCT
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 22

    hoja_eps = writer.sheets["Por EPS"]
    n = len(res.por_eps)
    barras = BarChart()
    barras.type = "bar"
    barras.title = "Costo total por EPS"
    barras.style = 10
    barras.add_data(Reference(hoja_eps, min_col=4, min_row=1, max_row=n + 1), titles_from_data=True)
    barras.set_categories(Reference(hoja_eps, min_col=1, min_row=2, max_row=n + 1))
    barras.legend = None
    barras.height, barras.width = 8, 16
    ws.add_chart(barras, "D4")

    hoja_mes = writer.sheets["Tendencia Mensual"]
    m = len(res.mensual)
    linea = LineChart()
    linea.title = "Costo total mensual"
    linea.style = 12
    linea.add_data(Reference(hoja_mes, min_col=3, min_row=1, max_row=m + 1), titles_from_data=True)
    linea.add_data(Reference(hoja_mes, min_col=6, min_row=1, max_row=m + 1), titles_from_data=True)
    linea.set_categories(Reference(hoja_mes, min_col=1, min_row=2, max_row=m + 1))
    linea.height, linea.width = 8, 16
    ws.add_chart(linea, "D21")


def generar_excel(res: ResultadoAnalisis, ruta: Path) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    detalle = res.datos.drop(columns=["Mes"]).sort_values("Fecha_Consulta")
    with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
        _hoja(writer, "Por EPS", res.por_eps)
        _hoja(writer, "Por Diagnóstico", res.por_diagnostico)
        _hoja(writer, "Tendencia Mensual", res.mensual)
        if res.pronostico:
            _hoja(writer, "Pronóstico", tabla_pronostico(res.pronostico))
        _hoja(writer, "Grupo Etario", res.por_grupo_etario)
        _hoja(writer, "Tipo de Atención", res.por_tipo_atencion)
        _hoja(writer, "Matriz EPS x Dx", res.matriz_eps_dx)
        _hoja(writer, "Top Medicamentos", res.medicamentos)
        _hojas(writer, "Consultas Atípicas", res.atipicos, index=False)
        _hojas(writer, "Pacientes Alto Costo", res.alto_costo, index=False)
        if not res.estratos.empty:
            _hoja(writer, "Pirámide de Riesgo", res.piramide)
            if not res.validacion_riesgo.empty:
                ws = writer.sheets["Pirámide de Riesgo"]
                fila = len(res.piramide) + 4
                ws.cell(row=fila - 1, column=1, value="Validación prospectiva: gasto del periodo siguiente")
                ws.cell(row=fila - 1, column=1).font = Font(bold=True)
                validacion = res.validacion_riesgo.reset_index()
                validacion.to_excel(writer, sheet_name="Pirámide de Riesgo", startrow=fila - 1, index=False)
                for celda in ws[fila]:
                    celda.fill, celda.font = _RELLENO_ENCABEZADO, _FUENTE_ENCABEZADO
                for gasto, razon in ws.iter_rows(
                    min_row=fila + 1, max_row=fila + len(validacion), min_col=3, max_col=4
                ):
                    gasto.number_format, razon.number_format = FORMATO_COP, '0.00"x"'
            estratos = res.estratos.assign(Cronicas=res.estratos["Cronicas"].map(", ".join))
            _hojas(writer, "Pacientes por Riesgo", estratos)
        _hojas(writer, "Detalle", detalle, index=False)
        _hoja_resumen(writer, res)
        # La matriz es de costos aunque sus columnas sean nombres de EPS
        ws = writer.sheets["Matriz EPS x Dx"]
        for fila in ws.iter_rows(min_row=2, min_col=2):
            for c in fila:
                c.number_format = FORMATO_COP
        textos_literales(writer.book)
    return ruta


class ExportadorExcel:
    """Puerto ExportadorReporte: libro Excel con resumen ejecutivo y una hoja por indicador."""

    nombre = "Excel"

    def exportar(self, res: ResultadoAnalisis, carpeta: Path) -> list[Path]:
        return [generar_excel(res, carpeta / "reporte_eps.xlsx")]
