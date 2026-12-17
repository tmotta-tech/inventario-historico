-- "Como era o inventário na sexta-feira, 20/11?"
-- Compile com: dbt compile --select inventario_na_sexta
select site, nome, serial, host(ip) as ip, local, firmware, status
from ({{ inventario_em("'2026-11-20'") }}) as inv
order by site, nome
