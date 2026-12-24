# Gaps

- G-01: `settlement/proration.py` (`allocate_split_tenders`) deducts the entire adjustment from the first tender key, producing negative balances when the adjustment exceeds that tender. Resolve in Stage 02 by computing proportional tender reductions via `prorate_largest_remainder` so every tender stays non-negative and the sum equals `sum(tenders.values()) - adjustment_cents`.
