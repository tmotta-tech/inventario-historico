import json

from inventario.gerador import DIA_SEM_COLETA, DIAS, gravar, simular


def test_deterministico(tmp_path):
    gravar(tmp_path / "a")
    gravar(tmp_path / "b")
    for arquivo in (tmp_path / "a/coletas").glob("*.jsonl"):
        assert arquivo.read_bytes() == (tmp_path / "b/coletas" / arquivo.name).read_bytes()


def test_dia_sem_coleta_nao_tem_arquivo(tmp_path):
    gravar(tmp_path)
    arquivos = sorted(p.stem for p in (tmp_path / "coletas").glob("*.jsonl"))
    assert len(arquivos) == DIAS - 1
    assert f"2026-11-{DIA_SEM_COLETA:02d}" not in arquivos


def test_gabarito_tem_os_cenarios(tmp_path):
    gravar(tmp_path)
    tipos = [e["tipo"] for e in json.loads((tmp_path / "eventos_esperados.json").read_text(encoding="utf-8"))]
    for tipo in ("mudanca_local", "renomeacao", "atualizacao_firmware", "baixa",
                 "sem_resposta", "retorno", "multiplas"):
        assert tipo in tipos


def test_ip_reaproveitado_por_outro_serial():
    respostas, _ = simular()
    dono_do_ip = {}
    for dia in sorted(respostas):
        for eq in respostas[dia]:
            dono_do_ip.setdefault(eq.ip, set()).add(eq.serial)
    assert any(len(seriais) > 1 for seriais in dono_do_ip.values())


def test_arquivo_tem_sujeira(tmp_path):
    gravar(tmp_path)
    linhas = [json.loads(linha) for arq in (tmp_path / "coletas").glob("*.jsonl")
              for linha in arq.read_text(encoding="utf-8").splitlines()]
    assert any(".corp.local" in linha["sys_name"].lower() for linha in linhas)
    assert any(linha["serial"] != linha["serial"].strip().upper() for linha in linhas)
