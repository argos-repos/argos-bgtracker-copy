# Diff Summary: v1.67.0 → v1.70.0

**Scope:** filtered backend code and package.json; not a complete application.

## Stage Availability

- **mac-arm64:** changed
- **mac-x64:** changed
- **windows:** changed
- **linux:** unavailable (current_extraction_unavailable)

## Release Notes

```
- buying group captcha login
- saved profile logins for amazon
- amazon real price on deal finder
- optimize syncing
- optimize eligibility checks
- fix walmart UPCs finder
- smaller fixes for BG/Chase
```

## Statistics (first available architecture)

- **Files Changed:** 69
- **Lines Added:** 5170
- **Lines Removed:** 1979

## Diff Files

### Application Code (mac-arm64)

[View Full Diff](./app_code.diff)

**Changed Files:**

- `dist-electron/.tsbuildinfo`
- `dist-electron/amazon-auto-checkout-script.js`
- `dist-electron/amazon-business-order-history.js`
- `dist-electron/amazon-cancel-order-items-script.js`
- `dist-electron/amazon-cart-scripts.js`
- `dist-electron/amazon-cart-worker.js`
- `dist-electron/amazon-eligibility-manager.js`
- `dist-electron/amazon-eligibility-phase2.js`
- `dist-electron/amazon-filler-bypass.js`
- `dist-electron/amazon-order-manager.js`
- `dist-electron/amazon-order-status-check.js`
- `dist-electron/amazon-scraper.js`
- `dist-electron/asinToUpc.js`
- `dist-electron/bestbuy-email-merge.js`
- `dist-electron/bestbuy-email-parser.js`
- `dist-electron/bestbuy-order-manager.js`
- `dist-electron/bestbuy-order-transformer.js`
- `dist-electron/bfmr/bfmr-service.js`
- `dist-electron/bg-login-autofill-preload.js`
- `dist-electron/bg-login-autofill.js`
- `dist-electron/buying-group.js`
- `dist-electron/costco-order-manager.js`
- `dist-electron/costco-order-transformer.js`
- `dist-electron/costco-scraper.js`
- `dist-electron/csv-order-transformer.js`
- `dist-electron/csv-parser.js`
- `dist-electron/database.js`
- `dist-electron/handlers/auth-handler.js`
- `dist-electron/handlers/bfmr-handler.js`
- `dist-electron/handlers/bg-dropoff-handler.js`
- `dist-electron/handlers/buyinggroup-handler.js`
- `dist-electron/handlers/cookie-handler.js`
- `dist-electron/handlers/database-handler.js`
- `dist-electron/handlers/dropoff-handler.js`
- `dist-electron/handlers/profile-handler.js`
- `dist-electron/handlers/settings-handler.js`
- `dist-electron/handlers/token-validators.js`
- `dist-electron/imap-order-refresh.js`
- `dist-electron/login-autofill-preload.js`
- `dist-electron/login-autofill.js`
- `dist-electron/main.js`
- `dist-electron/migrations/make-dropoff-profile-nullable.js`
- `dist-electron/modelToUpc.js`
- `dist-electron/preload.js`
- `dist-electron/profile-manager.js`
- `dist-electron/retailers/amazon-retailer.js`
- `dist-electron/retailers/base-retailer.js`
- `dist-electron/retailers/bestbuy-retailer.js`
- `dist-electron/retailers/costco-retailer.js`
- `dist-electron/retailers/target-retailer.js`
- `dist-electron/retailers/walmart-retailer.js`
- `dist-electron/retailers/woot-retailer.js`
- `dist-electron/saved-login-store.js`
- `dist-electron/settings-manager.js`
- `dist-electron/target-order-manager.js`
- `dist-electron/target-order-transformer.js`
- `dist-electron/upc-util.js`
- `dist-electron/utils/credential-validators.js`
- `dist-electron/utils/e2e-guard.js`
- `dist-electron/utils/import-summary.js`
- `dist-electron/utils/order-status.js`
- `dist-electron/utils/profile-access-guard.js`
- `dist-electron/walmart-order-manager.js`
- `dist-electron/walmart-scraper.js`
- `dist-electron/woot-order-manager.js`
- `dist-electron/woot-order-transformer.js`
- `dist-electron/woot-scraper.js`
- `dist-electron/zappos-email-parser.js`
- `package.json`

### Application Code (mac-x64)

[View Full Diff](./app_code_mac-x64.diff)

### Application Code (windows)

[View Full Diff](./app_code_windows.diff)

