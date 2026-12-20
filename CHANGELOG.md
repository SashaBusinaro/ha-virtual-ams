# Changelog

## [1.1.0](https://github.com/SashaBusinaro/ha-virtual-ams/compare/v1.0.0...v1.1.0) (2026-12-20)


### Features

* add proportional deduction on failed prints and harden spool/card logic ([0962d78](https://github.com/SashaBusinaro/ha-virtual-ams/commit/0962d78e79f567d4105e8e7a5166aa7d23324f70))

## [1.0.0] - 2026-05-19

### Features

- Initial release: virtual AMS filament inventory manager for Bambulab A1
- Event-driven coordinator tracking spool sensor and print state
- Automatic weight deduction after each successful print
- Services: `register_spool`, `update_spool`, `remove_spool`
- Lovelace card with inline register/edit forms, inventory list, and active spool view
- Bilingual UI: English and Italian
- Auto-registration of the Lovelace card resource on setup
