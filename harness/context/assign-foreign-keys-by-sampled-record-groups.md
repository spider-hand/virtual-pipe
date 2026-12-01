# Assign foreign keys by sampled record groups

**Status** Accepted

## Context

An uploaded file can contain multiple foreign keys to the same entity or to different entities. Rejecting multiple foreign keys prevents generating datasets such as pipes with start and end node references. Always assigning the corresponding target row would also collapse distinct reference roles into the same record.

## Decision

Keep one generated row per road in every file. Within each source file, compare foreign-key columns referencing the same entity across all sampled rows. Columns with identical values in every row share a record group; one differing value creates a separate group. Null and empty strings are equivalent missing values, but a missing value differs from a nonmissing value. With no sampled rows, all references to the same entity share one group.

Assign consecutive `row_offset` values from zero to groups in column order, independently for each referenced entity. Select the target row using the source row position plus the offset, wrapping at the end. Fail generation when the number of groups exceeds the target row count. Saved foreign keys without an offset retain offset zero.

Random assignment or reproducing sample relationship cardinalities could produce more varied data, but would require allocation rules and could leave target records unreferenced. Deterministic offsets retain predictable counts and cover every target record for each foreign key while preserving sampled equality between columns.

## Consequences

Files can reference multiple entities and multiple records of the same entity. Generation must wait for every referenced file and validate sample-derived groups before saving analysis results.

Relationships reflect at most the sampled rows, rather than the entire source dataset. An offset denotes a distinct record group, not a spatial connection or a source-data ordering constraint. Circular assignment can connect the final generated row to the first, and small datasets can fail when there are too many distinct groups.
