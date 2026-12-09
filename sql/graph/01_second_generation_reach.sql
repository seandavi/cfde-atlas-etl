-- CoC Q1: second-generation reach.
-- CFDE grant -> awardee paper -> citing paper -> the citing paper's grant -> that grant's org.
SELECT cfde_grant,
       count(DISTINCT citing_paper)     AS citing_papers,
       count(DISTINCT downstream_grant) AS downstream_grants,
       count(DISTINCT org)              AS downstream_orgs
FROM GRAPH_TABLE (cfde
    MATCH (g:grant_ WHERE g.cfde)<-[f1:funded_by]-(p:paper)<-[c:cites]-(q:paper)
          -[f2:funded_by]->(g2:grant_)-[h:held_by]->(o:org)
    COLUMNS (g.node_id AS cfde_grant, q.node_id AS citing_paper,
             g2.node_id AS downstream_grant, o.node_id AS org)
)
WHERE downstream_grant <> cfde_grant
GROUP BY cfde_grant
ORDER BY downstream_orgs DESC
LIMIT 15;
