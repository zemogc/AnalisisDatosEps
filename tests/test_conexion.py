"""La URL de conexión que se muestra en los logs no expone la contraseña."""

import logging
import warnings
from urllib.parse import quote_plus

import pytest

from eps_analytics import cli, database

CLAVE = "Clave#Secreta-2026"


@pytest.mark.parametrize(
    "url",
    [
        # Forma recomendada por SQLAlchemy para cadenas ODBC completas
        "mssql+pyodbc:///?odbc_connect="
        + quote_plus(
            f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=srv;DATABASE=ProyectoEPS;UID=sa;PWD={CLAVE}"
        ),
        # Con llaves (permiten ; en la clave) y en minúsculas
        "mssql+pyodbc:///?odbc_connect="
        + quote_plus(
            f"Driver={{ODBC Driver 18 for SQL Server}};Server=srv;uid=sa;pwd={{{CLAVE};x}}}}y}};Encrypt=no"
        ),
        # PWD en la query: pyodbc lo pasa tal cual a la cadena ODBC
        f"mssql+pyodbc://srv/ProyectoEPS?driver=ODBC+Driver+18+for+SQL+Server&UID=sa&PWD={quote_plus(CLAVE)}",
        f"mssql+pyodbc://sa:{quote_plus(CLAVE)}@srv:1433/ProyectoEPS?driver=ODBC+Driver+18+for+SQL+Server",
    ],
)
def test_url_para_mostrar_oculta_la_clave(url):
    visible = database.url_para_mostrar(url)
    assert "Secreta" not in visible, visible
    assert "srv" in visible  # el resto de la URL sigue sirviendo para saber a dónde se conectó


def test_url_para_mostrar_conserva_lo_demas():
    url = "mssql+pyodbc://@localhost/ProyectoEPS?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes"
    visible = database.url_para_mostrar(url)
    assert "localhost/ProyectoEPS" in visible
    assert "trusted_connection=yes" in visible
    assert database.url_para_mostrar("sqlite:///C:/datos/eps.db") == "sqlite:///C:/datos/eps.db"


def test_seed_no_escribe_la_clave_en_el_log(tmp_path, monkeypatch, caplog):
    # SQLite ignora PWD (con un aviso), pero la URL lo conserva igual que una de SQL Server
    url = f"sqlite:///{(tmp_path / 'eps.db').as_posix()}?PWD={quote_plus(CLAVE)}"
    monkeypatch.setenv("EPS_DB_URL", url)
    with warnings.catch_warnings(), caplog.at_level(logging.INFO, logger="eps_analytics"):
        warnings.simplefilter("ignore")
        assert cli.main(["seed", "--pacientes", "20", "--desde", "2024-01-01", "--hasta", "2024-03-31"]) == 0
    poblada = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("Base poblada"))
    assert "Secreta" not in poblada, poblada
    assert "eps.db" in poblada


@pytest.mark.parametrize(
    "plantilla",
    [
        "sqlite+pysqlite:///{ruta}",  # driver explícito, como en la documentación de SQLAlchemy
        "sqlite:///file:{ruta}?mode=rwc&uri=true",  # URI de SQLite
        "sqlite:///{ruta}?timeout=30",
    ],
)
def test_get_engine_crea_la_carpeta_con_cualquier_url_de_sqlite(tmp_path, monkeypatch, plantilla):
    monkeypatch.chdir(tmp_path)  # una carpeta mal calculada no ensucia el repositorio
    ruta = tmp_path / "nueva" / "eps.db"
    eng = database.get_engine(plantilla.format(ruta=ruta.as_posix()))
    try:
        database.crear_esquema(eng)  # sin la carpeta: "unable to open database file"
        assert database.esquema_existe(eng)
    finally:
        eng.dispose()
    assert ruta.is_file()


@pytest.mark.parametrize("url", ["mssql+pyodbc://sa:x@srv/ProyectoEPS", "mssql://sa:x@srv/ProyectoEPS"])
def test_sql_server_con_pyodbc_usa_inserciones_por_lotes(monkeypatch, url):
    # mssql:// usa pyodbc por defecto; sin fast_executemany, seed tarda minutos en vez de segundos
    llamadas = []
    monkeypatch.setattr(database, "create_engine", lambda u, **kw: llamadas.append(kw))
    database.get_engine(url)
    assert llamadas == [{"fast_executemany": True}]
