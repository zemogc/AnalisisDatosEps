from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

from eps_analytics.adaptadores import formato as fmt
from eps_analytics.adaptadores import persistencia as database
from eps_analytics.adaptadores.cli import main
from eps_analytics.adaptadores.reportes import generar_excel, generar_graficos
from eps_analytics.adaptadores.reportes.excel import FORMATO_PCT
from eps_analytics.adaptadores.reportes.graficos import GRAFICOS
from eps_analytics.dominio import pronostico as fc
from eps_analytics.dominio.indicadores import ejecutar_analisis


@pytest.fixture(scope="module")
def resultado(engine):
    return ejecutar_analisis(database.cargar_dataset(engine), database.cargar_medicamentos(engine))


def test_excel_tiene_todas_las_hojas(resultado, tmp_path):
    ruta = generar_excel(resultado, tmp_path / "reporte.xlsx")
    libro = load_workbook(ruta)
    assert libro.sheetnames[0] == "Resumen"
    assert {"Por EPS", "Por Diagnóstico", "Tendencia Mensual", "Detalle"} <= set(libro.sheetnames)
    assert {"Pronóstico", "Pirámide de Riesgo", "Pacientes por Riesgo"} <= set(libro.sheetnames)
    assert len(libro["Resumen"]._charts) == 2
    assert libro["Detalle"].max_row == resultado.kpis["consultas"] + 1


def test_excel_formato_moneda(resultado, tmp_path):
    libro = load_workbook(generar_excel(resultado, tmp_path / "reporte.xlsx"))
    hoja = libro["Por EPS"]
    encabezados = [c.value for c in hoja[1]]
    col = encabezados.index("Costo_Total") + 1
    assert "$" in hoja.cell(row=2, column=col).number_format


def test_excel_reparte_tablas_que_no_caben_en_una_hoja(resultado, tmp_path, monkeypatch):
    # Una hoja de Excel admite 1.048.576 filas; se simula un límite de 200 para no escribir
    # un millón de consultas. pandas aplica el mismo límite y lanza «This sheet is too large!».
    from pandas.io.formats.excel import ExcelFormatter

    from eps_analytics.adaptadores.reportes import excel

    monkeypatch.setattr(ExcelFormatter, "max_rows", 200)
    monkeypatch.setattr(excel, "FILAS_MAX_HOJA", 200, raising=False)
    consultas = int(resultado.kpis["consultas"])
    assert consultas > 2 * 199  # el detalle ocupa al menos tres hojas

    libro = load_workbook(generar_excel(resultado, tmp_path / "reporte.xlsx"))
    detalle = [h for h in libro.sheetnames if h == "Detalle" or h.startswith("Detalle (")]
    assert detalle[:3] == ["Detalle", "Detalle (2)", "Detalle (3)"]
    assert sum(libro[h].max_row - 1 for h in detalle) == consultas
    assert all(libro[h].max_row <= 200 for h in detalle)
    # Cada parte repite el encabezado; ninguna consulta se pierde ni se repite
    assert [c.value for c in libro["Detalle (2)"][1]] == [c.value for c in libro["Detalle"][1]]
    ids = [fila[0] for h in detalle for fila in libro[h].iter_rows(min_row=2, values_only=True)]
    assert len(set(ids)) == consultas
    pacientes = [h for h in libro.sheetnames if h.startswith("Pacientes por Riesgo")]
    assert sum(libro[h].max_row - 1 for h in pacientes) == resultado.kpis["pacientes"]


def test_graficos_se_generan(resultado, tmp_path):
    rutas = generar_graficos(resultado, tmp_path)
    assert {r.name for r in rutas} == set(GRAFICOS)
    assert all(r.stat().st_size > 10_000 for r in rutas)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (1_234_567, "$ 1.234.567"),
        (0, "$ 0"),
    ],
)
def test_formato_cop(valor, esperado):
    assert fmt.cop(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (1_720_000_000, "$ 1,72 MM"),
        (85_300_000, "$ 85,3 M"),
        (95_400, "$ 95 mil"),
        (500, "$ 500"),
    ],
)
def test_formato_cop_compacto(valor, esperado):
    assert fmt.cop_compacto(valor) == esperado


def test_formato_porcentaje():
    assert fmt.porcentaje(0.2534) == "25,3 %"


def test_cli_seed_y_report(tmp_path, monkeypatch):
    monkeypatch.setenv("EPS_DB_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setenv("EPS_OUTPUT_DIR", str(tmp_path / "salida"))
    assert main(["seed", "--pacientes", "80", "--desde", "2024-01-01", "--hasta", "2024-06-30"]) == 0
    # Sin --reset no sobrescribe una base existente
    assert main(["seed", "--pacientes", "80"]) == 1
    assert main(["report"]) == 0
    assert (tmp_path / "salida" / "reporte_eps.xlsx").exists()
    assert len(list((tmp_path / "salida" / "graficos").glob("*.png"))) == len(GRAFICOS)


def test_cli_report_sin_base(tmp_path, monkeypatch):
    monkeypatch.setenv("EPS_DB_URL", f"sqlite:///{(tmp_path / 'vacia.db').as_posix()}")
    assert main(["report", "-o", str(tmp_path)]) == 1


def test_cli_seed_respeta_esquema_existente_vacio(tmp_path, monkeypatch):
    """Caso SQL Server: las tablas ya las creó sql/01_schema.sql y están vacías."""
    url = f"sqlite:///{(tmp_path / 'esquema.db').as_posix()}"
    monkeypatch.setenv("EPS_DB_URL", url)
    eng = database.get_engine(url)
    database.crear_esquema(eng)
    assert main(["report", "-o", str(tmp_path)]) == 1  # tablas vacías: error claro, no excepción
    assert main(["seed", "--pacientes", "50", "--desde", "2024-01-01", "--hasta", "2024-06-30"]) == 0
    assert database.tiene_datos(eng)
    assert (
        main(["seed", "--reset", "--pacientes", "40", "--desde", "2024-01-01", "--hasta", "2024-06-30"]) == 0
    )
    eng.dispose()


def test_histograma_de_costos_cuenta_una_consulta_gratuita(tmp_path, monkeypatch):
    """CK_Consultas_Costo permite costo 0; con log10(0) el histograma quedaba vacío."""
    from datetime import date

    import matplotlib.pyplot as plt

    from eps_analytics.adaptadores import sinteticos as synthetic
    from eps_analytics.adaptadores.reportes import graficos as charts

    t = synthetic.generar_datos(n_pacientes=300, seed=7, inicio=date(2024, 1, 1), fin=date(2024, 12, 31))
    c = t["ConsultasMedicas"]
    sin_formula = ~c["ID_Consulta"].isin(t["Medicamentos"]["ID_Consulta"])
    c.loc[c.index[sin_formula][0], "Costo"] = 0.0
    eng = database.get_engine("sqlite:///:memory:")
    database.crear_esquema(eng)
    database.cargar_tablas(eng, t)
    res = ejecutar_analisis(database.cargar_dataset(eng), database.cargar_medicamentos(eng))
    eng.dispose()

    figuras = []
    monkeypatch.setattr(charts, "_guardar", lambda fig, ruta: figuras.append(fig) or ruta)
    charts.grafico_distribucion(res, tmp_path / "d.png")
    contadas = sum(b.get_height() for b in figuras[0].axes[0].containers[0])
    plt.close("all")
    # Tolerancia de 1: np.logspace puede dejar fuera el mínimo o el máximo por redondeo
    assert contadas >= len(res.datos) - 1


def _resultado_de(tablas_modificadas):
    eng = database.get_engine("sqlite:///:memory:")
    database.crear_esquema(eng)
    database.cargar_tablas(eng, tablas_modificadas)
    res = ejecutar_analisis(database.cargar_dataset(eng), database.cargar_medicamentos(eng))
    eng.dispose()
    return res


def _figura_de(grafico, res, tmp_path, monkeypatch):
    """Ejecuta un gráfico sin guardarlo y devuelve la figura; los RuntimeWarning fallan la prueba."""
    import warnings

    from eps_analytics.adaptadores.reportes import graficos as charts

    figuras = []
    monkeypatch.setattr(charts, "_guardar", lambda fig, ruta: figuras.append(fig) or ruta)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        getattr(charts, grafico)(res, tmp_path / "g.png")
    return figuras[0]


def test_heatmap_colorea_una_celda_con_promedio_cero(tablas, tmp_path, monkeypatch):
    """Un diagnóstico atendido gratis en una EPS: log10(0) = -inf dejaba la celda en blanco (sin datos)."""
    import matplotlib.pyplot as plt
    import numpy as np

    t = {nombre: df.copy() for nombre, df in tablas.items()}
    c = t["ConsultasMedicas"]
    eps = c["ID_Paciente"].map(t["Pacientes"].set_index("ID_Paciente")["EPS"])
    dx, eps_0 = c["Diagnostico"].iloc[0], eps.iloc[0]
    gratis = (c["Diagnostico"] == dx) & (eps == eps_0)
    c.loc[gratis, "Costo"] = 0.0
    meds = t["Medicamentos"]
    t["Medicamentos"] = meds[~meds["ID_Consulta"].isin(c.loc[gratis, "ID_Consulta"])]
    res = _resultado_de(t)
    assert res.matriz_eps_dx.loc[dx, eps_0] == 0

    ax = _figura_de("grafico_heatmap", res, tmp_path, monkeypatch).axes[0]
    en_blanco = np.ma.count_masked(ax.images[0].get_array())
    textos = [texto.get_text() for texto in ax.texts]
    plt.close("all")
    # Solo quedan en blanco las combinaciones sin consultas; la celda gratuita muestra su valor
    assert en_blanco == res.matriz_eps_dx.isna().to_numpy().sum()
    assert "0" in textos


def test_heatmap_con_costos_en_rango_estrecho_tiene_escala(tablas, tmp_path, monkeypatch):
    """Tarifas planas (135-210 mil): ninguna marca fija caía en el rango: escala de color vacía."""
    import matplotlib.pyplot as plt

    t = {nombre: df.copy() for nombre, df in tablas.items()}
    c = t["ConsultasMedicas"]
    c["Costo"] = 120_000.0 + (c["ID_Consulta"] % 7) * 15_000
    t["Medicamentos"] = t["Medicamentos"].iloc[0:0]
    res = _resultado_de(t)

    fig = _figura_de("grafico_heatmap", res, tmp_path, monkeypatch)
    marcas = [m.get_text() for m in fig.axes[1].get_yticklabels()]
    plt.close("all")
    assert len(marcas) >= 2
    assert all(m.startswith("$ ") for m in marcas)


def test_piramide_con_un_nivel_sin_pacientes(tablas, tmp_path, monkeypatch):
    """Población joven sin crónicos ni urgencias: nadie llega al nivel 3 y el reporte fallaba (NaN)."""
    import matplotlib.pyplot as plt

    from eps_analytics.dominio import riesgo

    t = {nombre: df.copy() for nombre, df in tablas.items()}
    t["Pacientes"]["Edad"] = 22
    c = t["ConsultasMedicas"]
    c["Codigo_CIE10"], c["Diagnostico"], c["Tipo_Atencion"] = "J06.9", "Infección respiratoria", "Consulta"
    res = _resultado_de(t)
    assert res.piramide.loc[riesgo.NIVELES[-1], "Pacientes"] == 0

    ax = _figura_de("grafico_piramide", res, tmp_path, monkeypatch).axes[0]
    etiquetas = [e.get_text() for e in ax.get_yticklabels()]
    plt.close("all")
    assert etiquetas[-1] == f"{riesgo.NIVELES[-1]}\nsin pacientes"
    assert "por paciente" in etiquetas[0]


def test_excel_no_convierte_textos_en_formulas(engine, tmp_path):
    """Un texto de la base que empieza con "=" se exporta como texto, no como fórmula ejecutable."""
    consultas = database.cargar_dataset(engine)
    primera = consultas.index[0]
    consultas.loc[primera, "Nombre"] = '=HYPERLINK("http://ejemplo.invalid","Ver historia")'
    consultas.loc[primera, "Diagnostico"] = "=1+1"
    res = ejecutar_analisis(consultas, database.cargar_medicamentos(engine))
    libro = load_workbook(generar_excel(res, tmp_path / "reporte.xlsx"))

    formulas = [
        (h.title, c.coordinate) for h in libro for fila in h.iter_rows() for c in fila if c.data_type == "f"
    ]
    assert formulas == []
    textos = {c.value for fila in libro["Detalle"].iter_rows(min_row=2) for c in fila}
    assert {"=1+1", '=HYPERLINK("http://ejemplo.invalid","Ver historia")'} <= textos


def test_cli_report_con_pacientes_sin_consultas(tablas, tmp_path, monkeypatch):
    """Pacientes cargados pero ninguna consulta: error claro en vez de un ValueError de NaT."""
    url = f"sqlite:///{(tmp_path / 'sin_consultas.db').as_posix()}"
    monkeypatch.setenv("EPS_DB_URL", url)
    eng = database.get_engine(url)
    database.crear_esquema(eng)
    vacias = {
        "ConsultasMedicas": tablas["ConsultasMedicas"].iloc[0:0],
        "Medicamentos": tablas["Medicamentos"].iloc[0:0],
    }
    database.cargar_tablas(eng, {**tablas, **vacias})
    eng.dispose()
    assert main(["report", "-o", str(tmp_path / "salida")]) == 1
    assert not (tmp_path / "salida" / "reporte_eps.xlsx").exists()


def test_excel_quita_caracteres_de_control(engine, tmp_path):
    """Un tabulador vertical o un \\x1f pegados en un texto hacían fallar openpyxl (IllegalCharacterError)."""
    consultas = database.cargar_dataset(engine)
    primera = consultas.index[0]
    consultas.loc[primera, "Diagnostico"] = "Lumbalgia\x0bcrónica"
    consultas.loc[primera, "Nombre"] = "Ana\x1f Ruiz"
    res = ejecutar_analisis(consultas, database.cargar_medicamentos(engine))
    libro = load_workbook(generar_excel(res, tmp_path / "reporte.xlsx"))
    textos = {c.value for fila in libro["Detalle"].iter_rows(min_row=2) for c in fila}
    assert {"Lumbalgiacrónica", "Ana Ruiz"} <= textos
    assert "Lumbalgiacrónica" in {c.value for c in libro["Por Diagnóstico"]["B"]}


def _filas_resumen(ruta):
    hoja = load_workbook(ruta)["Resumen"]
    return {
        fila[0].value: fila[1]
        for fila in hoja.iter_rows(min_row=5, max_col=2)
        if isinstance(fila[0].value, str)
    }


def test_resumen_muestra_el_error_del_backtest(resultado, tmp_path):
    # El MAPE del modelo junto al del ingenuo estacional es lo que dice si el pronóstico sirve;
    # con solo 12 meses de datos el reporte de prueba nunca llegaba a escribir esas filas.
    idx = pd.date_range("2023-01-01", periods=30, freq="MS")
    consultas = 100.0 + 10.0 * idx.month + np.arange(30)
    mensual = pd.DataFrame({"Consultas": consultas, "Costo_Total": consultas * 50_000.0}, index=idx)
    pron = fc.pronosticar_mensual(mensual, horizonte=6)
    pron["Costo_Total"].mape_modelo = None  # costo sin backtest: sus filas no se escriben

    filas = _filas_resumen(generar_excel(replace(resultado, pronostico=pron), tmp_path / "r.xlsx"))
    modelo = filas["Error del pronóstico de consultas (MAPE, backtest)"]
    ingenuo = filas["Error del ingenuo estacional de consultas (MAPE)"]
    assert modelo.value == pytest.approx(pron["Consultas"].mape_modelo)
    assert ingenuo.value == pytest.approx(pron["Consultas"].mape_ingenuo)
    assert modelo.number_format == ingenuo.number_format == FORMATO_PCT
    assert not any("de costo" in texto for texto in filas)


def test_resumen_fecha_de_generacion_en_hora_de_colombia(resultado, tmp_path, monkeypatch):
    # El contenedor corre en UTC: a las 9:30 p. m. del 31 de diciembre en Bogotá (02:30 UTC del
    # 1 de enero) el reporte decía «Generado: 2027-01-01 02:30», un año y cinco horas de más.
    from datetime import datetime, timezone

    from eps_analytics.adaptadores.reportes import excel

    instante = datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)

    class RelojUTC(datetime):
        @classmethod
        def now(cls, tz=None):
            return instante.replace(tzinfo=None) if tz is None else instante.astimezone(tz)

    monkeypatch.setattr(excel, "datetime", RelojUTC)
    libro = load_workbook(generar_excel(resultado, tmp_path / "r.xlsx"))
    assert libro["Resumen"]["A2"].value.endswith("Generado: 2026-12-31 21:30")
