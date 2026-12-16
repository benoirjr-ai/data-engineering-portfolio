"""Show how customer risk features are distributed in the warehouse."""

import duckdb

con = duckdb.connect("warehouse/insurance_analytics.duckdb", read_only=True)

con.sql(
    """
    with rates as (
        select
            claim_count,
            high_value_claim_count * 1.0 / claim_count as high_value_rate,
            total_risk_indicators * 1.0 / claim_count as indicators_per_claim,
            claims_last_7_days * 1.0 / claim_count as recent_7d_share
        from fraud_features
    )
    select 'claim_count' as metric,
           min(claim_count) as min,
           quantile_cont(claim_count, 0.5) as median,
           max(claim_count) as max
    from rates
    union all
    select 'high_value_rate',
           round(min(high_value_rate), 2),
           round(quantile_cont(high_value_rate, 0.5), 2),
           round(max(high_value_rate), 2)
    from rates
    union all
    select 'indicators_per_claim',
           round(min(indicators_per_claim), 2),
           round(quantile_cont(indicators_per_claim, 0.5), 2),
           round(max(indicators_per_claim), 2)
    from rates
    union all
    select 'recent_7d_share',
           round(min(recent_7d_share), 2),
           round(quantile_cont(recent_7d_share, 0.5), 2),
           round(max(recent_7d_share), 2)
    from rates
    """
).show()