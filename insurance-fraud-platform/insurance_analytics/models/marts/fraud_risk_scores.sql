{{ config(materialized='table') }}

-- Analytical customer risk scoring model.
--
-- This model does NOT determine whether fraud occurred.
-- It assigns a transparent score based on observable claim patterns.
--
-- Rules use RATES (share of a customer's claims), not raw counts, so a
-- customer is not flagged just for having many claims. Thresholds were
-- calibrated against the synthetic dataset (see README); a real dataset
-- would need to be re-calibrated, ideally with percentile-based cutoffs.

with customer_rates as (

    select
        *,
        high_value_claim_count * 1.0 / claim_count as high_value_rate,
        total_risk_indicators * 1.0 / claim_count as indicators_per_claim,
        claims_last_7_days * 1.0 / claim_count as recent_7d_share

    from {{ ref('fraud_features') }}

),

scored_customers as (

    select
        customer_id,

        claim_count,
        total_claim_value,
        average_claim_value,
        maximum_claim_value,
        distinct_claim_types,
        distinct_countries,
        high_value_claim_count,
        total_risk_indicators,
        claims_last_7_days,
        claims_last_30_days,

        (
            case when high_value_rate >= 0.50 then 3 else 0 end
            + case when indicators_per_claim >= 1.35 then 3 else 0 end
            + case when recent_7d_share >= 0.25 then 2 else 0 end
            + case when claim_count >= 50 then 2 else 0 end
        ) as risk_score

    from customer_rates

)

select
    *,

    case
        when risk_score <= 2
            then 'LOW'

        when risk_score <= 5
            then 'MEDIUM'

        else 'HIGH'
    end as risk_level

from scored_customers