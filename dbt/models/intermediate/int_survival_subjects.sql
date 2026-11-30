-- Quem entra nas curvas de sobrevivência, com o começo, o fim e se o fim foi o evento ou a censura.
--
-- Duas medidas:
--   listed  um port que a coleta viu chegar, até sair da lista. Os do primeiro retrato ficam de
--           fora, porque não se sabe há quanto tempo já estavam lá.
--   online  uma versão listada que estava no ar na primeira conferência, até a primeira vez que a
--           conferência a viu fora do ar. "Instável" e "não conferido" não contam como queda.
--
-- Quem ainda não teve o evento é censurado: na última coleta (listed), ou quando saiu da lista ou na
-- última conferência (online). A precisão é de um dia, a de uma coleta e uma conferência por dia.
with

last_collect as (
    select max(run_at) as at from {{ ref('stg_catalog_runs') }}
),

last_check as (
    select source, max(run_at) as at from {{ ref('stg_status_runs') }} group by source
),

listed as (
    select
        'listed' as measure,
        p.port_id as subject,
        p.first_seen as started_at,
        coalesce(p.removed_at, c.at) as ended_at,
        not p.listed as event
    from {{ ref('int_ports') }} p
    cross join last_collect c
    where p.first_seen_basis = 'added'
),

first_online as (
    select source, key, started_at
    from {{ ref('int_state_intervals') }}
    where is_first and state = 'online'
),

first_offline as (
    select source, key, min(started_at) as at
    from {{ ref('int_state_intervals') }}
    where state = 'offline'
    group by source, key
),

observed_until as (
    select i.source, i.key, max(coalesce(i.ended_at, c.at)) as at
    from {{ ref('int_state_intervals') }} i
    join last_check c using (source)
    group by i.source, i.key
),

online as (
    select
        'online' as measure,
        f.source || ':' || f.key as subject,
        f.started_at,
        coalesce(o.at, u.at) as ended_at,
        o.at is not null as event
    from first_online f
    join observed_until u using (source, key)
    left join first_offline o using (source, key)
)

select
    *,
    cast(floor(epoch(ended_at - started_at) / 86400) as integer) as days
from (select * from listed union all select * from online)
