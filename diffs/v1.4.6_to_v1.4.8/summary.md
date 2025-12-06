# Diff Summary: v1.4.6 → v1.4.8

**Generated:** 2025-12-06T17:37:59.982779

## Release Notes

```
- fix amazon shipment split bug
- delete any orders that have huge negative margin and reimport
- should be able to pull the split shipments now
```

## Statistics

- **Files Changed:** 5
- **Lines Added:** 128
- **Lines Removed:** 15

## Diff Files

### Application Code

[View Full Diff](./app_code.diff)

**Changed Files:**

- `dist-electron/amazon-scraper.js`
- `dist-electron/database.js`
- `dist-electron/migration-runner.js`
- `dist-electron/migrations/update-orders-unique-index.js`
- `package.json`

