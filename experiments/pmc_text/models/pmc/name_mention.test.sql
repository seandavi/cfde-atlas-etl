-- test: one row per (passage, name)
SELECT pmcid, passage_index, name FROM lake.pmc.name_mention GROUP BY ALL HAVING count(*) > 1
