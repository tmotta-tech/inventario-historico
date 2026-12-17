-- Normaliza a sujeira do coletor e deixa uma linha por equipamento por dia.
with origem as (
    select * from {{ source('bronze', 'coletas_inventario') }}
),

normalizado as (
    select
        data_coleta,
        coletado_em,
        upper(btrim(serial))                                              as serial,
        -- "SW-SEDE-01.CORP.LOCAL", "sw-sede-01" e "SW-SEDE-01" são o mesmo nome
        split_part(lower(btrim(sys_name)), '.', 1)                        as nome,
        btrim(ip_gerencia)::inet                                          as ip,
        -- "sede / 1andar / rack-a  " -> "SEDE/1ANDAR/RACK-A"
        upper(regexp_replace(regexp_replace(btrim(sys_location), '\s*/\s*', '/', 'g'), '\s+', ' ', 'g'))
                                                                          as local,
        case
            when sys_descr ilike 'Cisco IOS%' then 'Cisco'
            when sys_descr ilike 'ArubaOS%'   then 'Aruba'
        end                                                               as fabricante,
        coalesce(
            substring(sys_descr from 'Software, ([A-Za-z0-9-]+) Software'),
            substring(sys_descr from 'ArubaOS \(([^)]+)\)')
        )                                                                 as modelo,
        substring(sys_descr from 'Version ([^ ,]+)')                      as firmware,
        sys_uptime_s
    from origem
    where nullif(btrim(serial), '') is not null
),

-- O coletor às vezes responde duas vezes pelo mesmo equipamento no mesmo dia.
ordenado as (
    select
        *,
        row_number() over (partition by data_coleta, serial order by coletado_em desc) as ordem
    from normalizado
)

select
    data_coleta, coletado_em, serial, nome, ip, local,
    split_part(local, '/', 1) as site,
    fabricante, modelo, firmware, sys_uptime_s
from ordenado
where ordem = 1
