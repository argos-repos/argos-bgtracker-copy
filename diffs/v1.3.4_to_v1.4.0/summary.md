# Diff Summary: v1.3.4 → v1.4.0

**Generated:** 2025-12-06T17:37:59.416467

## Release Notes

```
- fix amazon login with 2fa for business accounts

Drop off added!
1. needs a barcode scanner
2. enable drop-off in BG settings
3. just scan in your items and serial
4. import amazon orders with address filter in drop off setting
5. bgtracker will automatically get payouts for your ship to home drop offs

```

## Statistics

- **Files Changed:** 20
- **Lines Added:** 1302
- **Lines Removed:** 307

## Diff Files

### Application Code

[View Full Diff](./app_code.diff)

**Changed Files:**

- `dist-electron/amazon-order-manager.js`
- `dist-electron/asinToUpc.js`
- `dist-electron/buying-group.js`
- `dist-electron/database.js`
- `dist-electron/handlers/bg-dropoff-handler.js`
- `dist-electron/handlers/dropoff-handler.js`
- `dist-electron/handlers/product-lookup-handler.js`
- `dist-electron/handlers/settings-handler.js`
- `dist-electron/ipc-router.js`
- `dist-electron/main.js`
- `dist-electron/profile-manager.js`
- `dist-electron/settings-manager.js`
- `dist-electron/upc-product-lookup.js`
- `dist-electron/woot-scarper.js`
- `dist/assets/index-44e236c0.css`
- `dist/assets/index-5100e5e7.js`
- `dist/assets/index-8646fa06.css`
- `dist/assets/index-a311ed0d.js`
- `dist/index.html`
- `package.json`

