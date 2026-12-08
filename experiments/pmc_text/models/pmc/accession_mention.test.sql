-- test: one row per (passage, accession_type, accession)
SELECT pmcid, passage_index, accession_type, accession FROM lake.pmc.accession_mention GROUP BY ALL HAVING count(*) > 1
