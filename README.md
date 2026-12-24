<div align="center">

# 🏥 EPS Analytics

**Análisis de costos de atención en salud por EPS en Colombia**
ETL desde SQL Server o SQLite · KPIs y estadística · pirámide de riesgo · pronóstico · reporte Excel automatizado · dashboard interactivo

[![CI](https://github.com/zemogc/AnalisisDatosEps/actions/workflows/ci.yml/badge.svg)](https://github.com/zemogc/AnalisisDatosEps/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-2.x-150458?logo=pandas&logoColor=white)
![SQL Server](https://img.shields.io/badge/SQL%20Server-T--SQL-CC2927?logo=microsoftsqlserver&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?logo=sqlalchemy&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-interactivo-3F4F75?logo=plotly&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-122%20passed-2ea44f)
![Coverage](https://img.shields.io/badge/coverage-98%25-2ea44f)
![License](https://img.shields.io/badge/license-MIT-blue)

<img src="docs/images/dashboard_resumen.png" alt="Dashboard: vista de resumen" width="100%">

</div>

---

## Tabla de contenido

- [Sobre el proyecto](#sobre-el-proyecto)
- [Funcionalidades](#funcionalidades)
- [Hallazgos con los datos de demostración](#hallazgos-con-los-datos-de-demostración)
- [Capturas](#capturas)
- [Arquitectura](#arquitectura)
- [Modelo de datos](#modelo-de-datos)
- [Inicio rápido](#inicio-rápido)
- [Conexión a SQL Server](#conexión-a-sql-server)
- [Línea de comandos](#línea-de-comandos)
- [Reporte Excel](#reporte-excel)
- [Decisiones técnicas](#decisiones-técnicas)
- [Calidad y pruebas](#calidad-y-pruebas)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Hoja de ruta](#hoja-de-ruta)

## Sobre el proyecto

Las EPS (Entidades Promotoras de Salud) administran la atención de millones de afiliados en
Colombia, y entender **dónde se concentra el gasto** es clave para la gestión del riesgo en salud:
qué diagnósticos pesan más, qué poblaciones consumen más recursos, cómo cambia la demanda a lo largo
del año y qué casos se salen de lo esperado.

Este proyecto nació como trabajo universitario: tres scripts que consultaban SQL Server, calculaban
un promedio y exportaban dos gráficos. Esta versión lo convierte en un **sistema de análisis
completo y probado**:

- un **paquete Python instalable** con CLI,
- un **modelo relacional** en T-SQL con restricciones, índices y vistas analíticas,
- un **generador de datos sintéticos** realista para trabajar sin datos sensibles,
- un **motor de indicadores** con funciones puras y probadas,
- una **pirámide de riesgo** explicable, validada de forma prospectiva,
- un **modelo de pronóstico** de costo y consultas, validado con backtest,
- un **reporte Excel** listo para gerencia y un **dashboard web** con filtros.

> [!NOTE]
> Todos los datos del repositorio son **sintéticos**. Ningún registro corresponde a una persona real.

## Funcionalidades

| Módulo | Qué hace |
|---|---|
| **Acceso a datos** | SQLAlchemy 2.0. El mismo código funciona con **SQL Server** (pyodbc) en producción y **SQLite** en local o en pruebas. |
| **Datos sintéticos** | 8 EPS con su participación de mercado, régimen contributivo/subsidiado, 10 ciudades, 12 diagnósticos CIE-10 con prevalencia según edad y sexo, condiciones crónicas que persisten en cada paciente, estacionalidad de lluvias, medicamentos por diagnóstico y eventos de alto costo. Usa una semilla, así que siempre produce los mismos datos. |
| **Indicadores** | KPIs globales; resúmenes por EPS, diagnóstico (Pareto), grupo etario × sexo y tipo de atención; tendencia mensual con media móvil; matriz EPS × diagnóstico; top de medicamentos; consultas atípicas (Tukey en escala log); pacientes de alto costo; concentración del gasto. |
| **Pirámide de riesgo** | Clasifica a cada paciente en 3 niveles (promoción y prevención, gestión de enfermedad, gestión de caso) con un puntaje explicable: edad, condiciones crónicas, multimorbilidad, urgencias, frecuencia de uso y gasto. Cada paciente lleva la lista de factores que explican su nivel. Se valida estratificando con un periodo y midiendo el gasto del siguiente. |
| **Pronóstico** | Costo y consultas de los próximos meses con intervalos del 90 %. El costo se modela como frecuencia × severidad: consultas con tendencia y estacionalidad, y costo promedio con tendencia robusta (Huber). Se valida con un backtest frente al ingenuo estacional. |
| **Reporte Excel** | 14 hojas con formato de moneda, encabezados, filtros, paneles congelados y **gráficos nativos de Excel**. |
| **Gráficos** | 8 PNG listos para presentaciones, con una paleta validada para daltonismo, sin doble eje y con etiquetas directas. |
| **Dashboard** | Streamlit + Plotly: filtros por periodo, EPS, régimen, tipo de atención, sexo y edad; 7 pestañas, entre ellas una de pronóstico con horizonte ajustable; descarga en CSV/Excel. |
| **SQL** | Esquema, vistas (`vw_CostoConsulta`, `vw_ResumenEPS`) y consultas analíticas con funciones de ventana (Pareto, `LAG`, top 1 %). |

## Hallazgos con los datos de demostración

Con la base por defecto (2.000 pacientes, 11.389 consultas, 2024-2025):

- 💰 **Costo total: $ 1.574 millones**, con un costo mediano por consulta de $ 91.700 y uno promedio
  de $ 138.246. La diferencia entre ambos muestra una distribución con cola larga.
- 📊 **Tres diagnósticos concentran el 53 % del gasto**: infección respiratoria aguda (23 %),
  hipertensión (17 %) y diabetes tipo 2 (13 %).
- 🔺 **El 9,6 % de los pacientes (nivel 3 de la pirámide de riesgo) genera el 28 % del gasto.** El
  puntaje es predictivo: calculado solo con 2024, los pacientes de nivel 3 **gastaron 3,7 veces más
  en 2025** que los de nivel 1.
- 👴 **Un paciente de 60 años o más cuesta 2,6 veces más** que uno de 18 a 29 años
  ($ 1,46 M frente a $ 0,56 M).
- 🎯 **El 5 % de los pacientes más costosos genera el 23 % del gasto**, y **17 consultas atípicas
  (0,15 %) suman el 6,9 %** del costo total.
- 🌧️ **Las consultas por infección respiratoria se duplican** en abril-mayo y octubre-noviembre,
  las dos temporadas de lluvias.
- 🚑 **Urgencias** representa el 13 % de las consultas pero el **30 % del costo**.
- 🔮 **Costo esperado para enero-junio de 2026: $ 379 millones.** En el backtest de 6 meses, el modelo
  se equivoca en promedio un **5,5 %**, frente a un 7,5 % del ingenuo estacional.

## Capturas

### Dashboard interactivo

| Comparativo por EPS | Diagnósticos |
|---|---|
| ![EPS](docs/images/dashboard_eps.png) | ![Diagnósticos](docs/images/dashboard_diagnosticos.png) |

| Pirámide de riesgo | Pronóstico |
|---|---|
| ![Pirámide de riesgo](docs/images/dashboard_riesgo.png) | ![Pronóstico](docs/images/dashboard_pronostico.png) |

### Gráficos del reporte (`eps-analytics report`)

<p align="center">
  <img src="docs/images/costo_por_diagnostico.png" alt="Pareto de costos por diagnóstico" width="49%">
  <img src="docs/images/costo_por_eps.png" alt="Costo total por EPS" width="49%">
</p>
<p align="center">
  <img src="docs/images/tendencia_mensual.png" alt="Tendencia mensual" width="49%">
  <img src="docs/images/costo_grupo_etario_sexo.png" alt="Costo por grupo etario y sexo" width="49%">
</p>
<p align="center">
  <img src="docs/images/pronostico_mensual.png" alt="Pronóstico mensual de consultas y costo" width="49%">
  <img src="docs/images/piramide_riesgo.png" alt="Pirámide de riesgo" width="49%">
</p>
<p align="center">
  <img src="docs/images/heatmap_eps_diagnostico.png" alt="Heatmap EPS por diagnóstico" width="49%">
  <img src="docs/images/distribucion_costos.png" alt="Distribución de costos" width="49%">
</p>

## Arquitectura

Arquitectura hexagonal (puertos y adaptadores). El núcleo no sabe si los datos vienen de SQL Server,
de SQLite o de un generador, ni si el resultado termina en Excel, en PNG o en el dashboard.

```mermaid
flowchart LR
    subgraph Entrada["Adaptadores de entrada"]
        CLI[cli.py<br/>seed · report · dashboard]
        DASH[dashboard/app.py<br/>Streamlit + Plotly]
    end
    subgraph Hexagono["Núcleo"]
        subgraph APP["aplicacion/"]
            UC[casos_uso.py<br/>PoblarBaseDemo · AnalizarCostos<br/>GenerarReporte · CargarDatosTablero]
            PT{{puertos.py<br/>RepositorioAtenciones<br/>GeneradorDatos · ExportadorReporte}}
        end
        subgraph DOM["dominio/"]
            IND[indicadores.py<br/>KPIs y agregaciones]
            RIE[riesgo.py<br/>pirámide de riesgo]
            PRO[pronostico.py<br/>frecuencia × severidad]
        end
    end
    subgraph Salida["Adaptadores de salida"]
        SQL[(persistencia.py<br/>SQL Server · SQLite)]
        SIN[sinteticos.py<br/>generador reproducible]
        XLS[reportes/excel.py<br/>14 hojas]
        PNG[reportes/graficos.py<br/>8 PNG]
    end
    CLI & DASH --> UC
    UC --> IND
    IND --> RIE & PRO
    UC --> PT
    SQL & SIN & XLS & PNG -. implementan .-> PT
    CT[contenedor.py<br/>raíz de composición] -. conecta .-> UC
```

| Capa | Qué contiene | Puede depender de |
|------|--------------|-------------------|
| `dominio/` | Indicadores, riesgo y pronóstico: funciones puras `DataFrame → DataFrame` | biblioteca estándar, numpy, pandas |
| `aplicacion/` | Casos de uso y puertos (`Protocol`) | `dominio/` |
| `adaptadores/` | Base de datos, generador sintético, Excel, PNG, formato es-CO y CLI | todo lo anterior |
| `contenedor.py` | Único punto que elige qué adaptador implementa cada puerto | todo |

Las reglas no dependen de la disciplina: [`tests/test_arquitectura.py`](tests/test_arquitectura.py)
lee los `import` de cada módulo y falla si el dominio toca SQLAlchemy, openpyxl, matplotlib o
Streamlit, o si la aplicación importa un adaptador. Los casos de uso se prueban con un repositorio
en memoria ([`tests/test_casos_uso.py`](tests/test_casos_uso.py)), sin base de datos.

**Agregar un adaptador.** Un exportador a PDF o un repositorio sobre una API solo necesita
implementar los métodos del puerto y registrarse en `contenedor.py`; ni el dominio ni los casos de
uso cambian.

## Modelo de datos

```mermaid
erDiagram
    Pacientes ||--o{ ConsultasMedicas : tiene
    ConsultasMedicas ||--o{ Medicamentos : formula
    Pacientes {
        int ID_Paciente PK
        nvarchar Nombre
        int Edad "CHECK 0-120"
        char Sexo "CHECK F/M"
        nvarchar EPS
        nvarchar Regimen "Contributivo/Subsidiado"
        nvarchar Ciudad
    }
    ConsultasMedicas {
        int ID_Consulta PK
        int ID_Paciente FK
        date Fecha_Consulta
        nvarchar Tipo_Atencion
        varchar Codigo_CIE10
        nvarchar Diagnostico
        decimal Costo
    }
    Medicamentos {
        int ID_Medicamento PK
        int ID_Consulta FK
        nvarchar Nombre_Medicamento
        int Cantidad
        decimal Costo
    }
```

Los scripts de [`sql/`](sql/) crean la base, las vistas analíticas y un conjunto de consultas de
referencia en T-SQL.

## Inicio rápido

### Opción A: Docker con SQL Server real (un solo comando)

```bash
git clone https://github.com/zemogc/AnalisisDatosEps.git
cd AnalisisDatosEps
docker compose up --build     # SQL Server 2022 + esquema T-SQL + datos + dashboard
```

Abre <http://localhost:8501>. Compose hace todo el recorrido:

1. Levanta SQL Server 2022.
2. Ejecuta `sql/01_schema.sql` y `sql/02_vistas.sql`, solo la primera vez.
3. Carga los datos de demostración.
4. Inicia el dashboard.

Los datos persisten en un volumen. Para generar el reporte contra SQL Server:

```bash
docker compose run --rm app eps-analytics report -o /app/output   # queda en ./output
```

### Opción B: Python local con SQLite

Requisitos: **Python 3.10 o superior**. No necesitas SQL Server.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt

eps-analytics seed        # crea data/eps_demo.db con datos sintéticos
eps-analytics report      # genera output/reporte_eps.xlsx y output/graficos/*.png
eps-analytics dashboard   # abre http://localhost:8501
```

> [!TIP]
> El dashboard crea la base de demostración por sí solo si no existe, así que
> `streamlit run dashboard/app.py` también funciona directamente.

## Conexión a SQL Server

1. Crea el esquema y las vistas:

   ```bash
   sqlcmd -S localhost -E -i sql/01_schema.sql
   sqlcmd -S localhost -E -i sql/02_vistas.sql
   ```

2. Instala el driver de Python y apunta la aplicación a tu servidor:

   ```bash
   pip install -e ".[sqlserver]"
   ```

   ```powershell
   # PowerShell, con autenticación de Windows
   $env:EPS_DB_URL = "mssql+pyodbc://@localhost/ProyectoEPS?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes"
   ```

3. Carga datos de prueba con `eps-analytics seed`, o usa tus propios datos, y genera el reporte
   con `eps-analytics report`.

En [`.env.example`](.env.example) están todas las variables reconocidas.

> [!IMPORTANT]
> Usa **ODBC Driver 17 o 18 for SQL Server**. El driver heredado de Windows (`SQL Server`) no es
> compatible con SQLAlchemy 2.

Si las tablas ya existen (creadas con los scripts T-SQL), `seed` las llena sin recrearlas. Así
se conservan las restricciones `CHECK`, los índices y las vistas. Con `--reset` reemplaza los
datos sin tocar el DDL.

## Línea de comandos

```text
eps-analytics [-v] {seed,report,dashboard}

seed       Genera datos sintéticos y los carga en la base
           --pacientes N   (2000)   --seed N (42)
           --desde AAAA-MM-DD       --hasta AAAA-MM-DD
           --reset         elimina y recrea las tablas

report     Calcula los indicadores y genera el Excel y los gráficos
           -o, --output CARPETA     (./output)

dashboard  Inicia el dashboard de Streamlit
           --port N        (8501)
```

Ejemplo de salida:

```text
$ eps-analytics report
00:12:03 INFO    Pacientes: 2.000 | Consultas: 11.389
00:12:03 INFO    Costo total: $ 1.574.488.300 | Promedio/consulta: $ 138.246 | Mediana/consulta: $ 91.700
00:12:03 INFO    El 5 % de pacientes más costosos concentra 23,2 % del gasto
00:12:03 INFO    Consultas atípicas detectadas: 17
00:12:03 INFO    Pirámide de riesgo: nivel 3 = 9,6 % de los pacientes y 28,2 % del gasto
00:12:03 INFO    Costo pronosticado próximos 6 meses: $ 378.972.864
00:12:03 INFO    Backtest costo: MAPE 5,5 % (ingenuo estacional 7,5 %)
00:12:07 INFO    Excel: output/reporte_eps.xlsx
```

## Reporte Excel

| Hoja | Contenido |
|---|---|
| **Resumen** | KPIs, concentración del gasto y gráficos nativos (barras por EPS, línea mensual) |
| Por EPS | Pacientes, consultas, costo total, promedio, mediana, costo por paciente y participación |
| Por Diagnóstico | Ranking por código CIE-10 con participación acumulada (Pareto) |
| Tendencia Mensual | Consultas, costo, variación mensual y media móvil de 3 meses |
| Pronóstico | Consultas y costo esperados con límites inferior y superior (90 %) |
| Grupo Etario | Costos por grupo etario y sexo |
| Tipo de Atención | Medicina general, especialista y urgencias |
| Matriz EPS x Dx | Costo promedio por consulta para cada combinación |
| Top Medicamentos | Formulaciones, unidades, costo total y unitario |
| Consultas Atípicas | Consultas que superan el umbral de Tukey |
| Pacientes Alto Costo | Percentil 99 de gasto acumulado |
| Pirámide de Riesgo | Pacientes y gasto por nivel, más la validación prospectiva |
| Pacientes por Riesgo | Puntaje, nivel y factores explicativos de cada paciente |
| Detalle | Una fila por consulta, con filtros. Lo que no cabe en una hoja (más de 1.048.575 filas) sigue en «Detalle (2)», «Detalle (3)»…; igual en las otras hojas por consulta o paciente |

## Decisiones técnicas

- **Corrección del JOIN original.** La consulta inicial unía `Medicamentos` directamente con las
  consultas. Eso **duplicaba el costo de la consulta por cada medicamento** y **descartaba las
  consultas sin fórmula**. Ahora los medicamentos se agregan en una subconsulta antes del `LEFT JOIN`.
  Una prueba de regresión (`test_costo_consulta_no_se_duplica`) evita que el error vuelva.
- **Atípicos en escala logarítmica.** Los costos en salud son muy asimétricos. Con el criterio de
  Tukey sobre valores lineales, casi toda consulta de urgencias saldría como atípica. Sobre
  `log(costo)` con k = 3 se detectan los eventos realmente excepcionales.
- **Pronóstico como frecuencia × severidad.** Con solo 24 meses, un modelo con un efecto por mes
  toma un evento de alto costo aislado como si fuera "estacionalidad". Modelar el costo total
  directamente con efectos mensuales no mejora al ingenuo estacional (7,6 % frente a 7,5 % de
  MAPE). Separar el volumen, que sí es estacional, del costo promedio, que se proyecta con una
  tendencia robusta, bajó el error a 5,5 %. Los intervalos se calculan en escala logarítmica, así
  que son asimétricos y nunca negativos.
- **Riesgo explicable antes que una caja negra.** Un puntaje por reglas, con factores legibles, se
  puede auditar y discutir con el equipo médico. Su utilidad se comprueba con una validación
  prospectiva sin fuga de información: se estratifica con la primera mitad del periodo y se mide el
  gasto de la segunda.
- **Mediana junto a la media.** Con colas largas, la media sola engaña, así que el reporte muestra
  ambas.
- **Funciones puras.** El dominio (`dominio/indicadores.py`, `riesgo.py`, `pronostico.py`) no hace E/S, lo que permite probarlo con DataFrames pequeños
  calculados a mano.
- **Un motor, dos bases, verificado en ambas.** SQLAlchemy Core define el esquema una sola vez.
  SQLite permite ejecutar las pruebas sin infraestructura. Las pruebas de integración corren
  contra SQL Server 2022 en Docker y comprueban que **los KPIs son idénticos en los dos motores**
  y que las restricciones `CHECK` del T-SQL se aplican. La vista `vw_ResumenEPS` y el Pareto en
  T-SQL coinciden al peso con el cálculo en Python.
- **Visualización responsable.** La paleta está validada para daltonismo. No hay gráficos de doble
  eje: la tendencia usa dos paneles con el eje X compartido. El heatmap usa escala logarítmica para
  que un caso extremo no aplane el resto, y las cifras van en formato colombiano
  (`$ 1.234.567`, `25,3 %`).
- **Datos reproducibles.** Con la misma semilla se obtienen los mismos datos, lo que permite
  verificar resultados y comparar cambios.

## Calidad y pruebas

```bash
pip install -r requirements-dev.txt
pytest --cov            # 122 pruebas, 98 % de cobertura (otras 2, de integración, se omiten sin SQL Server)
ruff check . && ruff format --check .
```

Las pruebas cubren:

- Integridad referencial y dominios válidos de los datos generados.
- Reproducibilidad con la misma semilla.
- KPIs verificados contra valores calculados a mano.
- Pirámide de riesgo: puntajes calculados a mano, forma de pirámide, validación prospectiva
  monótona sin datos futuros y crónicas con códigos CIE-10 en formato RIPS (`E119`, `I10X`).
- Pronóstico: recuperación exacta de tendencia y estacionalidad conocidas, robustez ante eventos
  extremos, intervalos coherentes y backtest frente al ingenuo estacional en los mismos meses.
- La regresión del JOIN duplicado.
- Contenido y formato del Excel, el reparto en varias hojas de las tablas que no caben en una y
  la generación de los gráficos.
- El flujo completo de la CLI (`seed` → `report`), incluido un esquema existente vacío.
- Casos de uso con dobles en memoria y reglas de dependencia entre capas.
- Integración con SQL Server real (`tests/test_sqlserver.py`): resultados idénticos a SQLite y
  restricciones del esquema. Se activa con `EPS_TEST_MSSQL_URL`; ver el docstring del archivo.

Las capturas de este README se regeneran con
[`scripts/capturar_dashboard.py`](scripts/capturar_dashboard.py), que usa Selenium con Chrome en
modo headless.

## Estructura del proyecto

```text
AnalisisDatosEps/
├── src/eps_analytics/
│   ├── dominio/                # núcleo: sin E/S ni librerías de infraestructura
│   │   ├── indicadores.py      # KPIs y agregaciones (funciones puras)
│   │   ├── riesgo.py           # pirámide de riesgo explicable
│   │   └── pronostico.py       # pronóstico frecuencia × severidad con backtest
│   ├── aplicacion/
│   │   ├── puertos.py          # contratos: repositorio, generador, exportador
│   │   └── casos_uso.py        # poblar base, analizar, generar reporte, cargar tablero
│   ├── adaptadores/
│   │   ├── persistencia.py     # SQLAlchemy: SQL Server y SQLite
│   │   ├── sinteticos.py       # generador de datos realistas
│   │   ├── formato.py          # moneda y porcentajes (es-CO)
│   │   ├── cli.py              # comandos seed / report / dashboard
│   │   └── reportes/
│   │       ├── excel.py        # reporte multi-hoja con gráficos nativos
│   │       └── graficos.py     # gráficos PNG
│   ├── contenedor.py           # raíz de composición
│   └── config.py               # configuración por variables de entorno
├── dashboard/
│   ├── app.py                  # dashboard Streamlit + Plotly
│   └── estilos.css             # tema visual del dashboard
├── sql/                        # esquema, vistas y consultas T-SQL
├── docker/                     # entrypoint e inicialización de SQL Server
├── Dockerfile                  # app + ODBC Driver 18
├── docker-compose.yml          # SQL Server 2022 + init + dashboard
├── tests/                      # pruebas con pytest
├── scripts/                    # utilidades (capturas de pantalla)
├── docs/images/                # imágenes del README
└── pyproject.toml
```

## Hoja de ruta

- [x] Pronóstico del costo mensual con intervalos y backtest.
- [x] Estratificación de pacientes en una pirámide de riesgo con validación prospectiva.
- [ ] Carga incremental desde archivos RIPS.
- [x] Contenedor Docker con SQL Server para un entorno de punta a punta.

## Autor

**Zemog Gomez** · [@zemogc](https://github.com/zemogc)

Distribuido bajo licencia MIT. Ver [LICENSE](LICENSE).
