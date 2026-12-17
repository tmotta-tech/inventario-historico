-- Uma linha por mudança detectada, com o tipo e o "de -> para" de cada atributo.
with v as (
    select
        *,
        lag(status)   over w as status_ant,
        lag(nome)     over w as nome_ant,
        lag(ip)       over w as ip_ant,
        lag(local)    over w as local_ant,
        lag(modelo)   over w as modelo_ant,
        lag(firmware) over w as firmware_ant
    from {{ ref('dim_equipamento') }}
    window w as (partition by serial order by versao)
),

comparado as (
    select
        *,
        array_remove(array[
            case when nome     is distinct from nome_ant     then 'nome'     end,
            case when ip       is distinct from ip_ant       then 'ip'       end,
            case when local    is distinct from local_ant    then 'local'    end,
            case when modelo   is distinct from modelo_ant   then 'modelo'   end,
            case when firmware is distinct from firmware_ant then 'firmware' end
        ], null) as atributos
    from v
    where versao > 1 or status_ant is null
)

select
    sk_equipamento,
    serial,
    valido_de                                                             as data,
    nome,
    site,
    case
        when status_ant is null                                  then 'instalacao'
        when status = 'baixado'                                  then 'baixa'
        when status_ant = 'baixado'                              then 'reativacao'
        when status = 'sem_resposta' and status_ant = 'ativo'    then 'sem_resposta'
        when status = 'ativo' and status_ant = 'sem_resposta'    then 'retorno'
        when cardinality(atributos) > 1                          then 'multiplas'
        when atributos = array['nome']                           then 'renomeacao'
        when atributos = array['local']                          then 'mudanca_local'
        when atributos = array['firmware']                       then 'atualizacao_firmware'
        when atributos = array['ip']                             then 'troca_ip'
        when atributos = array['modelo']                         then 'troca_modelo'
        else 'outra'
    end                                                                   as tipo,
    case when status_ant is null then '{}'::text[] else atributos end     as atributos_alterados,
    nullif(concat_ws('; ',
        case when status_ant is not null and status is distinct from status_ant
             then 'status: ' || status_ant || ' -> ' || status end,
        case when status_ant is not null and 'nome' = any(atributos)
             then 'nome: ' || nome_ant || ' -> ' || nome end,
        case when status_ant is not null and 'ip' = any(atributos)
             then 'ip: ' || host(ip_ant) || ' -> ' || host(ip) end,
        case when status_ant is not null and 'local' = any(atributos)
             then 'local: ' || local_ant || ' -> ' || local end,
        case when status_ant is not null and 'firmware' = any(atributos)
             then 'firmware: ' || firmware_ant || ' -> ' || firmware end
    ), '')                                                                as detalhe
from comparado
