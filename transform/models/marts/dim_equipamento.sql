{# Restrições sem nome fixo: no rebuild, a tabela antiga (backup do dbt) ainda
   existe por um instante e um nome fixo colidiria. O Postgres gera nomes únicos. #}
{{ config(
    post_hook=[
        "alter table {{ this }} add primary key (sk_equipamento)",
        "alter table {{ this }} add exclude using gist (serial with =, daterange(valido_de, valido_ate) with &&)"
    ]
) }}

-- Dimensão de equipamentos com histórico completo (SCD tipo 2).
-- Uma linha por versão: toda vez que status, nome, IP, local, modelo ou
-- firmware mudam, abre-se uma versão nova. valido_ate é exclusivo; nulo = vigente.
-- A identidade é o SERIAL: nome e IP podem mudar ou ser reaproveitados.
with diario as (
    select
        *,
        md5(concat_ws('|', status, nome, host(ip), local, modelo, firmware)) as assinatura
    from {{ ref('int_status_diario') }}
),

marcado as (
    select
        *,
        case
            when assinatura is distinct from lag(assinatura) over (partition by serial order by n_coleta)
            then 1 else 0
        end as abre_versao
    from diario
),

numerado as (
    select *, sum(abre_versao) over (partition by serial order by n_coleta) as versao
    from marcado
),

versoes as (
    select
        serial, versao, status, nome, ip, local, site, fabricante, modelo, firmware,
        min(data_coleta) as valido_de
    from numerado
    group by serial, versao, status, nome, ip, local, site, fabricante, modelo, firmware
)

select
    md5(serial || '#' || versao)                                          as sk_equipamento,
    serial,
    versao::integer                                                       as versao,
    status,
    nome,
    ip,
    local,
    site,
    fabricante,
    modelo,
    firmware,
    valido_de,
    lead(valido_de) over (partition by serial order by versao)            as valido_ate,
    lead(valido_de) over (partition by serial order by versao) is null    as vigente
from versoes
