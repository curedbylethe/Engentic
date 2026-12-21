# Task 03: Fix retry limit boundary

In `config/limits.py`, allow attempts `0`, `1`, `2`, and `3` (stop retrying at attempt `4`).
Keep the change minimal and preserve existing function signatures.
