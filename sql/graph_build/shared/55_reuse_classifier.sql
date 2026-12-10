-- Reuse classifier (#136): flows.reuse_classifier stages one prediction per (paper, dataset) and
-- (paper, program) pair with mention text. Optional: with no staged run the rows are skipped.
-- Thresholds (docs/reuse/classifier.md): relation is the coarse class (deposit; reuse = any
-- reuse_*; reference = mention_only + unclear) when its summed probability is >= 0.6, else
-- unclear. attribution_probability is passed through (>= 0.5 reads as yes).
CREATE OR REPLACE TEMP TABLE reuse_pred AS
    WITH p AS (
        SELECT *, use_type_probabilities AS pr
        FROM read_json('{{staged?:reuse_classifier}}/predictions.ndjson.gz', columns = {
            kind: 'VARCHAR', src: 'VARCHAR', dst: 'VARCHAR', attribution_route: 'VARCHAR',
            model: 'VARCHAR', method: 'VARCHAR', input_sha: 'VARCHAR', n_mentions: 'INTEGER',
            use_type: 'VARCHAR', use_type_probability: 'DOUBLE',
            use_type_probabilities: 'STRUCT(deposit DOUBLE, reuse_analysis DOUBLE,
                reuse_methods DOUBLE, reuse_background DOUBLE, mention_only DOUBLE, unclear DOUBLE)',
            attribution_probability: 'DOUBLE', classified_at: 'TIMESTAMPTZ'})
    ), c AS (
        SELECT *, pr.deposit AS p_deposit,
               pr.reuse_analysis + pr.reuse_methods + pr.reuse_background AS p_reuse,
               pr.mention_only + pr.unclear AS p_reference
        FROM p
    )
    SELECT *, greatest(p_deposit, p_reuse, p_reference) AS relation_probability,
           CASE WHEN greatest(p_deposit, p_reuse, p_reference) < 0.6 THEN 'unclear'
                WHEN p_deposit >= greatest(p_reuse, p_reference) THEN 'deposit'
                WHEN p_reuse >= p_reference THEN 'reuse'
                ELSE 'reference' END AS relation
    FROM c;

CREATE OR REPLACE MACRO reuse_pred_edges(k) AS TABLE
    SELECT src, dst, relation, use_type, use_type_probability, relation_probability,
           attribution_probability,
           'cfde-atlas:reuse_classifier' AS primary_knowledge_source,
           'prediction' AS knowledge_level, 'computational_model' AS agent_type, method,
           classified_at AS as_of,
           to_json({model: model, input_sha: input_sha, n_mentions: n_mentions,
                    use_type_probabilities: use_type_probabilities,
                    attribution_route: attribution_route}) AS evidence,
           NULL::VARCHAR[] AS derived_from
    FROM reuse_pred WHERE kind = k;

-- ONE label method for anything that counts relations (#136): the classifier where it has a row
-- for the pair, heuristic-v1 only where it has none; asserted links (repository paper links,
-- DCC records, 4DN) always count. Change label_method() to compare methods; never union them.
-- Table macro: e_mentions is built after shared/. scripts/graph_pgq.py applies the same rule.
CREATE OR REPLACE MACRO label_method() AS 'clef-flash-v1';
CREATE OR REPLACE MACRO labeled_mentions() AS TABLE
    SELECT * FROM e_mentions WHERE knowledge_level = 'knowledge_assertion'
    UNION ALL
    SELECT * FROM e_mentions WHERE method = label_method()
    UNION ALL
    SELECT * FROM e_mentions h
    WHERE h.method = 'heuristic-v1' AND NOT EXISTS (
        SELECT 1 FROM e_mentions c WHERE c.method = label_method() AND c.src = h.src AND c.dst = h.dst);
