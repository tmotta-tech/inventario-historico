import random
import shutil

import pytest

from inventario.carga import carregar, ler_linhas
from inventario.gerador import gravar


def _contagens(con):
    return con.execute(
        "select count(*), count(distinct data_coleta), coalesce(sum(sys_uptime_s), 0) "
        "from bronze.coletas_inventario"
    ).fetchall()[0]


def test_linha_invalida_aponta_o_numero(tmp_path):
    arq = tmp_path / "2026-11-01.jsonl"
    arq.write_text('{"serial": "A"}\n{quebrado\n', encoding="utf-8")
    with pytest.raises(ValueError, match="linha 2"):
        ler_linhas(arq)


def test_carga_idempotente(con, tmp_path):
    gravar(tmp_path)
    primeira = carregar(tmp_path, con=con)
    antes = _contagens(con)
    segunda = carregar(tmp_path, con=con)
    assert all(r.acao == "carregado" for r in primeira)
    assert all(r.acao == "ignorado" for r in segunda)
    carregar(tmp_path, forcar=True, con=con)
    assert _contagens(con) == antes


def test_ordem_de_chegada_nao_importa(con, tmp_path):
    gravar(tmp_path / "origem")
    arquivos = list((tmp_path / "origem/coletas").glob("*.jsonl"))
    random.Random(7).shuffle(arquivos)
    destino = tmp_path / "chegada/coletas"
    destino.mkdir(parents=True)
    for arq in arquivos:  # chega um arquivo por vez, fora de ordem
        shutil.copy(arq, destino / arq.name)
        carregar(tmp_path / "chegada", con=con)
    fora_de_ordem = _contagens(con)

    con.execute("truncate bronze.coletas_inventario, bronze.cargas")
    carregar(tmp_path / "origem", con=con)
    assert _contagens(con) == fora_de_ordem


def test_arquivo_corrigido_substitui_o_dia(con, tmp_path):
    gravar(tmp_path)
    carregar(tmp_path, con=con)
    arq = tmp_path / "coletas/2026-11-05.jsonl"
    linhas = arq.read_text(encoding="utf-8").splitlines()
    arq.write_text("\n".join(linhas[:-1]) + "\n", encoding="utf-8")

    resultado = carregar(tmp_path, con=con)
    recarregados = [r for r in resultado if r.acao == "carregado"]
    assert [str(r.data) for r in recarregados] == ["2026-11-05"]
    n = con.execute("select count(*) from bronze.coletas_inventario where data_coleta = '2026-11-05'").fetchall()
    assert n[0][0] == len(linhas) - 1
