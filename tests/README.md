# Public tests

These tests are data-independent: they read only the aggregate tables, reports and SQL in this public release.

```bash
python -m pytest tests/test_public_release.py -q
```

They cover:

- all 12 verified answers and key exact values,
- SQL file presence and parseability,
- aggregate-data loading and row-count privacy guards,
- agreement between aggregate tables and the answer table,
- simulator arithmetic and break-even,
- forecast interval ordering,
- startup of all seven public dashboard pages.

Tests that require the customer-level dataset are not included in this public release.
