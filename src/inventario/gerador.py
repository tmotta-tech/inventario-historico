"""Gera coletas diárias FICTÍCIAS de inventário de rede, no formato de um coletor SNMP.

Todos os nomes, IPs, seriais e locais são inventados. O objetivo é ter um
cenário realista e controlado: cada mudança injetada aqui é registrada num
gabarito (`eventos_esperados.json`) que os testes comparam com o histórico
reconstruído pelo pipeline.

Cada arquivo `coletas/AAAA-MM-DD.jsonl` tem uma linha por equipamento que
respondeu ao SNMP naquele dia, com os campos que um coletor real traria:
sysName, sysDescr, sysLocation, entPhysicalSerialNum, IP de gerência e uptime.

Sujeira proposital (como nos dados reais):
* sysName com caixa e sufixo de domínio variando de um dia para o outro;
* serial com espaços e letras minúsculas;
* sysLocation com espaços duplicados e no fim;
* equipamento repetido no mesmo arquivo;
* um dia sem arquivo (o coletor falhou).

Uso:
    python -m inventario.gerador --saida dados
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

INICIO = date(2026, 11, 1)
DIAS = 30
DIA_SEM_COLETA = 25  # o coletor falhou: não existe arquivo deste dia


@dataclass(frozen=True)
class Equipamento:
    serial: str
    nome: str
    ip: str
    local: str
    modelo: str
    firmware: str
    fabricante: str

    def sys_descr(self) -> str:
        if self.fabricante == "Cisco":
            return (f"Cisco IOS Software, {self.modelo} Software ({self.modelo}-LANBASEK9-M), "
                    f"Version {self.firmware}, RELEASE SOFTWARE (fc1)")
        return f"ArubaOS ({self.modelo}), Version {self.firmware}"


@dataclass(frozen=True)
class Evento:
    dia: int
    serial: str
    tipo: str
    detalhe: str = ""


def _serial(rng: random.Random, prefixo: str) -> str:
    return prefixo + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(8))


def frota_inicial(rng: random.Random) -> dict[str, Equipamento]:
    frota: dict[str, Equipamento] = {}

    def add(nome: str, ip: str, local: str, tipo: str) -> None:
        if tipo == "router":
            modelo, fw, fab, pre = "ISR4331", "17.9.4a", "Cisco", "FDO"
        elif tipo == "switch":
            modelo, fw, fab, pre = "C2960X", "15.2(7)E8", "Cisco", "FOC"
        else:
            modelo, fw, fab, pre = "AP-515", "8.10.0.6", "Aruba", "CNK"
        eq = Equipamento(_serial(rng, pre), nome, ip, local, modelo, fw, fab)
        frota[eq.serial] = eq

    sites = [
        ("SEDE", "10.10", 6, 8),
        ("FILIAL-NORTE", "10.20", 3, 4),
        ("CD-LOGISTICO", "10.30", 4, 6),
    ]
    for site, rede, n_sw, n_ap in sites:
        sigla = {"SEDE": "sede", "FILIAL-NORTE": "norte", "CD-LOGISTICO": "cd"}[site]
        add(f"rt-{sigla}-01", f"{rede}.0.1", f"{site}/DATACENTER/RACK-01", "router")
        for i in range(1, n_sw + 1):
            andar = 1 + (i - 1) // 2
            add(f"sw-{sigla}-{i:02d}", f"{rede}.0.{10 + i}", f"{site}/{andar}ANDAR/RACK-{'AB'[(i - 1) % 2]}",
                "switch")
        for i in range(1, n_ap + 1):
            andar = 1 + (i - 1) // 3
            add(f"ap-{sigla}-{i:02d}", f"{rede}.1.{100 + i}", f"{site}/{andar}ANDAR/TETO", "ap")
    return frota


def _por_nome(frota: dict[str, Equipamento], nome: str) -> Equipamento:
    return next(e for e in frota.values() if e.nome == nome)


def simular(semente: int = 42) -> tuple[dict[int, list[Equipamento]], list[Evento]]:
    """Devolve {dia: equipamentos que responderam} e o gabarito de eventos."""
    rng = random.Random(semente)
    frota = frota_inicial(rng)
    eventos = [Evento(1, s, "instalacao") for s in frota]
    baixados: set[str] = set()
    respostas: dict[int, list[Equipamento]] = {}

    for dia in range(1, DIAS + 1):
        if dia == 8:  # mudança de local
            eq = _por_nome(frota, "sw-sede-04")
            frota[eq.serial] = replace(eq, local="SEDE/3ANDAR/RACK-A")
            eventos.append(Evento(dia, eq.serial, "mudanca_local"))
        if dia == 12:  # renomeação
            eq = _por_nome(frota, "sw-cd-03")
            frota[eq.serial] = replace(eq, nome="sw-cd-expedicao-01")
            eventos.append(Evento(dia, eq.serial, "renomeacao"))
        if dia == 15:  # atualização de firmware em lote
            for eq in [e for e in frota.values() if e.nome.startswith("sw-sede-")]:
                frota[eq.serial] = replace(eq, firmware="15.2(7)E10")
                eventos.append(Evento(dia, eq.serial, "atualizacao_firmware"))
        if dia == 18:  # equipamento novo
            eq = Equipamento(_serial(rng, "CNK"), "ap-cd-07", "10.30.1.107", "CD-LOGISTICO/2ANDAR/TETO",
                             "AP-515", "8.10.0.6", "Aruba")
            frota[eq.serial] = eq
            eventos.append(Evento(dia, eq.serial, "instalacao"))
        if dia == 20:  # baixa definitiva
            eq = _por_nome(frota, "ap-sede-08")
            baixados.add(eq.serial)
            eventos.append(Evento(dia, eq.serial, "baixa"))
        if dia == 21:  # IP reaproveitado por outro equipamento: a identidade é o serial, não o IP
            ip_antigo = _por_nome(frota, "ap-sede-08").ip
            eq = Equipamento(_serial(rng, "CNK"), "ap-cd-08", ip_antigo, "CD-LOGISTICO/2ANDAR/TETO",
                             "AP-515", "8.10.0.6", "Aruba")
            frota[eq.serial] = eq
            eventos.append(Evento(dia, eq.serial, "instalacao", f"reaproveita o IP {ip_antigo}"))
        if dia == 22:  # troca por garantia (RMA): mesmo nome, IP e local, serial novo
            velho = _por_nome(frota, "sw-norte-02")
            baixados.add(velho.serial)
            novo = replace(velho, serial=_serial(rng, "FOC"))
            frota[novo.serial] = novo
            eventos.append(Evento(dia, velho.serial, "baixa", "RMA"))
            eventos.append(Evento(dia, novo.serial, "instalacao", "RMA"))
        if dia == 28:  # mudança de local e de IP no mesmo dia
            eq = _por_nome(frota, "ap-norte-03")
            frota[eq.serial] = replace(eq, local="FILIAL-NORTE/1ANDAR/RECEPCAO", ip="10.20.2.103")
            eventos.append(Evento(dia, eq.serial, "multiplas", "ip,local"))

        # Falhas temporárias de resposta (não são baixa)
        sem_resposta: set[str] = set()
        if dia == 10:
            sem_resposta.add(_por_nome(frota, "ap-norte-02").serial)
        if dia in (24, 26):  # o dia 25 não teve coleta: são 2 dias seguidos de coleta sem resposta
            sem_resposta.add(_por_nome(frota, "rt-cd-01").serial)

        respostas[dia] = [e for s, e in frota.items() if s not in baixados and s not in sem_resposta]

    s_ap = _por_nome(frota, "ap-norte-02").serial
    s_rt = _por_nome(frota, "rt-cd-01").serial
    eventos += [
        Evento(10, s_ap, "sem_resposta"), Evento(11, s_ap, "retorno"),
        Evento(24, s_rt, "sem_resposta"), Evento(27, s_rt, "retorno"),
    ]
    eventos.sort(key=lambda e: (e.dia, e.serial, e.tipo))
    return respostas, eventos


def _sujar_nome(rng: random.Random, nome: str) -> str:
    variacoes = [nome, nome.upper(), f"{nome}.corp.local", f"{nome.upper()}.CORP.LOCAL"]
    return rng.choice(variacoes)


def _sujar_serial(rng: random.Random, serial: str) -> str:
    return rng.choice([serial, serial.lower(), f" {serial} ", serial])


def _sujar_local(rng: random.Random, local: str) -> str:
    return rng.choice([local, local + "  ", local.replace("/", " / "), local.lower()])


def gravar(saida: Path, semente: int = 42) -> list[Evento]:
    rng = random.Random(semente + 1)
    respostas, eventos = simular(semente)
    pasta = saida / "coletas"
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.glob("*.jsonl"):
        antigo.unlink()
    uptime: dict[str, int] = {}

    for dia, equipamentos in respostas.items():
        if dia == DIA_SEM_COLETA:
            continue
        data = INICIO + timedelta(days=dia - 1)
        linhas = []
        for i, eq in enumerate(sorted(equipamentos, key=lambda e: e.ip)):
            uptime[eq.serial] = uptime.get(eq.serial, rng.randint(1, 90) * 86400) + 86400
            coletado = datetime.combine(data, datetime.min.time()) + timedelta(hours=2, seconds=3 * i)
            linhas.append({
                "coletado_em": coletado.isoformat() + "-03:00",
                "ip_gerencia": eq.ip,
                "sys_name": _sujar_nome(rng, eq.nome),
                "sys_descr": eq.sys_descr(),
                "sys_location": _sujar_local(rng, eq.local),
                "serial": _sujar_serial(rng, eq.serial),
                "sys_uptime_s": uptime[eq.serial],
            })
        if dia == 3:  # o coletor respondeu duas vezes pelo mesmo equipamento
            dup = dict(linhas[5])
            dup["coletado_em"] = dup["coletado_em"].replace("T02:", "T03:")
            linhas.append(dup)
        (pasta / f"{data.isoformat()}.jsonl").write_text(
            "\n".join(json.dumps(linha, ensure_ascii=False) for linha in linhas) + "\n", encoding="utf-8"
        )

    gabarito = [
        {**asdict(e), "data": (INICIO + timedelta(days=e.dia - 1)).isoformat()} for e in eventos
    ]
    (saida / "eventos_esperados.json").write_text(json.dumps(gabarito, indent=1, ensure_ascii=False),
                                                  encoding="utf-8")
    return eventos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera coletas fictícias de inventário SNMP.")
    parser.add_argument("--saida", type=Path, default=Path("dados"))
    parser.add_argument("--semente", type=int, default=42)
    args = parser.parse_args(argv)
    eventos = gravar(args.saida, args.semente)
    n = len(list((args.saida / "coletas").glob("*.jsonl")))
    print(f"{n} arquivos de coleta e {len(eventos)} eventos esperados em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
