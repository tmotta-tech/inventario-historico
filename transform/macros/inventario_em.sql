{#
  Inventário como estava numa data qualquer: a versão de cada equipamento
  vigente naquele dia. Equipamentos baixados ficam de fora.
  Uso:  select * from ({{ inventario_em("'2026-11-20'") }}) as inv
#}
{% macro inventario_em(data) -%}
    select *
    from {{ ref('dim_equipamento') }}
    where valido_de <= {{ data }}::date
      and (valido_ate is null or valido_ate > {{ data }}::date)
      and status <> 'baixado'
{%- endmacro %}
