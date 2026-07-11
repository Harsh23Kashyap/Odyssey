# Table 4. Per-query operator coverage (5 representative TPC-H queries)

| Query | Scan | Join | Aggregate | Sort | Filter | Repartition | Description |
|---|---|---|---|---|---|---|---|
| Q1 | yes | no | yes | yes | yes | no | scan + heavy aggregation |
| Q6 | yes | no | no | no | yes | no | scan + filter (range + BETWEEN) |
| Q3 | yes | yes (3-way) | yes | yes | yes | yes | scan + 3-way join + sort + group-by |
| Q9 | yes | yes (6-way) | yes | no | yes | yes | scan + 6-way join + heavy aggregation |
| Q18 | yes | yes (RightSemi) | yes | yes | yes | yes | scan + decorrelated subquery + sort + group-by |
