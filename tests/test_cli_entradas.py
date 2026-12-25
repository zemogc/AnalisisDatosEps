"""La línea de comandos responde con un mensaje de uso, no con una traza, ante argumentos inválidos."""

import pytest

from eps_analytics.adaptadores import cli
from eps_analytics.adaptadores.cli import main


@pytest.fixture(autouse=True)
def base_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("EPS_DB_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    # «dashboard» nunca debe levantar streamlit en las pruebas
    monkeypatch.setattr(cli.subprocess, "call", lambda cmd: 0)
    return tmp_path


@pytest.mark.parametrize(
    "argumentos, mensaje",
    [
        (["seed", "--desde", "2025-02-30"], "fecha inválida"),
        (["seed", "--hasta", "31/12/2025"], "fecha inválida"),
        (["seed", "--desde", "2025-12-31", "--hasta", "2025-01-01"], "--hasta debe ser posterior a --desde"),
        (["seed", "--desde", "2025-06-01", "--hasta", "2025-06-01"], "--hasta debe ser posterior a --desde"),
        (["seed", "--pacientes", "0"], "entero positivo"),
        (["seed", "--pacientes", "-5"], "entero positivo"),
        (["seed", "--pacientes", "mil"], "entero positivo"),
        (["dashboard", "--port", "0"], "puerto"),
        (["dashboard", "--port", "70000"], "puerto"),
        (["dashboard", "--port", "web"], "puerto"),
    ],
)
def test_argumentos_invalidos_terminan_con_uso(argumentos, mensaje, capsys, base_temporal):
    # Antes: ValueError con traza completa (fecha o pacientes) o streamlit fallando con el puerto
    with pytest.raises(SystemExit) as salida:
        main(argumentos)
    assert salida.value.code == 2
    assert mensaje in capsys.readouterr().err
    assert not (base_temporal / "cli.db").exists()  # no se alcanzó a tocar la base
