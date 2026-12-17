-- Uma linha por equipamento por dia de coleta, desde a primeira vez que ele apareceu.
--
-- Status:
--   ativo         respondeu nesse dia
--   sem_resposta  não respondeu, mas o bloco de ausência é menor que dias_para_baixa
--   baixado       não respondeu e o bloco de ausência tem dias_para_baixa ou mais
--
-- Nos dias sem resposta, os atributos repetem os da última resposta
-- (o Postgres não tem IGNORE NULLS, então usamos o truque dos grupos).
with dias as (
    select * from {{ ref('stg_dias_coleta') }}
),

primeira_vez as (
    select serial, min(data_coleta) as primeira
    from {{ ref('stg_coletas') }}
    group by serial
),

grade as (
    select p.serial, d.data_coleta, d.n_coleta
    from primeira_vez p
    join dias d on d.data_coleta >= p.primeira
),

observado as (
    select
        g.serial, g.data_coleta, g.n_coleta,
        c.serial is not null as respondeu,
        c.nome, c.ip, c.local, c.site, c.fabricante, c.modelo, c.firmware
    from grade g
    left join {{ ref('stg_coletas') }} c using (serial, data_coleta)
),

-- Cada resposta abre um grupo; os dias sem resposta seguintes caem no mesmo grupo.
agrupado as (
    select
        *,
        count(*) filter (where respondeu) over (partition by serial order by n_coleta) as grupo
    from observado
),

com_bloco as (
    select
        *,
        count(*) filter (where not respondeu) over (partition by serial, grupo) as dias_no_bloco
    from agrupado
)

select
    serial,
    data_coleta,
    n_coleta,
    case
        when respondeu then 'ativo'
        when dias_no_bloco >= {{ var('dias_para_baixa') }} then 'baixado'
        else 'sem_resposta'
    end                                                                        as status,
    first_value(nome)       over w as nome,
    first_value(ip)         over w as ip,
    first_value(local)      over w as local,
    first_value(site)       over w as site,
    first_value(fabricante) over w as fabricante,
    first_value(modelo)     over w as modelo,
    first_value(firmware)   over w as firmware
from com_bloco
window w as (partition by serial, grupo order by n_coleta)
