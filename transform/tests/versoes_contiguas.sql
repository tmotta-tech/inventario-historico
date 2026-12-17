-- Cada versão termina exatamente quando a próxima começa, sem buracos.
select serial, versao
from (
    select
        serial, versao, valido_de, valido_ate,
        lead(valido_de) over (partition by serial order by versao) as proxima
    from {{ ref('dim_equipamento') }}
) v
where valido_ate is distinct from proxima
   or valido_ate <= valido_de
