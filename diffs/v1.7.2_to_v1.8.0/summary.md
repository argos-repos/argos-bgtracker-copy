# Diff Summary: v1.7.2 → v1.8.0

**Generated:** 2026-01-28T20:47:38.475268

## Release Notes

```
### :sparkles: Improvements & New Features

* Reworked **Deals Page** for easier browsing and shopping:

  * Add items to cart per profile
  * Checkout all items per profile at once
  * Quick checkout option
  * Performance improvements
* Added direct URLs on the Deals page
* New **Dark Theme**  easier on the eyes for long browsing sessions :crescent_moon:
* Added tracking numbers to UPC payout details
* Amazon order history export/import (almost complete)

### :tools: Fixes

* Fixed Amazon duplicate order issue
* Fixed New Year bug that prevented importing new orders
* Ignored orders no longer sync payouts
* Improved update notifications
* Cleaned up Orders Dashboard text
* Check if retail profiles are logged in before import/sync
* Various UI fixes and improvements
```

## Statistics

- **Files Changed:** 11
- **Lines Added:** 1908
- **Lines Removed:** 78

## Diff Files

### Application Code (mac-arm64)

[View Full Diff](./app_code.diff)

**Changed Files:**

- `dist-electron/amazon-eligibility-checker.js`
- `dist-electron/amazon-eligibility-manager.js`
- `dist-electron/amazon-scraper.js`
- `dist-electron/csv-order-transformer.js`
- `dist-electron/csv-parser.js`
- `dist-electron/database.js`
- `dist-electron/handlers/buyinggroup-handler.js`
- `dist-electron/handlers/csv-import-handler.js`
- `dist-electron/handlers/eligibility-handler.js`
- `dist-electron/main.js`
- `dist-electron/types/csv-import.js`

### Application Code (mac-x64)

[View Full Diff](./app_code_mac-x64.diff)

### Application Code (windows)

[View Full Diff](./app_code_windows.diff)

