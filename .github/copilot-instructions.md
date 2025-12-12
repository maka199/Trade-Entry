# Trade Entry System - AI Coding Agent Instructions

## Project Overview
Desktop GUI application for entering financial trades (Loans, Deposits, Fixed Income) with Windows smartcard authentication. Built with CustomTkinter (offline vendor mode) and SQLite database.

## Core Architecture

### Two-Module System
- **`trade_entry_gui_x.py`** (3186 lines): Main GUI application
  - Self-contained with vendor path injection (`vendor/` for offline use)
  - SQLite DB bootstrapping on startup (`trades.db`)
  - CustomTkinter-based tabbed interface (Trade Entry, Instruments, Admin)
  - All business logic embedded (no external service layers)
- **`smartcard_auth.py`** (418 lines): Windows-only authentication via ctypes
  - No external dependencies beyond Windows DLLs (Crypt32, Ncrypt, Advapi32)
  - Process-cached authentication (`_LOGIN_INFO` global)
  - Auto-selects certificate using prioritized filtering

### Database Schema (SQLite)
The app uses 10 tables initialized in `init_db()`:
- **Core**: `trades`, `instruments`, `app_prefs`, `instrument_field_flags`
- **Data dictionaries**: `portfolios`, `counterparties`, `products`, `counterparty_currency`, `currency_ref_rate`, `fi_counterparties`, `deal_purposes`, `currencies`

**Critical**: All dropdown data is DB-backed (no hardcoded arrays). Use fetcher functions like `fetch_portfolios()`, `fetch_counterparties(branch)`, not literal lists.

## Key Patterns & Conventions

### 1. Database-Driven Configuration
**NO hardcoded business data**. All reference data lives in SQLite:
```python
# ✅ Correct: fetch from DB
vals = fetch_portfolios()  # Returns list from portfolios table
# ❌ Wrong: hardcoded
portfolios = ["Portfolio A", "Portfolio B"]
```
Product code/type lookup via `fetch_product()` with 16-tier fallback logic (branch/rate/counterparty/purpose wildcards).

### 2. Date Parsing & Business Day Calculations
- **Flexible parsing**: `parse_flexible_date()` accepts ISO (`YYYY-MM-DD`), short (`YYMMDD`), or partial (`MMDD`)
- **Holiday calendars**: Pre-loaded from `holidays/*.txt` files (SE, US, EU, GB)
- **Business day shifts**: Use `shift_business_days(date, n)` and `following(date)` for settlement dates
- **Calendar selection**: Currency-driven via `CURRENCY_TO_CAL = {"SEK": "SE", "EUR": "EU", ...}`

### 3. Amount Parsing with Suffixes
`parse_amount_flex()` handles:
- Thousands separator: `1,500` or `1 500` → 1500
- Decimal variations: `1.5` or `1,5` → 1.5
- Multipliers: `1.5m` → 1,500, `1.5mm` → 1,500,000
- Auto-normalization on `<Return>` or `<FocusOut>` via `on_amount_commit()`

### 4. Windows Smartcard Authentication Flow
```python
# Auto-pick + PIN prompt (no UI dialog unless force_ui=True)
info = authenticate_once(
    require_scl_eku=True,  # Filter for Smart Card Logon EKU
    prefer_template="User SmartCard Logon 5",  # Template priority
    exclude_additional=True  # Skip "Additional Identity" certs
)
# Sets env vars: TRADER_NAME, TRADER_UPN
```
**Critical**: Stores open until after key acquisition to keep certificate context valid. Clean cert store handles in reverse order (mem → smart → my → coll).

### 5. UI Scaling & CustomTkinter Compatibility
- **DPI-aware**: `SCALE` computed from `1920x1200` baseline, `px()` and `sp()` helpers scale all dimensions
- **CTkComboBox fallback**: Check `has_ctk_combobox` before using; falls back to custom `RoundedCombo` if unavailable
- **Styling**: `style_optionmenu()` applies dark/light mode colors; `bring_over_top_once()` for transient windows

### 6. Admin Module & Treeview Management
- **Dynamic tab system**: `open_admin_window()` with dropdown tab selection (not button row)
- **Font control**: Named fonts (`AdminRowFont`, `AdminHeadFont`) applied via ttk.Style
- **Input widgets**: `_make_input_widget()` returns CTkOptionMenu for enums (branch, deal_type, rate_type) or CTkEntry for free text
- **Consistent sorting**: `fetch_admin_rows()` uses table-specific ORDER BY clauses

## Development Workflows

### Adding New Reference Data Tables
1. Add `CREATE TABLE` in `init_db()` before `conn.commit()`
2. Create `bootstrap_*()` function if default values needed
3. Add fetcher function: `fetch_<table_name>() -> list[str]`
4. Update Admin module's `columns_map`, `name_to_table()`, and `fetch_admin_rows()` ORDER BY

### Extending Fixed Income Features
- **Instrument fields**: Modify `INSTRUMENT_FIELDS` list and update `FIELD_MAP` GUI↔DB mapping
- **Field visibility**: Stored in `instrument_field_flags` table (per-field checkboxes in UI)
- **Pricing globals**: `accrued`, `gross_price`, `face_value`, `FI_VALID` used for cashflow calculations

### Testing Date/Calendar Logic
```python
# Verify calendar loading
assert len(CAL_SE) > 0, "Swedish holidays not loaded"
# Test business day shift across year-end
assert shift_business_days(date(2024,12,31), 5).year == 2025
```

## Common Pitfalls

1. **Don't close DB connections prematurely**: Always use `try/finally` or context managers
2. **Avoid Tkinter naming conflicts**: Don't reuse `cur` for cursors if also used for `current` or currency variables
3. **Unicode normalization**: Use `_norm_text()` for user input before DB storage (NFKD → ASCII)
4. **OptionMenu updates**: Call `.configure(values=new_list)` AND `.set(valid_value)` to refresh dropdowns after DB changes
5. **Windows-specific code**: Smartcard auth will `sys.exit(1)` on non-Windows; gate with `sys.platform == "win32"`

## File References
- Main entry point: [trade_entry_gui_x.py](trade_entry_gui_x.py)
- Auth module: [smartcard_auth.py](smartcard_auth.py)
- Holiday calendars: [holidays/](holidays/) (5 country files covering 2020-2050)
- Database: `trades.db` (auto-created in project root)

## Testing Notes
No automated test suite present. Manual testing checklist:
- Smartcard login on Windows with valid certificate
- Portfolio selection → Branch auto-fill
- Date parsing edge cases (short dates, cross-month)
- Product lookup with wildcards (verify 16-tier fallback)
- Instrument CRUD in Admin module
