-- same_as (#113): a name-keyed person that may be an ORCID-keyed person. Candidates: an
-- author record (Europe PMC) carries both the ORCID and that name key. One row per
-- (name, ORCID, method), so evaluation picks strict or loose identity:
--   orcid_author_record    the record states the ORCID under that name (always present).
--                          The name node may still pool several people: n_orcids > 1.
--   coauthor_overlap-v1    and the name node shares a coauthor (by name key) with the
--                          ORCID node, on papers with <= 50 authors.
--   institution_overlap-v1 and the name node shares an org with the ORCID node
--                          (affiliated, or held_by of a grant the name node is PI of).
WITH pair AS (
    SELECT name_key AS src, person AS dst, list_sort(list(DISTINCT paper)) AS papers,
           max(fetched_at) AS as_of
    FROM authorship
    WHERE orcid IS NOT NULL AND name_key IN (SELECT node_id FROM n_person)
    GROUP BY ALL
),
pair_n AS (SELECT *, count(*) OVER (PARTITION BY src) AS n_orcids FROM pair),
-- ponytail: consortium papers (> 50 authors) would make everyone a coauthor; skipped.
coauthor AS (
    SELECT DISTINCT a.person, b.name_key AS co
    FROM authorship a
    JOIN authorship b ON b.paper = a.paper AND b.position <> a.position
    WHERE a.n_authors <= 50
      AND (a.person IN (SELECT src FROM pair) OR a.person IN (SELECT dst FROM pair))
),
shared_coauthor AS (
    SELECT p.src, p.dst, list_sort(list(cn.co)) AS shared
    FROM pair p
    JOIN coauthor cn ON cn.person = p.src
    JOIN coauthor co ON co.person = p.dst AND co.co = cn.co
    WHERE cn.co <> p.src
    GROUP BY ALL
),
person_org AS (
    SELECT src AS person, dst AS org FROM e_affiliated
    UNION
    SELECT p.src, h.dst FROM e_pi_of p JOIN e_held_by h ON h.src = p.dst
),
shared_org AS (
    SELECT p.src, p.dst, list_sort(list(DISTINCT n.org)) AS shared
    FROM pair p
    JOIN person_org n ON n.person = p.src
    JOIN person_org o ON o.person = p.dst AND o.org = n.org
    GROUP BY ALL
),
rows AS (
    SELECT src, dst, 'orcid_author_record' AS method, 'knowledge_assertion' AS knowledge_level,
           to_json({papers: papers}) AS evidence
    FROM pair
    UNION ALL
    SELECT src, dst, 'coauthor_overlap-v1', 'prediction',
           to_json({n_shared: len(shared), shared_coauthors: shared[:10]})
    FROM shared_coauthor
    UNION ALL
    SELECT src, dst, 'institution_overlap-v1', 'prediction',
           to_json({n_shared: len(shared), shared_orgs: shared[:10]})
    FROM shared_org
)
SELECT r.src, r.dst, p.n_orcids::INT AS n_orcids,
       CASE WHEN r.method = 'orcid_author_record' THEN 'epmc' ELSE 'cfde-atlas:inferred' END
           AS primary_knowledge_source,
       r.knowledge_level, 'automated_agent' AS agent_type, r.method,
       p.as_of, r.evidence, NULL::VARCHAR[] AS derived_from
FROM rows r
JOIN pair_n p USING (src, dst)
