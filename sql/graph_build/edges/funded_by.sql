-- reporter and reporter_citing are both RePORTER publication links: one row.
SELECT src, dst, primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, max(as_of) AS as_of,
       CASE WHEN primary_knowledge_source = 'epmc'
            THEN to_json({grant_ids: list_sort(list_distinct(flatten(list(grant_ids))))})
       END AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (SELECT *, CASE WHEN source LIKE 'reporter%' THEN 'nih:reporter' ELSE source END
                    AS primary_knowledge_source
      FROM funded_by)
GROUP BY src, dst, primary_knowledge_source
