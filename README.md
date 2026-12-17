# Inventário com histórico

[![CI](https://github.com/tmotta-tech/inventario-historico/actions/workflows/ci.yml/badge.svg)](https://github.com/tmotta-tech/inventario-historico/actions/workflows/ci.yml)

> **Como era o inventário de rede na sexta-feira passada?**

Ferramentas de inventário costumam guardar só a foto de hoje. Quando alguém pergunta "em que rack esse switch estava antes da mudança?" ou "quantos APs a filial tinha no mês passado?", a resposta se perdeu.

Este projeto reconstrói o **histórico completo** de cada equipamento a partir de coletas diárias no estilo SNMP: uma tabela de dimensão com versões (**SCD tipo 2**) em **PostgreSQL**, construída com **dbt**, em que dá para consultar o inventário de qualquer data passada.

**Dicionário de dados e linhagem (dbt docs):** https://tmotta-tech.github.io/inventario-historico/

> Todos os dados são **fictícios**, gerados por [`gerador.py`](src/inventario/gerador.py). Nenhum nome, IP, serial ou local vem de um ambiente real.

---

## O problema que parece simples

Comparar a coleta de hoje com a de ontem não basta. Os dados reais trazem armadilhas, e cada uma delas está no gerador e coberta por teste:

| Armadilha | Por que engana | Como o pipeline trata |
|---|---|---|
| `SW-SEDE-01.CORP.LOCAL` hoje, `sw-sede-01` amanhã | Parece uma renomeação | Normaliza caixa e remove o domínio antes de comparar |
| Equipamento não respondeu um dia | Parece uma baixa | Só vira **baixa** depois de 3 dias **de coleta** seguidos sem resposta |
| O coletor não rodou num dia | Todos parecem sem resposta | Dias sem coleta não contam: o calendário é o de coletas, não o civil |
| IP de um AP baixado reaproveitado por um AP novo | O AP antigo parece ter "voltado" | A identidade é o **serial**, nunca o IP ou o nome |
| Switch trocado na garantia (RMA): mesmo nome, IP e local | Parece que nada mudou | Serial novo = equipamento novo; o antigo recebe baixa |
| Equipamento repetido no mesmo arquivo | Duplica a contagem | Deduplicação pela coleta mais recente do dia |
| Arquivo de um dia passado corrigido depois | O histórico fica desatualizado | Recarga do dia + histórico reconstruído do zero a cada execução |

## Arquitetura

```mermaid
flowchart LR
    G["gerador.py<br/>coletas SNMP fictícias<br/>+ gabarito de eventos"] --> A["coletas/AAAA-MM-DD.jsonl"]
    A --> C["carga.py<br/>COPY em transação por dia<br/>hash SHA-256 por arquivo"]
    C --> B[("bronze<br/>coletas_inventario<br/>cargas")]
    B --> S["silver<br/>stg_coletas: normalização<br/>int_status_diario: ativo / sem_resposta / baixado"]
    S --> D["gold<br/>dim_equipamento (SCD2)<br/>fct_mudancas<br/>fct_inventario_diario"]
    D --> Q["inventario_em(data)"]
```

| Camada | Modelo | O que faz |
|---|---|---|
| Bronze | `bronze.coletas_inventario`, `bronze.cargas` | Coletas como vieram + controle de carga (arquivo, hash, linhas) |
| Silver | [`stg_coletas`](transform/models/staging/stg_coletas.sql) | Normaliza nome, serial e local; extrai fabricante, modelo e firmware do `sysDescr` com regex; deduplica |
| Silver | [`int_status_diario`](transform/models/intermediate/int_status_diario.sql) | Grade equipamento × dia de coleta; status por **gaps and islands**; atributos repetidos nos dias sem resposta |
| Gold | [`dim_equipamento`](transform/models/marts/dim_equipamento.sql) | **SCD tipo 2**: uma linha por versão, com `valido_de`, `valido_ate` e `vigente` |
| Gold | [`fct_mudancas`](transform/models/marts/fct_mudancas.sql) | Uma linha por mudança, com tipo e "de → para" |
| Gold | [`fct_inventario_diario`](transform/models/marts/fct_inventario_diario.sql) | Ativos, sem resposta e baixados por site e dia |

## Resultado

O histórico reconstruído (`gold.fct_mudancas`) para novembro de 2026:

| Data | Equipamento | Tipo | Detalhe |
|---|---|---|---|
| 08/11 | sw-sede-04 | mudanca_local | local: SEDE/2ANDAR/RACK-B → SEDE/3ANDAR/RACK-A |
| 10/11 | ap-norte-02 | sem_resposta | status: ativo → sem_resposta |
| 11/11 | ap-norte-02 | retorno | status: sem_resposta → ativo |
| 12/11 | sw-cd-expedicao-01 | renomeacao | nome: sw-cd-03 → sw-cd-expedicao-01 |
| 15/11 | sw-sede-01 … 06 | atualizacao_firmware | firmware: 15.2(7)E8 → 15.2(7)E10 (6 switches) |
| 18/11 | ap-cd-07 | instalacao | |
| 20/11 | ap-sede-08 | baixa | status: ativo → baixado |
| 21/11 | ap-cd-08 | instalacao | reaproveita o IP do ap-sede-08 |
| 22/11 | sw-norte-02 | baixa + instalacao | troca por garantia (RMA): serial novo |
| 24/11 | rt-cd-01 | sem_resposta | 2 dias sem resposta com um dia sem coleta no meio: **não** é baixa |
| 27/11 | rt-cd-01 | retorno | |
| 28/11 | ap-norte-03 | multiplas | ip: 10.20.1.103 → 10.20.2.103; local: …/TETO → …/RECEPCAO |

**Os 52 eventos reconstruídos batem exatamente com os 52 eventos injetados pelo gerador.** Essa comparação é um teste automatizado ([`test_historico.py`](tests/test_historico.py)).

### Como era o inventário na sexta-feira, 20/11?

```sql
select site, nome, serial, host(ip) as ip, local, firmware
from gold.dim_equipamento
where valido_de <= date '2026-11-20'
  and (valido_ate is null or valido_ate > date '2026-11-20')
  and status <> 'baixado';
```

A mesma consulta existe como macro dbt, [`inventario_em(data)`](transform/macros/inventario_em.sql), e como análise de exemplo em [`analyses/`](transform/analyses/inventario_na_sexta.sql).

## Garantias

**No banco.** O próprio PostgreSQL impede versões sobrepostas de um mesmo equipamento, com uma restrição de exclusão GiST sobre `daterange`:

```sql
alter table gold.dim_equipamento
  add exclude using gist (serial with =, daterange(valido_de, valido_ate) with &&);
```

**Testes de dados (dbt).** Além de `unique`, `not_null`, `accepted_values` e `relationships`:
- [`uma_versao_vigente_por_serial`](transform/tests/uma_versao_vigente_por_serial.sql)
- [`versoes_contiguas`](transform/tests/versoes_contiguas.sql): cada versão termina exatamente quando a próxima começa
- [`inventario_bate_com_coleta`](transform/tests/inventario_bate_com_coleta.sql): em qualquer dia de coleta, o inventário reconstruído pelas versões é **exatamente** o conjunto de seriais que respondeu

**Testes automatizados (pytest).**
- Carga idempotente: rodar duas vezes não muda nada e arquivo igual é ignorado pelo hash
- A ordem de chegada dos arquivos não altera o resultado
- Arquivo corrigido substitui só o próprio dia
- Integração ponta a ponta contra o gabarito
- **Backfill:** corrigir um dia passado reescreve o histórico (aparecem `sem_resposta` e `retorno` naquele dia)

O CI sobe um PostgreSQL 18 real no GitHub Actions e roda tudo isso a cada push.

## Como rodar

Precisa de um PostgreSQL acessível. As variáveis padrão do libpq (`PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`) são respeitadas; sem elas, usa `localhost:5433/inventario`.

```bash
python -m venv .venv && .venv/Scripts/activate     # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

python -m inventario.gerador --saida dados          # 29 arquivos de coleta + gabarito
python -m inventario.carga --dados dados            # bronze (idempotente)
dbt build --project-dir transform --profiles-dir transform

# Recarregar um intervalo (backfill)
python -m inventario.carga --dados dados --de 2026-11-05 --ate 2026-11-09 --forcar

pytest                                              # usa o banco inventario_teste
```

## Decisões de projeto

- **Reconstruir em vez de atualizar.** `dim_equipamento` é recalculada do zero a partir de todas as coletas, em vez de ser atualizada incrementalmente (o `dbt snapshot`). Assim, backfill e correções de dias passados funcionam sem lógica especial, e o volume (equipamentos × dias) é pequeno o bastante para isso. Se crescer, o próximo passo é materializar `int_status_diario` de forma incremental por data.
- **Por que não `dbt snapshot`?** O snapshot registra a data em que o dbt **rodou**, não a data da **coleta**. Com arquivos chegando atrasados ou corrigidos, o histórico ficaria errado.
- **`valido_ate` exclusivo e nulo na versão vigente,** o que combina com `daterange` e com a restrição de exclusão.
- **Limite de baixa configurável:** `dias_para_baixa` em [`dbt_project.yml`](transform/dbt_project.yml).

## Stack

`PostgreSQL 18` `dbt` `SQL (window functions, gaps and islands, daterange, GiST)` `Python` `psycopg 3` `pytest` `GitHub Actions`

Licença MIT.
