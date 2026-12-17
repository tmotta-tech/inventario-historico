-- Fotografia diária por site: quantos equipamentos ativos, sem resposta e baixados.
select
    data_coleta                                            as data,
    site,
    count(*) filter (where status = 'ativo')               as ativos,
    count(*) filter (where status = 'sem_resposta')        as sem_resposta,
    count(*) filter (where status = 'baixado')             as baixados,
    count(*) filter (where status <> 'baixado')            as em_inventario
from {{ ref('int_status_diario') }}
group by data_coleta, site
