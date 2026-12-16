-- Fails if the scoring rules stop separating customers
-- (for example, everyone ends up in a single risk level).

select 'risk levels collapsed' as problem
from (
    select count(distinct risk_level) as levels
    from {{ ref('fraud_risk_scores') }}
)
where levels < 2