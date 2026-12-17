"""Carga das coletas diárias para a camada bronze do PostgreSQL.

Regras:
* **Idempotente:** cada dia é carregado numa transação que apaga e regrava
  aquele dia. Rodar duas vezes dá o mesmo resultado.
* **Pula o que não mudou:** o hash SHA-256 do arquivo fica em `bronze.cargas`.
  Arquivo igual não é recarregado (use --forcar para recarregar mesmo assim).
* **Backfill:** --de e --ate recarregam um intervalo; a ordem de chegada dos
  arquivos não importa, porque o histórico é reconstruído no dbt a partir de
  todas as coletas.

A conexão usa as variáveis padrão do libpq (PGHOST, PGPORT, PGUSER,
PGPASSWORD, PGDATABASE). Sem elas, usa localhost:5433/inventario.

Uso:
    python -m inventario.carga --dados dados
    python -m inventario.carga --dados dados --de 2026-11-05 --ate 2026-11-09 --forcar
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

PADROES = {"PGHOST": "localhost", "PGPORT": "5433", "PGUSER": "postgres", "PGDATABASE": "inventario"}

DDL = """
create schema if not exists bronze;

create table if not exists bronze.coletas_inventario (
    data_coleta   date        not null,
    linha         integer     not null,
    coletado_em   timestamptz,
    ip_gerencia   text,
    sys_name      text,
    sys_descr     text,
    sys_location  text,
    serial        text,
    sys_uptime_s  bigint,
    bruto         jsonb       not null,
    primary key (data_coleta, linha)
);

create table if not exists bronze.cargas (
    data_coleta   date        primary key,
    arquivo       text        not null,
    sha256        text        not null,
    linhas        integer     not null,
    carregado_em  timestamptz not null default now()
);
"""


@dataclass
class Resultado:
    data: date
    acao: str  # carregado | ignorado | invalido
    linhas: int = 0
    motivo: str = ""


def conectar() -> psycopg.Connection:
    for chave, valor in PADROES.items():
        os.environ.setdefault(chave, valor)
    # autocommit: cada `with con.transaction()` vira uma transação real (e não um
    # savepoint dentro de uma transação implícita que nunca recebe commit).
    return psycopg.connect("", autocommit=True)


def preparar(con: psycopg.Connection) -> None:
    with con.transaction():
        con.execute(DDL)


def _data_do_arquivo(caminho: Path) -> date | None:
    try:
        return date.fromisoformat(caminho.stem)
    except ValueError:
        return None


def ler_linhas(caminho: Path) -> list[dict]:
    linhas = []
    for numero, texto in enumerate(caminho.read_text(encoding="utf-8").splitlines(), start=1):
        if not texto.strip():
            continue
        try:
            obj = json.loads(texto)
        except json.JSONDecodeError as exc:
            raise ValueError(f"linha {numero}: JSON inválido ({exc.msg})") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"linha {numero}: não é um objeto")
        linhas.append(obj)
    return linhas


def carregar_arquivo(con: psycopg.Connection, caminho: Path, forcar: bool = False) -> Resultado:
    data = _data_do_arquivo(caminho)
    if data is None:
        return Resultado(date.min, "invalido", motivo=f"nome fora do padrão AAAA-MM-DD: {caminho.name}")
    conteudo = caminho.read_bytes()
    sha = hashlib.sha256(conteudo).hexdigest()

    anterior = con.execute("select sha256 from bronze.cargas where data_coleta = %s", (data,)).fetchone()
    if anterior and anterior[0] == sha and not forcar:
        return Resultado(data, "ignorado", motivo="arquivo igual ao já carregado")

    try:
        linhas = ler_linhas(caminho)
    except ValueError as exc:
        return Resultado(data, "invalido", motivo=str(exc))

    with con.transaction():
        con.execute("delete from bronze.coletas_inventario where data_coleta = %s", (data,))
        with con.cursor() as cur, cur.copy(
            "copy bronze.coletas_inventario (data_coleta, linha, coletado_em, ip_gerencia, sys_name, "
            "sys_descr, sys_location, serial, sys_uptime_s, bruto) from stdin"
        ) as copy:
            for i, obj in enumerate(linhas, start=1):
                copy.write_row((
                    data, i, obj.get("coletado_em"), obj.get("ip_gerencia"), obj.get("sys_name"),
                    obj.get("sys_descr"), obj.get("sys_location"), obj.get("serial"),
                    obj.get("sys_uptime_s"), json.dumps(obj, ensure_ascii=False),
                ))
        con.execute(
            """insert into bronze.cargas (data_coleta, arquivo, sha256, linhas, carregado_em)
               values (%s, %s, %s, %s, now())
               on conflict (data_coleta) do update
               set arquivo = excluded.arquivo, sha256 = excluded.sha256,
                   linhas = excluded.linhas, carregado_em = now()""",
            (data, caminho.name, sha, len(linhas)),
        )
    return Resultado(data, "carregado", len(linhas))


def carregar(dados: Path, de: date | None = None, ate: date | None = None,
             forcar: bool = False, con: psycopg.Connection | None = None) -> list[Resultado]:
    proprio = con is None
    con = con or conectar()
    try:
        preparar(con)
        resultados = []
        for caminho in sorted((dados / "coletas").glob("*.jsonl")):
            data = _data_do_arquivo(caminho)
            if data and ((de and data < de) or (ate and data > ate)):
                continue
            resultados.append(carregar_arquivo(con, caminho, forcar))
        return resultados
    finally:
        if proprio:
            con.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carrega as coletas na camada bronze do PostgreSQL.")
    parser.add_argument("--dados", type=Path, default=Path("dados"))
    parser.add_argument("--de", type=date.fromisoformat)
    parser.add_argument("--ate", type=date.fromisoformat)
    parser.add_argument("--forcar", action="store_true", help="Recarrega mesmo se o arquivo não mudou")
    args = parser.parse_args(argv)
    resultados = carregar(args.dados, args.de, args.ate, args.forcar)
    for r in resultados:
        print(f"{r.data}  {r.acao:<9} {r.linhas:>4} linhas  {r.motivo}")
    resumo = {a: sum(1 for r in resultados if r.acao == a) for a in ("carregado", "ignorado", "invalido")}
    print(f"resumo: {resumo}")
    return 1 if resumo["invalido"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
