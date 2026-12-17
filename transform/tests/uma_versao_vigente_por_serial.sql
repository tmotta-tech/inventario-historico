select serial, count(*) filter (where vigente) as vigentes
from {{ ref('dim_equipamento') }}
group by serial
having count(*) filter (where vigente) <> 1
