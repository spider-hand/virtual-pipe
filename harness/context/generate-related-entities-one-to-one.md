# Generate related entities one-to-one

**Status** Suspended

Replaced by [Assign foreign keys by sampled record groups](assign-foreign-keys-by-sampled-record-groups.md).

## Context

Virtual Pipe generates synthetic datasets for product demos. Some ingestion pipelines fail when an entity has no related record, even when existing foreign keys point to valid records. Demo datasets should provide complete related data with little configuration.

## Decision

Generate related entities one-to-one, giving each record a corresponding related record while keeping record counts and assignment simple.

An alternative is to allow many-to-one relationships and coordinate record counts and assignments so every entity still has related data. That can represent shared references, but requires additional allocation rules. For demo preparation, predictable counts and complete related data take priority over reproducing relationship cardinalities from the sample.

## Consequences

Related data is populated without increasing record counts to cover uncertain assignments. This reduces failures caused by missing related records and makes dataset sizes easier to predict.

The generated data does not reproduce multiple records sharing the same referenced record. Complete relationships also do not guarantee compliance with destination-specific ingestion constraints.
