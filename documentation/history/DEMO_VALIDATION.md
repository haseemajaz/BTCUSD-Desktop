# Forward-demo validation protocol

Run one unchanged ruleset for at least 4–8 weeks. Do not tune thresholds during
the observation window.

1. Use a broker demo account with the same symbol specification intended for
   later deployment.
2. Start the scanner. Qualified decisions are appended to
   `data/audit_events.jsonl` with a hash, rule version, data timestamp, filter
   context, and risk-plan result.
3. Copy `data/demo_outcomes.example.csv` to `data/demo_outcomes.csv`.
4. For each completed paper trade, record its audit `event_hash`, realized
   `pnl_r`, actual fills, and slippage.
5. Generate a report with `python demo_report.py`.

Minimum promotion evidence:

- at least 100 completed demo outcomes
- positive expectancy after observed costs
- acceptable drawdown under the fixed risk policy
- no single direction, session, or regime responsible for nearly all profit
- actual spread and slippage close to research assumptions
- no rule changes during the measured window

If a rule changes, increment the rule version in `AuditLogger` and restart the
validation clock. Live execution remains intentionally absent.

## Report input contract — v3.9.46

- A report requires one decision `rule_version`; linked admission labels must match. The label alone does not prove unchanged settings/code. Preserve mixed chains; do not relabel or delete rows to bypass verification. Start a separate reviewed fixed-rule validation window when needed.
- Minimum legacy CSV is `event_hash,pnl_r`. This remains user-declared R without broker authentication. Remove the dummy example row; its hash/R are not real evidence.
- Optional `trade_id` / `signal_id` require an explicit matching allowed admission. Trade IDs are canonical positive ASCII decimal in SQLite range.
- Optional `actual_entry` / `actual_exit` must both be supplied and positive finite, or both blank. `fill_slippage` may be signed but must be finite/representable. Unknown evidence stays blank, not invented zero fills.
- Optional `opened_utc` / `closed_utc` must be aware, no earlier than decision/admission, no later than report time, and ordered when both supplied.
- `outcome_evidence` describes what was supplied/linked, not broker fill or net-cash authentication. R is not recomputed from prices/costs/currency. Existing metric rounding remains.
- Minimal sample/time/expectancy criteria are not automatic promotion or profitability certification; independent net-cost reconciliation and untouched holdout/demo remain necessary.

## Report publication contract — v3.9.47

- All relative paths passed to `build_report`, `publish_report` or the CLI resolve under the packaged project directory, not the shell working directory. Use absolute paths for external evidence.
- `--output` must not alias audit JSONL, outcomes CSV or the audit's `.lock` companion. Stable path, symlink and existing hard-link aliases are rejected. Do not move/delete lock files while cooperating processes run.
- CSV follows Python's strict Excel dialect. Proper quoting supports commas, escaped quotes and multiline notes; malformed quoting aborts publication. This is not a complete broker-export schema validator.
- `audit_file_present` distinguishes absent and empty audit files. Both still yield zero audited decisions, not proof that the scanner ran successfully. Missing optional outcomes and minimal legacy rows retain prior semantics.
- Rejected input or destination leaves an existing report unchanged. Atomic JSON publication preserves it if replacement fails. Hostile filesystem races, directory durability across power loss, atomic audit/CSV snapshots and authenticated fills are not guaranteed.
