-- Curvas de sobrevivência (Kaplan-Meier) dos ports, uma linha por medida e por dia desde o começo.
--
-- survival é a fração estimada que ainda não teve o evento depois de `day` dias: sair da lista
-- (listed) ou cair pela primeira vez (online). at_risk é quantos ainda estavam sendo observados no
-- começo do dia; events e censored, quantos terminaram nele. Quem foi censurado conta como em risco
-- até o dia em que deixou de ser observado, e não como evento.
--
-- Com poucas semanas de coleta, a cauda da curva se apoia em poucos casos: leia junto com at_risk.
with

subjects as (
    select * from {{ ref('int_survival_subjects') }}
),

days as (
    select s.measure, d.day
    from (select measure, max(days) as last_day from subjects group by measure) s,
         lateral (select unnest(range(0, s.last_day + 1)) as day) d
),

counts as (
    select
        d.measure,
        d.day,
        count(s.subject) filter (where s.days >= d.day) as at_risk,
        count(s.subject) filter (where s.days = d.day and s.event) as events,
        count(s.subject) filter (where s.days = d.day and not s.event) as censored
    from days d
    left join subjects s using (measure)
    group by d.measure, d.day
)

select
    measure,
    day,
    at_risk,
    events,
    censored,
    round(product(case when at_risk > 0 then 1 - events / at_risk else 1 end)
        over (partition by measure order by day rows between unbounded preceding and current row), 4) as survival,
    (select count(*) from subjects s where s.measure = c.measure) as cohort
from counts c
