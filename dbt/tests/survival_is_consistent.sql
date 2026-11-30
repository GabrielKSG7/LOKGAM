-- As curvas de sobrevivência fecham com quem entrou nelas: no dia 0 estão todos em risco, cada um
-- termina uma vez só (evento ou censura), e a curva nunca sobe nem sai de [0, 1].
with

totals as (
    select measure, max(cohort) as cohort, sum(events) + sum(censored) as ended,
           max(at_risk) filter (where day = 0) as at_start
    from {{ ref('gold_survival') }}
    group by measure
),

subjects as (
    select measure, count(*) as n from {{ ref('int_survival_subjects') }} group by measure
),

rises as (
    select measure, day
    from (select *, lag(survival) over (partition by measure order by day) as before from {{ ref('gold_survival') }})
    where survival > before or survival < 0 or survival > 1
)

select t.measure, 'contas não fecham' as problem
from totals t join subjects s using (measure)
where t.cohort <> s.n or t.ended <> s.n or t.at_start <> s.n
union all
select measure, 'curva sobe ou sai de [0, 1] no dia ' || day from rises
union all
select measure, 'começo depois do fim' from {{ ref('int_survival_subjects') }} where ended_at < started_at
