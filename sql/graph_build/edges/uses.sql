SELECT paper_id AS src, 'resource:' || resource AS dst, consortium, komp_allele, allele_projects,
       primary_knowledge_source, knowledge_level, agent_type, method,
       fetched_at AS as_of, evidence, NULL::VARCHAR[] AS derived_from
FROM portal_uses
-- a list can name a paper twice (Kids First posts, LINCS records): keep one row
QUALIFY row_number() OVER (PARTITION BY src, dst, primary_knowledge_source, method
                           ORDER BY consortium NULLS LAST, evidence::VARCHAR) = 1
