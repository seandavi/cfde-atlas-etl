-- Program-level reuse and deposit (#152): which papers REUSE a CFDE program's data, which
-- DEPOSIT data into a program's resources, and how many reuse two or more programs, by funding
-- group. Reuse and deposit are separate outcomes: a lab putting its own data into Metabolomics
-- Workbench contributes to the program but doesn't reuse Common Fund data.
-- A (paper, program) pair is reuse when the reuse classifier labels the (paper, program) pair
-- reuse or mixed, or labels reuse/mixed a (paper, dataset) pair whose dataset is the program's
-- (hosted_by for DCC datasets, attributed_to for repository datasets) with attribution yes
-- (>= 0.5) where asked. It is deposit the same way with relation deposit; asserted deposit links
-- (DCC records, repository paper links) are in `mentions` too. Relations come from ONE label
-- method (graph_pgq --label-method). Only program resources count (hosted_by also points at
-- repositories such as dbGaP and GEO); a program component (Bridge2AI-Voice, CM4AI) counts as
-- its program. Groups: papers funded by a CFDE R03, other CFDE awardee papers, everyone else.
-- Tables program_use and paper_group: setup/program_use.sql.
WITH per_paper AS (
    SELECT paper,
           count(DISTINCT program) FILTER (WHERE use = 'reuse') AS n_reused,
           count(DISTINCT program) FILTER (WHERE use = 'deposit') AS n_deposited,
           list_sort(list_distinct(list(route) FILTER (WHERE use = 'reuse'))) AS reuse_routes
    FROM program_use GROUP BY paper
)
SELECT g.grp,
       count(*) FILTER (WHERE n_reused > 0) AS reusing,
       count(*) FILTER (WHERE n_reused >= 2) AS reusing_2plus,
       round(100.0 * count(*) FILTER (WHERE n_reused >= 2)
             / nullif(count(*) FILTER (WHERE n_reused > 0), 0), 1) AS pct_reusing_2plus,
       count(*) FILTER (WHERE n_deposited > 0) AS depositing,
       count(*) FILTER (WHERE n_deposited > 0 AND n_reused = 0) AS deposit_only,
       count(*) FILTER (WHERE reuse_routes = ['dataset_pair']) AS reuse_only_via_dataset_pair
FROM per_paper JOIN paper_group g USING (paper)
GROUP BY g.grp ORDER BY g.grp
