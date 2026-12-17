"""Fixtures compartilhadas. Os testes de integração usam um banco próprio
(`inventario_teste`), recriado a cada sessão, e são pulados se não houver PostgreSQL."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from inventario.carga import PADROES

RAIZ = Path(__file__).resolve().parents[1]
BANCO_TESTE = "inventario_teste"


def _conninfo(dbname: str) -> str:
    env = {k: os.environ.get(k, v) for k, v in PADROES.items()}
    senha = os.environ.get("PGPASSWORD", "")
    return (f"host={env['PGHOST']} port={env['PGPORT']} user={env['PGUSER']} dbname={dbname}"
            + (f" password={senha}" if senha else ""))


@pytest.fixture(scope="session")
def banco():
    try:
        admin = psycopg.connect(_conninfo("postgres"), autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL indisponível")
    with admin:
        admin.execute(f"drop database if exists {BANCO_TESTE} with (force)")
        admin.execute(f"create database {BANCO_TESTE}")
    yield BANCO_TESTE


@pytest.fixture
def con(banco):
    with psycopg.connect(_conninfo(banco), autocommit=True) as c:
        c.execute("drop schema if exists bronze cascade; drop schema if exists silver cascade; "
                  "drop schema if exists gold cascade")
        yield c


def rodar_dbt(banco: str) -> None:
    env = {**os.environ, "PGDATABASE": banco}
    exe = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    proc = subprocess.run(
        [str(exe), "build", "--project-dir", "transform", "--profiles-dir", "transform", "--no-use-colors"],
        cwd=RAIZ, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stdout[-3000:]
