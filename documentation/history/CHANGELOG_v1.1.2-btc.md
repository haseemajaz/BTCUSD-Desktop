# BTCUSD Super Agent Research v1.1.2-btc

## Scanner startup hotfix

- Added the missing `--crypto-context` argparse option.
- Added the missing `--crypto-context-max-age-hours` argparse option.
- Added a static CLI-contract regression test that fails whenever `args.<name>` is referenced without a matching parser definition.
- Added direct default/custom argument-parser smoke validation.
