-- Dias em que o coletor rodou. Dia sem coleta não é dia sem resposta.
select
    data_coleta,
    row_number() over (order by data_coleta) as n_coleta
from {{ source('bronze', 'cargas') }}
