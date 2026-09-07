import subprocess
from pathlib import Path


def test_las_migraciones_reproducen_los_modelos(tmp_path: Path) -> None:
    """Si alguien toca models.py y olvida la migración, este test lo caza."""
    db = tmp_path / "check.db"
    entorno = {
        "BOT_TOKEN": "x",
        "DATABASE_URL": f"sqlite+aiosqlite:///{db}",
        "PATH": __import__("os").environ["PATH"],
    }
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], check=True, env=entorno)
    resultado = subprocess.run(
        ["uv", "run", "alembic", "check"], capture_output=True, text=True, env=entorno
    )
    assert "No new upgrade operations detected" in resultado.stdout + resultado.stderr
