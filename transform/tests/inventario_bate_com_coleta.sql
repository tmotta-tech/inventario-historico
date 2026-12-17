-- Num dia com coleta, o inventário ativo reconstruído a partir das versões
-- tem que ser exatamente o conjunto de seriais que respondeu naquele dia.
with reconstruido as (
    select d.data_coleta, e.serial
    from {{ ref('stg_dias_coleta') }} d
    join {{ ref('dim_equipamento') }} e
      on e.valido_de <= d.data_coleta
     and (e.valido_ate is null or e.valido_ate > d.data_coleta)
     and e.status = 'ativo'
),
coletado as (
    select data_coleta, serial from {{ ref('stg_coletas') }}
)
(select * from reconstruido except select * from coletado)
union all
(select * from coletado except select * from reconstruido)
