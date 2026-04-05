# Diff Summary: v1.30.1 → v1.40.0

**Generated:** 2026-04-05T00:24:57.982222

## Release Notes

```
Chase Integration  🏦 
  
Connect your Chase credit cards directly to BGTracker
- Auto-detect and load all Chase accounts (credit cards with mask, balance, type)
- View transactions per card with search & filtering
- Automatically matches Chase transactions to your Amazon orders by order number
- Track cashback earned and cashback % per transaction

Recon / Audit Dashboard  
- New Audit tab for full reconciliation between Chase spend and your tracked orders
- See matched, missing, and mismatched orders at a glance
- Summary stats: total Chase spend vs total app cost, cashback earned, and the gap between them
- Filter and drill into missing or mismatched orders to find where money is slipping through

Order Verification Badges
- Orders now show verification status badges (matched, mismatch, missing, refunded)
- Quickly spot which orders need attention without digging into details

Improvements
- Added Glossary modals across Deals, Orders, Profiles, and Order Import; explaining key concepts for each page

```

## Statistics

- **Files Changed:** 14
- **Lines Added:** 1806
- **Lines Removed:** 15

## Diff Files

### Application Code (mac-arm64)

[View Full Diff](./app_code.diff)

**Changed Files:**

- `dist-electron/database.js`
- `dist-electron/handlers/audit-handler.js`
- `dist-electron/handlers/bg-dropoff-handler.js`
- `dist-electron/handlers/buyinggroup-handler.js`
- `dist-electron/handlers/chase-handler.js`
- `dist-electron/handlers/csv-import-handler.js`
- `dist-electron/handlers/database-handler.js`
- `dist-electron/handlers/eligibility-handler.js`
- `dist-electron/handlers/settings-handler.js`
- `dist-electron/main.js`
- `dist-electron/migration-runner.js`
- `dist-electron/migrations/dedup-dropoff-serials.js`
- `dist-electron/preload.js`
- `dist-electron/utils/profile-access-guard.js`

### Application Code (mac-x64)

[View Full Diff](./app_code_mac-x64.diff)

### Application Code (windows)

[View Full Diff](./app_code_windows.diff)

