"""Integração ponta a ponta: gerador -> carga -> dbt -> comparação com o gabarito."""

import json

from conftest import rodar_dbt

from inventario.carga import carregar
from inventario.gerador import gravar


def _mudancas(con):
    return {(str(d), s, t) for d, s, t in con.execute("select data, serial, tipo from gold.fct_mudancas")}


def test_historico_bate_com_o_gabarito(con, banco, tmp_path):
    gravar(tmp_path)
    carregar(tmp_path, con=con)
    rodar_dbt(banco)

    gabarito = json.loads((tmp_path / "eventos_esperados.json").read_text(encoding="utf-8"))
    esperado = {(e["data"], e["serial"], e["tipo"]) for e in gabarito}
    obtido = _mudancas(con)
    assert obtido - esperado == set(), "mudanças que não aconteceram"
    assert esperado - obtido == set(), "mudanças que o pipeline não viu"


def test_inventario_de_uma_data_passada(con, banco, tmp_path):
    gravar(tmp_path)
    carregar(tmp_path, con=con)
    rodar_dbt(banco)
    # Em 20/11 o ap-sede-08 foi baixado e o ap-cd-08 ainda não existia.
    nomes = {n for (n,) in con.execute(
        """select nome from gold.dim_equipamento
           where valido_de <= '2026-11-20' and (valido_ate is null or valido_ate > '2026-11-20')
             and status <> 'baixado'""")}
    assert "ap-sede-08" not in nomes and "ap-cd-08" not in nomes
    assert "sw-cd-expedicao-01" in nomes and "sw-cd-03" not in nomes


def test_backfill_de_um_dia_passado_reescreve_o_historico(con, banco, tmp_path):
    gravar(tmp_path)
    carregar(tmp_path, con=con)
    rodar_dbt(banco)
    alvo = con.execute(
        "select serial from gold.dim_equipamento where nome = 'sw-sede-01' and vigente").fetchall()[0][0]

    # Corrige o arquivo de 05/11: o sw-sede-01 não tinha respondido naquele dia.
    arq = tmp_path / "coletas/2026-11-05.jsonl"
    linhas = [ln for ln in arq.read_text(encoding="utf-8").splitlines()
              if json.loads(ln)["serial"].strip().upper() != alvo]
    arq.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    carregar(tmp_path, con=con)
    rodar_dbt(banco)

    novos = {(d, t) for d, s, t in _mudancas(con) if s == alvo}
    assert ("2026-11-05", "sem_resposta") in novos
    assert ("2026-11-06", "retorno") in novos
