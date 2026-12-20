# Changelog

## [2.0.0](https://github.com/SashaBusinaro/ha-virtual-ams/compare/v1.1.0...v2.0.0) (2026-12-20)


### ⚠ BREAKING CHANGES

* 

### Features

* modernize integration to HA 2026.12 standards and harden persistent storage ([14502f6](https://github.com/SashaBusinaro/ha-virtual-ams/commit/14502f6094597c81b070fad23b362b761b6e2bb4))


### Bug Fixes

* remove single quotes around translation placeholders for hassfest ([3a67941](https://github.com/SashaBusinaro/ha-virtual-ams/commit/3a67941cc42ce48c7bd6779be79b5edc03d83fca))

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
