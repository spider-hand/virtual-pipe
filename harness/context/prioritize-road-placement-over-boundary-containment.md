# Prioritize road placement over boundary containment

**Status** Suspended — replaced by [Require whole roads inside the selected area](require-whole-roads-inside-selected-area.md).

## Context

Virtual Pipe uses roads in a selected district to generate synthetic geometry for product demos. Requiring every geometry to fit entirely inside the district is especially restrictive for polygons: clipping, shrinking, or regenerating them can change their shape or affect the number of records produced.

## Decision

Use the selected district to scope road selection and prioritize placement along those roads. Allow generated geometries to extend beyond the district boundary.

The alternative is to enforce containment for every generated geometry through clipping, resizing, or regeneration. That provides strict geographic bounds, but introduces additional generation rules and can alter the intended shapes or generated counts. Road-based placement is more useful for the intended demos.

## Consequences

Geometry generation can follow roads without adjusting every shape to the administrative boundary. Generated geometries are not guaranteed to be entirely inside the selected district, so consumers requiring strict containment must account for that limitation.
