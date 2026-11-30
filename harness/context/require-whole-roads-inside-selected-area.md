# Require whole roads inside the selected area

**Status** Accepted

## Context

The previous [road placement decision](prioritize-road-placement-over-boundary-containment.md) allowed roads intersecting the selected area to produce entities even when part of the road was outside it. Datasets should instead assign entities only to roads wholly covered by the selected district or prefecture, keeping related files aligned on the same roads.

## Decision

Select whole roads that lie inside or on the boundary of the selected area. Exclude any road with a portion outside the area from every generated file, including related records. Boundary contact alone does not exclude a road.

Continuing to use intersecting roads would preserve more records but would assign entities to roads extending outside the selected area. Clipping those roads would preserve their interior portions but change the source road geometry. Whole-road selection gives each retained road one consistent assignment across files.

Generated polygons may still extend beyond the boundary because they have width. Strict polygon containment would require placement adjustments or shape changes; preserving the existing road-based placement and polygon dimensions takes priority.

## Consequences

New generations can contain fewer records, and generation fails through the existing no-roads behavior if no eligible roads remain. Existing generated datasets are unchanged. Retained roads keep sequential keys and one-to-one related records. Road containment does not guarantee containment of every generated polygon.
