# Raw telemetry dataset

## archives/

The complete original telemetry dataset:

- 20 normal observations;
- 100 fault injection observations;
- 5 fault scenarios with 20 observations per scenario.

Each ZIP archive contains one observation with four files:

- metadata.json
- locust_stats.json
- logs.jsonl
- metrics.jsonl

Archives are the canonical source of raw data for the ETL pipeline.
They are stored using Git LFS.

## runs_example/

Local uncompressed examples for manual inspection:
one normal observation and one observation per fault scenario.

This directory is excluded from version control.

## runs/

Optional working directory for legacy collection and analysis scripts.
Uncompressed observations are excluded from version control.

Raw archives must not be modified during ETL processing.
