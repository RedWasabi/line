# Pre-registration: USD regime as a split on the listing-age rule

Written: 2026-12-02 (before FREEZE_DAY 2026-12-03). Edits to this file after the freeze are not allowed.

## Variable (one only)
- FRED DTWEXBGS, broad trade-weighted USD index, daily.
- Regime at signal time t: change over 30 days, using observations dated on or before t - 1 day (one-day publication lag).
  - `up` if change > +1%
  - `not_up` otherwise
- Cut-offs are fixed here and not fitted.

## Rule under test
Same as forward_log.py / report section G: stalled signal with listing age >= 378 days (`age_flag`).

## Hypothesis
The age gap (mean ex30 of the rule group minus the other stalled signals) is negative when USD is not rising (`not_up`).

## Why this variable
Earlier exploration (macro_test.py, IS+OOS, not a confirmation) showed:
- `not_up` buckets had a negative gap in IS and in OOS for the flat and down USD regimes (about -6 to -9 pp).
- The `up` bucket was the only one with a positive OOS gap (+4.5 pp).
Those are exploratory numbers from data already used, so they support the hypothesis but do not confirm it.

## Decision rule (primary test, fixed now)
Pass only if all of these hold once `not_up` has at least 60 resolved signals in each of the two groups:
1. Mean ex30 of the rule group is lower than the other stalled signals in `not_up`.
2. The gap is negative (sign only; no significance test is planned because of the small sample).

## Fail or inconclusive
- Fewer than 60 per group: no decision. Keep logging.
- The gap is positive in `not_up`: the hypothesis is rejected.
- The `up` group is reported as descriptive only and does not decide anything.

## Not part of this pre-registration
- No other macro variable is tested. The rest of macro_results.txt stays exploratory.
- No change to the live bot (`fade_monitor.py`). Logging the regime does not change the rule or any alert.
- HOLD (>= 2026-06-01) is not used for any decision.

## Known limits
- Forward signals may take months to reach 60 per group.
- Signals overlap in time, so the counts overstate independent evidence.
- Volume is still the market-cap proxy.
