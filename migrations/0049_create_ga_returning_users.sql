-- 0049 — Returning users per GA4 property, with a spike flag (#149). Written by flows.ga.

CREATE TABLE IF NOT EXISTS raw.ga_returning_daily (
    property_id     TEXT NOT NULL,
    event_date      DATE NOT NULL,
    returning_users INTEGER NOT NULL,
    trailing_median DOUBLE PRECISION,
    is_spike        BOOLEAN NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (property_id, event_date)
);
COMMENT ON TABLE raw.ga_returning_daily IS
    'GA4 activeUsers with newVsReturning = returning, one row per property and day since its '
    'first data. is_spike: over 5 times the median of the 28 days before (trailing_median) and '
    'at least 20 users. Rebuilt per property on every load from the staged ga_returning_users.';

CREATE OR REPLACE VIEW analytics.ga_returning_users AS
WITH d AS (
    SELECT property_id, 'month' AS period_kind, to_char(event_date, 'YYYY-MM') AS period,
           event_date, returning_users, is_spike, fetched_at
    FROM raw.ga_returning_daily
    UNION ALL
    SELECT property_id, 'federal_fiscal_year', 'FY' || to_char(event_date + interval '3 months', 'YYYY'),
           event_date, returning_users, is_spike, fetched_at
    FROM raw.ga_returning_daily
)
SELECT
    d.property_id,
    p.display_name,
    p.hostname,
    p.dcc,
    d.period_kind,
    d.period,
    sum(d.returning_users) AS returning_user_days,
    coalesce(sum(d.returning_users) FILTER (WHERE NOT d.is_spike), 0) AS returning_user_days_without_flagged,
    count(*) FILTER (WHERE d.is_spike) AS flagged_days,
    count(*) AS days,
    min(d.event_date) AS first_day,
    max(d.event_date) AS last_day,
    max(d.fetched_at) AS data_refreshed_at
FROM d
JOIN raw.ga_properties p USING (property_id)
GROUP BY d.property_id, p.display_name, p.hostname, p.dcc, d.period_kind, d.period;
COMMENT ON VIEW analytics.ga_returning_users IS
    'Returning users of CFDE program (DCC) websites per month and federal fiscal year, from '
    'Google Analytics without bot cleaning. Most automated traffic is counted as new users, so '
    'returning users are close to clean, but automated events of several days do get in: when '
    'flagged_days > 0, give both totals and say so. Compare a site with itself over time, not '
    'sites with each other. The five CFDE center sites are not here (#148).';
COMMENT ON COLUMN analytics.ga_returning_users.property_id IS 'GA4 property id.';
COMMENT ON COLUMN analytics.ga_returning_users.display_name IS 'Website name.';
COMMENT ON COLUMN analytics.ga_returning_users.hostname IS 'Main host name of the website.';
COMMENT ON COLUMN analytics.ga_returning_users.dcc IS 'CFDE program the website belongs to.';
COMMENT ON COLUMN analytics.ga_returning_users.period_kind IS 'month or federal_fiscal_year (October to September).';
COMMENT ON COLUMN analytics.ga_returning_users.period IS 'YYYY-MM, or FYyyyy.';
COMMENT ON COLUMN analytics.ga_returning_users.returning_user_days IS
    'Sum of daily returning users: someone back on three days counts three times. Not unique people.';
COMMENT ON COLUMN analytics.ga_returning_users.returning_user_days_without_flagged IS
    'The same sum without flagged days. A lower bound: real use on those days is left out too.';
COMMENT ON COLUMN analytics.ga_returning_users.flagged_days IS
    'Days with over 5 times the median of the 28 days before and at least 20 returning users. '
    'Usually automated traffic, but also the first weeks of a new site or of its tracking. An '
    'event longer than about two weeks stops being flagged.';
COMMENT ON COLUMN analytics.ga_returning_users.days IS 'Days covered; fewer than the whole period at either end.';
COMMENT ON COLUMN analytics.ga_returning_users.first_day IS 'First day covered.';
COMMENT ON COLUMN analytics.ga_returning_users.last_day IS 'Last day covered.';
COMMENT ON COLUMN analytics.ga_returning_users.data_refreshed_at IS 'When the rows were loaded.';
