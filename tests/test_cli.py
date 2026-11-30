"""CLI: validación de argumentos de seed y protección de bases con datos."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from eps_analytics import database
from eps_analytics.cli import main


@pytest.mark.parametrize(
    ("argumentos", "mensaje"),
    [
        (["--desde", "2024-02-30"], "fecha inválida '2024-02-30'"),
        (["--hasta", "31/12/2024"], "fecha inválida '31/12/2024'"),
        (["--pacientes", "0"], "debe ser mayor o igual que 1"),
        (["--seed", "-1"], "debe ser mayor o igual que 0"),
    ],
)
def test_seed_con_argumento_invalido_da_error_de_uso(argumentos, mensaje, tmp_path, monkeypatch, capsys):
    """Un argumento mal escrito terminaba en un traceback (ValueError) en lugar de un error de uso."""
    db = tmp_path / "args.db"
    monkeypatch.setenv("EPS_DB_URL", f"sqlite:///{db.as_posix()}")
    with pytest.raises(SystemExit) as salida:
        main(["seed", *argumentos])
    assert salida.value.code == 2
    assert mensaje in capsys.readouterr().err
    assert not db.exists()


def test_seed_con_hasta_anterior_a_desde_no_crea_la_base(tmp_path, monkeypatch, caplog):
    """`--desde 2026-01-01` con el --hasta por defecto (2025-12-31) daba un traceback y un .db vacío."""
    db = tmp_path / "rango.db"
    monkeypatch.setenv("EPS_DB_URL", f"sqlite:///{db.as_posix()}")
    assert main(["seed", "--desde", "2026-01-01"]) == 2
    assert "debe ser posterior" in caplog.text
    assert not db.exists()


@pytest.fixture
def base_real_sin_medicamentos(tmp_path, monkeypatch):
    """Base con datos propios en Pacientes y ConsultasMedicas, sin la tabla Medicamentos."""
    url = f"sqlite:///{(tmp_path / 'real.db').as_posix()}"
    monkeypatch.setenv("EPS_DB_URL", url)
    eng = database.get_engine(url)
    database.pacientes.create(eng)
    database.consultas.create(eng)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO Pacientes VALUES "
                "(900001, 'Paciente Prueba', 40, 'F', 'Sanitas', 'Contributivo', 'Cali')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO ConsultasMedicas VALUES "
                "(700001, 900001, '2024-03-01', 'Especialista', 'I10', 'Hipertensión esencial', 90000)"
            )
        )
    yield eng
    eng.dispose()


def _contar(eng, tabla) -> int:
    with eng.connect() as conn:
        return conn.execute(select(func.count()).select_from(tabla)).scalar_one()


def test_seed_no_mezcla_sinteticos_en_una_base_con_datos_y_tablas_faltantes(base_real_sin_medicamentos):
    """Sin Medicamentos, esquema_existe era False y seed agregaba los sintéticos a los datos reales."""
    eng = base_real_sin_medicamentos
    assert main(["seed", "--pacientes", "30", "--desde", "2024-01-01", "--hasta", "2024-03-31"]) == 1
    assert _contar(eng, database.pacientes) == 1
    assert _contar(eng, database.consultas) == 1


def test_seed_reset_con_tablas_faltantes_reemplaza_los_datos(base_real_sin_medicamentos):
    eng = base_real_sin_medicamentos
    assert (
        main(["seed", "--reset", "--pacientes", "30", "--desde", "2024-01-01", "--hasta", "2024-03-31"]) == 0
    )
    assert _contar(eng, database.pacientes) == 30
    with eng.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM Pacientes WHERE ID_Paciente = 900001")).scalar() == 0
    assert database.esquema_existe(eng)


def test_dashboard_no_carga_la_demo_sobre_una_base_con_datos(base_real_sin_medicamentos):
    pytest.importorskip("streamlit")
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    app = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
    prueba = AppTest.from_file(str(app), default_timeout=120)
    prueba.run()
    assert prueba.exception
    assert "faltan tablas del modelo" in prueba.exception[0].message
    assert _contar(base_real_sin_medicamentos, database.pacientes) == 1
