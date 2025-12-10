
# --- vendor path for offline use (no pip needed) ---
import os, sys
VENDOR_DIR = os.path.join(os.path.dirname(__file__), "vendor")
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)

# --- Trade Entry GUI (Loans, Deposits & Fixed income) ---
import customtkinter as ctk
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont

import calendar
import re
import unicodedata
import json
import sqlite3

from datetime import date, datetime, timedelta
from typing import Optional

# === DB path ===
DB_PATH = os.path.join(os.path.dirname(__file__), "trades.db")

# === globals for FI pricing ===
accrued = 0.0
gross_price = 0.0
face_value = 0.0
price = 0.0
FI_VALID = False

has_ctk_combobox = hasattr(ctk, "CTkComboBox")

# ----------------------------------------------------------------
# DB bootstrap & helpers (ALL hardcoded arrays removed)
# ----------------------------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    # trades
    cur.execute("""
    CREATE TABLE IF NOT EXISTS trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trader_name TEXT,
        trader_upn TEXT,
        branch TEXT,
        portfolio TEXT,
        counterparty TEXT,
        currency TEXT,
        deal_type TEXT,
        rate_type TEXT,
        reference_rate TEXT,
        spread_pct REAL,
        frequency TEXT,
        day_count TEXT,
        trade_date TEXT,
        value_date TEXT,
        maturity_date TEXT,
        amount TEXT,
        interest_rate_pct REAL,
        btb INTEGER,
        timestamp TEXT
    )
    """)
    # instruments
    cur.execute("""
    CREATE TABLE IF NOT EXISTS instruments (
        secid TEXT PRIMARY KEY,
        issue_date TEXT,
        maturity_date TEXT,
        coupon_rate REAL,
        fixed_floater TEXT,
        currency TEXT,
        coupon_frequency TEXT,
        daycount_basis TEXT,
        product_code TEXT,
        product_type TEXT,
        settlement_days INTEGER,
        spread_rate REAL,
        ex_div_days INTEGER,
        fixing_reference_rate TEXT,
        cash_amount_decimals INTEGER,
        date_adjustment TEXT
    )
    """)
    # app prefs
    cur.execute("""
    CREATE TABLE IF NOT EXISTS app_prefs (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)
    # global instrument field flags
    cur.execute("""
    CREATE TABLE IF NOT EXISTS instrument_field_flags (
        field_name TEXT PRIMARY KEY,
        visible INTEGER
    )
    """)
    # data dictionaries
    cur.execute("""
    CREATE TABLE IF NOT EXISTS portfolios (
        branch TEXT,
        portfolio_long TEXT,
        portfolio_short TEXT,
        cost_center TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS counterparties (
        branch TEXT,
        counterparty TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS products (
        branch TEXT,
        deal_type TEXT,
        rate_type TEXT,
        counterparty TEXT,
        deal_purpose TEXT,
        tenor_pattern TEXT,
        product_code TEXT,
        product_type TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS counterparty_currency (
        counterparty TEXT PRIMARY KEY,
        currency TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS currency_ref_rate (
        currency TEXT PRIMARY KEY,
        reference_rate TEXT
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS fi_counterparties (
        name TEXT PRIMARY KEY
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS deal_purposes (
        name TEXT PRIMARY KEY
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS currencies (
        code TEXT PRIMARY KEY
    )
    """)

    # --- Schema migration: säkerställ nya kolumner i trades ---
    try:
        cur.execute("PRAGMA table_info(trades)")
        existing_cols = {row[1] for row in cur.fetchall()}
        if "product_code" not in existing_cols:
            cur.execute("ALTER TABLE trades ADD COLUMN product_code TEXT")
        if "product_type" not in existing_cols:
            cur.execute("ALTER TABLE trades ADD COLUMN product_type TEXT")
    except Exception as _ex:
        # I värsta fall fortsätter appen; logga till konsol.
        print("[DB] Migration check for trades failed:", _ex)

    conn.commit()
    conn.close()

init_db()

def bootstrap_deal_purposes():
    """Fyll basvärden om tabellen är tom."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM deal_purposes")
    n = cur.fetchone()[0]
    if n == 0:
        cur.executemany("INSERT INTO deal_purposes(name) VALUES (?)",
                        [("",), ("Collateral",), ("Inlåningskrav Rix",)])
    conn.commit()
    conn.close()

def bootstrap_currencies():
    """Fyll basvalutor om tabellen är tom."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM currencies")
    n = cur.fetchone()[0]
    if n == 0:
        cur.executemany("INSERT INTO currencies(code) VALUES (?)",
                        [("SEK",), ("EUR",), ("USD",), ("GBP",), ("NOK",), ("CHF",)])
    conn.commit()
    conn.close()

# Kör bootstraps vid start
bootstrap_deal_purposes()
bootstrap_currencies()

def fetch_all(table: str) -> list[tuple]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {table}")
    rows = cur.fetchall()
    conn.close()
    return rows

def insert_row(table: str, columns: list[str], values: tuple):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    placeholders = ",".join(["?"] * len(values))
    cur.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})", values)
    conn.commit()
    conn.close()

def update_row(table: str, columns: list[str], values: tuple, where_col: str, where_val: str):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    set_clause = ",".join([f"{col}=?" for col in columns])
    cur.execute(f"UPDATE {table} SET {set_clause} WHERE {where_col}=?", (*values, where_val))
    conn.commit()
    conn.close()

def delete_row(table: str, where_col: str, where_val: str):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {table} WHERE {where_col}=?", (where_val,))
    conn.commit()
    conn.close()

# --- fetchers for dropdowns (DB-backed) ---
def fetch_portfolios() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT portfolio_long FROM portfolios ORDER BY branch, portfolio_long")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_counterparties(branch: str) -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT counterparty
        FROM counterparties
        WHERE branch = ?
        ORDER BY branch, counterparty
    """, (branch,))
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_fi_counterparties() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT name FROM fi_counterparties ORDER BY name")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_deal_purposes() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT name
        FROM deal_purposes
        ORDER BY CASE WHEN name = '' THEN 0 ELSE 1 END,
                 name COLLATE NOCASE
    """)
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_currencies() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT code FROM currencies ORDER BY code")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_branches() -> list[str]:
    """DISTINCT branch-lista ur portfolios – används i Admin/Products-droplistan."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT branch FROM portfolios ORDER BY branch")
    rows = [str(r[0]) for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_all_counterparties() -> list[str]:
    """Alla motparter över alla branches – för Admin/Counterparty→Currency-droplistan."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT counterparty FROM counterparties ORDER BY counterparty")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def get_currency_for_counterparty(cp: str) -> str:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT currency FROM counterparty_currency WHERE counterparty = ?", (cp,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else "SEK"

def get_ref_rate_for_currency(cur: str) -> str:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT reference_rate FROM currency_ref_rate WHERE currency = ?", (cur,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else ""

def save_global_field_flags(flags: dict[str, bool]) -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        for fname, vis in flags.items():
            cur.execute(
                "INSERT OR REPLACE INTO instrument_field_flags (field_name, visible) VALUES (?, ?)",
                (fname, 1 if vis else 0),
            )
        conn.commit()
    finally:
        conn.close()

def load_global_field_flags() -> dict[str, bool]:
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        cur.execute("SELECT field_name, visible FROM instrument_field_flags")
        rows = cur.fetchall()
        return {r[0]: (r[1] == 1) for r in rows}
    finally:
        conn.close()

def save_visible_fields_prefs(fields_list: list[str]):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO app_prefs (key, value) VALUES (?, ?)",
                ("visible_fields", json.dumps(fields_list, ensure_ascii=False)))
    conn.commit()
    conn.close()

def load_visible_fields_prefs() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM app_prefs WHERE key = ?", ("visible_fields",))
    row = cur.fetchone()
    conn.close()
    if row and row[0]:
        try:
            v = json.loads(row[0])
            if isinstance(v, list):
                return v
        except Exception:
            pass
    return ["Secid", "Currency", "Coupon Rate", "Maturity Date"]

def bootstrap_global_flags_from_prefs_if_empty():
    flags = load_global_field_flags()
    if flags:
        return
    legacy = load_visible_fields_prefs()
    if legacy:
        to_save = {f: (f in legacy) for f in INSTRUMENT_FIELDS}
        save_global_field_flags(to_save)

# --- instruments (DB-backed) ---
def insert_instrument(data: dict):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
    INSERT OR REPLACE INTO instruments (
        secid, issue_date, maturity_date, coupon_rate, fixed_floater, currency,
        coupon_frequency, daycount_basis, product_code, product_type,
        settlement_days, spread_rate, ex_div_days, fixing_reference_rate,
        cash_amount_decimals, date_adjustment
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data.get("secid"),
        data.get("issue_date"),
        data.get("maturity_date"),
        data.get("coupon_rate"),
        data.get("fixed_floater"),
        data.get("currency"),
        data.get("coupon_frequency"),
        data.get("daycount_basis"),
        data.get("product_code"),
        data.get("product_type"),
        data.get("settlement_days"),
        data.get("spread_rate"),
        data.get("ex_div_days"),
        data.get("fixing_reference_rate"),
        data.get("cash_amount_decimals"),
        data.get("date_adjustment"),
    ))
    conn.commit()
    conn.close()

def fetch_instruments() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT secid FROM instruments ORDER BY secid")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows

def fetch_instrument_info(secid: str) -> dict:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT * FROM instruments WHERE secid = ?", (secid,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return {}
    cols = ["Secid", "Issue Date", "Maturity Date", "Coupon Rate", "Fixed/Floater", "Currency",
            "Coupon frequency", "Daycount basis", "Product code", "Product type",
            "Settlement days", "Spread Rate", "EX-div days", "Fixing Reference Rate",
            "Cash amount decimals", "Date Adjustment"]
    return dict(zip(cols, row))

# --- products (DB-backed; replaces matrix-lookup) ---
def business_days_diff(start: date, end: date) -> int:
    if end <= start:
        return 0
    cal = get_calendar()
    d = start
    count = 0
    while d < end:
        d += timedelta(days=1)
        if d.weekday() < 5 and d not in cal:
            count += 1
    return count


def fetch_product(branch, deal_type, rate_type, val_date, mat_date, cp, deal_purpose):
    """
    DB-uppslagning som replikerar matrislogiken – nu med counterparty & deal_purpose.
    Prioritet (först med tenor 'patt_exact' = '1' om bd==1, annars '>1'; därefter med '>0'):

    Tiers per tenor:
      1) Br=EXACT, Rate=EXACT, CP=EXACT, Purpose=EXACT
      2) Br=EXACT, Rate=EXACT, CP=EXACT, Purpose=WILDCARD
      3) Br=EXACT, Rate=EXACT, CP=WILDCARD, Purpose=EXACT
      4) Br=EXACT, Rate=EXACT, CP=WILDCARD, Purpose=WILDCARD
      5) Br=EXACT, Rate=IGNORE, CP=EXACT, Purpose=EXACT
      6) Br=EXACT, Rate=IGNORE, CP=EXACT, Purpose=WILDCARD
      7) Br=EXACT, Rate=IGNORE, CP=WILDCARD, Purpose=EXACT
      8) Br=EXACT, Rate=IGNORE, CP=WILDCARD, Purpose=WILDCARD
      9) Br=WILDCARD, Rate=EXACT, CP=EXACT, Purpose=EXACT
     10) Br=WILDCARD, Rate=EXACT, CP=EXACT, Purpose=WILDCARD
     11) Br=WILDCARD, Rate=EXACT, CP=WILDCARD, Purpose=EXACT
     12) Br=WILDCARD, Rate=EXACT, CP=WILDCARD, Purpose=WILDCARD
     13) Br=WILDCARD, Rate=IGNORE, CP=EXACT, Purpose=EXACT
     14) Br=WILDCARD, Rate=IGNORE, CP=EXACT, Purpose=WILDCARD
     15) Br=WILDCARD, Rate=IGNORE, CP=WILDCARD, Purpose=EXACT
     16) Br=WILDCARD, Rate=IGNORE, CP=WILDCARD, Purpose=WILDCARD

    deal_type (Loan/Deposit) måste vara EXAKT i samtliga tiers.
    Branch-wildcard = DB-värde '' eller '*'.
    Rate IGNORE = accepterar vad som helst (exakt eller wildcard).
    Tenor måste vara EXAKT lika med målmönstret i aktuell tier; annars ingen träff i det steget.
    """

    # --- Normalisera & tenor ---
    b  = (branch or "").strip()
    dt = (deal_type or "").strip()     # "Loan" / "Deposit"
    rt = (rate_type or "").strip()     # "Fixed" / "Floating"
    c  = (cp or "").strip()
    dp = (deal_purpose or "").strip()

    # Beräkna bankdagar (bd) mellan Value och Maturity
    try:
        vd = val_date if isinstance(val_date, date) else date.fromisoformat(str(val_date))
    except Exception:
        vd = date.today()
    try:
        md = mat_date if isinstance(mat_date, date) else date.fromisoformat(str(mat_date))
    except Exception:
        md = vd
    bd = business_days_diff(vd, md)

    patt_exact = "1" if bd == 1 else ">1"
    patt_any   = ">0"

    # --- DB-läsning: vi filtrerar i Python för att följa exakt tier-ordning ---
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT branch, deal_type, rate_type, counterparty, deal_purpose,
                   tenor_pattern, product_code, product_type
            FROM products
        """)
        rows = cur.fetchall()
        if not rows:
            return ("", "")

        def _norm(x): return (str(x or "").strip())
        def _eq_row(val_row, target) -> bool:
            return _norm(val_row) == _norm(target)
        def _is_wild(val_row) -> bool:
            v = _norm(val_row).upper()
            return v == "" or v == "*"

        # modes
        EXACT, WILDOK, IGNORE = 1, 2, 3

        def _ok(val_row, target, mode) -> bool:
            if mode == EXACT:
                return not _is_wild(val_row) and _eq_row(val_row, target)
            if mode == WILDOK:
                return _is_wild(val_row) or _eq_row(val_row, target)
            # IGNORE:
            return True

        def _pick(branch_mode, rate_mode, cp_mode, dp_mode, tenor_target):
            for rb, rdt, rrt, rc, rdp, rten, pcode, ptype in rows:
                # deal_type alltid EXAKT
                if not _ok(rdt, dt, EXACT): 
                    continue
                # branch 
                if not _ok(rb,  b,  branch_mode): 
                    continue
                # rate_type
                if not _ok(rrt, rt, rate_mode): 
                    continue
                # counterparty
                if not _ok(rc,  c,  cp_mode): 
                    continue
                # deal_purpose
                if not _ok(rdp, dp, dp_mode): 
                    continue
                # tenor måste vara EXAKT lika (enkel likhet, som i matrisen)
                if _norm(rten) != _norm(tenor_target):
                    continue
                # träff!
                return (str(pcode or ""), str(ptype or ""))
            return None

        TIERS = [
            (EXACT,  EXACT,  EXACT,  EXACT),
            (EXACT,  EXACT,  EXACT,  WILDOK),
            (EXACT,  EXACT,  WILDOK, EXACT),
            (EXACT,  EXACT,  WILDOK, WILDOK),
            (EXACT,  IGNORE, EXACT,  EXACT),
            (EXACT,  IGNORE, EXACT,  WILDOK),
            (EXACT,  IGNORE, WILDOK, EXACT),
            (EXACT,  IGNORE, WILDOK, WILDOK),
            (WILDOK, EXACT,  EXACT,  EXACT),
            (WILDOK, EXACT,  EXACT,  WILDOK),
            (WILDOK, EXACT,  WILDOK, EXACT),
            (WILDOK, EXACT,  WILDOK, WILDOK),
            (WILDOK, IGNORE, EXACT,  EXACT),
            (WILDOK, IGNORE, EXACT,  WILDOK),
            (WILDOK, IGNORE, WILDOK, EXACT),
            (WILDOK, IGNORE, WILDOK, WILDOK),
        ]

        # Kör först med patt_exact ("1"/">1"), sedan med patt_any (">0")
        for tenor_target in (patt_exact, patt_any):
            for branch_mode, rate_mode, cp_mode, dp_mode in TIERS:
                hit = _pick(branch_mode, rate_mode, cp_mode, dp_mode, tenor_target)
                if hit:
                    return hit

        return ("", "")

    finally:
        conn.close()

# --- normalize/lookup: portfolio info (DB ONLY) ---
def portfolio_info_db(*args) -> tuple[str, str, str]:
    """
    Returns (branch, portfolio_short, cost_center)

    Usage:
      portfolio_info_db('My Portfolio Long')
      portfolio_info_db('11', 'My Portfolio Long')
    """
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        if len(args) == 1:
            portf_long = (args[0] or "").strip()
            cur.execute("""SELECT branch, portfolio_short, cost_center
                           FROM portfolios WHERE portfolio_long = ? LIMIT 1""",
                        (portf_long,))
            row = cur.fetchone()
            return (row[0], row[1], row[2]) if row else ("", "", "")
        elif len(args) == 2:
            branch, portf_long = (args[0] or "").strip(), (args[1] or "").strip()
            cur.execute("""SELECT portfolio_short, cost_center
                           FROM portfolios WHERE branch = ? AND portfolio_long = ? LIMIT 1""",
                        (branch, portf_long))
            row = cur.fetchone()
            if row:
                return (branch, row[0], row[1])
            # fallback: try without branch
            cur.execute("""SELECT branch, portfolio_short, cost_center
                           FROM portfolios WHERE portfolio_long = ? LIMIT 1""",
                        (portf_long,))
            row = cur.fetchone()
            return (row[0], row[1], row[2]) if row else ("", "", "")
        else:
            return ("", "", "")
    finally:
        conn.close()


# --- Hjälpfunktion: kompakt dropdown (CTkComboBox om tillgänglig, annars tight ttk.Combobox) ---
try:
    CTkComboBox = ctk.CTkComboBox  # finns i nyare customtkinter
except AttributeError:
    CTkComboBox = None

def make_dropdown(parent, values, width=180, command=None, initial_value=""):
    """Skapa en kompakt combo/dropdown med minimal pil-glapp.
       Använder CTkComboBox om tillgänglig, annars ttk.Combobox med tight stil."""
    if CTkComboBox is not None:
        cb = CTkComboBox(parent,
                         values=values or [""],
                         width=width,
                         corner_radius=6,
                         border_width=1,
                         fg_color="#FFFFFF",      # valfri look
                         text_color="#000000",
                         button_color="#3B8ED0",
                         button_hover_color="#36719F",
                         state="readonly",
                         command=command)
        if initial_value in (values or []):
            cb.set(initial_value)
        elif values:
            cb.set(values[0])
        return cb
    else:
        # Fallback: ttk.Combobox med tight pil/layout
        st = ttk.Style()
        style_name = "Tight.TCombobox"
        st.layout(style_name, [
            ('Combobox.downarrow', {'side': 'right', 'sticky': 'ns'}),
            ('Combobox.padding',   {'side': 'left', 'sticky': 'nswe',
                                    'children': [('Combobox.textarea', {'sticky': 'nswe'})]}),
        ])
        st.configure(style_name,
                     padding=(6, 2, 6, 2),  # minskad padding minskar glapp
                     arrowsize=12)          # mindre pil än default
        cb = ttk.Combobox(parent, values=values or [""], width=max(8, width // 8),
                          state="readonly", style=style_name)
        if initial_value in (values or []):
            cb.set(initial_value)
        elif values:
            cb.set(values[0])
        if command is not None:
            cb.bind("<<ComboboxSelected>>", lambda e: command(cb.get()))


# ----------------------------------------------------------------
# Appearance
# ----------------------------------------------------------------
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

##from smartcard_auth import authenticate_once, get_logged_in_trader, get_logged_in_upn

# Kör EN (1) inloggning med smartcard och läs inloggat namn (cache: ingen dubbel-PIN)
##authenticate_once(force_ui=False)
##_TRADER_NAME = get_logged_in_trader() or "Okänd"
##_TRADER_UPN  = get_logged_in_upn() or ""

root = ctk.CTk()
BASE_TTK_THEME = ttk.Style().theme_use()  # spara aktivt ttk-tema
root.title("Trade Entry - Loans & Deposits")

menubar = tk.Menu(root)
filemenu = tk.Menu(menubar, tearoff=0)
filemenu.add_command(label="Admin", command=lambda: open_admin_window())
filemenu.add_separator()
filemenu.add_command(label="Exit", command=root.quit)
menubar.add_cascade(label="Menu", menu=filemenu)
root.config(menu=menubar)

# --- Statusbar (make sure status_label exists) ---
status_bar = ctk.CTkFrame(root, height=26)
status_bar.pack(side="bottom", fill="x")
status_label = ctk.CTkLabel(status_bar, text="", anchor="w")
status_label.pack(side="left", padx=10, pady=4)

##_text = f"Inloggad trader: {_TRADER_NAME}"
##if _TRADER_UPN:
##    _text += f" • {_TRADER_UPN}"  # visa principal name från SAN

##status_label = ctk.CTkLabel(status_bar, text=_text, anchor="w")
##status_label.pack(side="left", padx=10, pady=4)

# --- autoscaling (base 1920x1200) ---
BASE_W, BASE_H = 1920, 1200
screen_w = root.winfo_screenwidth()
screen_h = root.winfo_screenheight()
SCALE = min(screen_w / BASE_W, screen_h / BASE_H)
SCALE = max(0.85, min(1.60, SCALE))
ctk.set_widget_scaling(SCALE)
ctk.set_window_scaling(SCALE)
root.tk.call('tk', 'scaling', SCALE)
px = lambda v: int(round(v * SCALE))
sp = lambda v: int(round(v * SCALE))
root.geometry(f"{px(1000)}x{px(500)}")

# ----------------------------------------------------------------
# OptionMenu styling
# ----------------------------------------------------------------
OPT_LIGHT = "#3B8ED0"
OPT_DARK  = "#2B2B2B"
ACTIVE_FG   = "#3B8ED0"
ACTIVE_HOVER= "#36719F"

def style_optionmenu(opt: ctk.CTkOptionMenu) -> None:
    try:
        mode = ctk.get_appearance_mode()
        bg = OPT_LIGHT if str(mode).lower().startswith("light") else OPT_DARK
        opt.configure(
            fg_color=bg,
            button_color=ACTIVE_FG,
            button_hover_color=ACTIVE_HOVER,
        )
    except Exception:
        pass

# ----------------------------------------------------------------

def bring_over_top_once(top: ctk.CTkToplevel, root_window=None, drop_after_ms: int = 200):
    """
    Start the window on top (topmost) then release topmost after a short time,
    so clicks on windows behind can take focus. Non-modal.
    """
    try:
        if root_window is not None:
            top.transient(root_window)
        top.lift()
        top.focus()
        top.attributes("-topmost", True)
        top.after(drop_after_ms, lambda: top.attributes("-topmost", False))
    except Exception:
        try:
            top.lift(); top.focus()
        except Exception:
            pass
# Holidays & calendars
# ----------------------------------------------------------------
HOLIDAY_DIR = os.path.join(os.path.dirname(__file__), "holidays")

def _normalize_dir(p: str) -> str:
    return os.path.normpath(os.path.expanduser(os.path.expandvars(p)))

def _resolve_holiday_path(fname: str) -> Optional[str]:
    base = _normalize_dir(HOLIDAY_DIR)
    full = os.path.join(base, fname)
    return full if os.path.exists(full) else None

def _find_file(fname: str) -> Optional[str]:
    p = _resolve_holiday_path(fname)
    if p:
        return p
    here = os.path.dirname(os.path.abspath(__file__))
    cand1 = os.path.join(here, fname)
    if os.path.exists(cand1):
        return cand1
    cand2 = os.path.join(os.getcwd(), fname)
    if os.path.exists(cand2):
        return cand2
    return None

def load_holidays_from_txt(fname: str) -> set[date]:
    path = _find_file(fname)
    dates: set[date] = set()
    if not path:
        return dates
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            iso = line.split()[0]
            try:
                dates.add(date.fromisoformat(iso))
            except ValueError:
                pass
    return dates

# Load known calendars
CAL_SE = load_holidays_from_txt("swedish_holidays_2020_2050.txt")
CAL_US = load_holidays_from_txt("us_holidays_2020_2050.txt")
CAL_EU = load_holidays_from_txt("tgt2_holidays_2020_2050.txt")
CAL_GB = load_holidays_from_txt("uk_holidays_2020_2050.txt")
CALENDARS = {"SE": CAL_SE, "US": CAL_US, "EU": CAL_EU, "GB": CAL_GB}
CURRENCY_TO_CAL = {"SEK": "SE", "EUR": "EU", "USD": "US", "GBP": "GB", "NOK": "SE"}

current_cal_code = {"code": "SE"}

def get_calendar() -> set[date]:
    return CALENDARS.get(current_cal_code["code"], set())

def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in get_calendar()

def shift_business_days(d: date, n: int) -> date:
    if n == 0:
        return d if is_business_day(d) else shift_business_days(d, 1)
    step = 1 if n > 0 else -1
    cur = d
    moved = 0
    while moved < abs(n):
        cur += timedelta(days=step)
        if is_business_day(cur):
            moved += 1
    return cur

def following(d: date) -> date:
    return d if is_business_day(d) else shift_business_days(d, 1)

def add_months(d: date, m: int) -> date:
    y = d.year + (d.month - 1 + m) // 12
    mm = (d.month - 1 + m) % 12 + 1
    last = calendar.monthrange(y, mm)[1]
    return date(y, mm, min(d.day, last))

def fmt(d: date) -> str:
    return d.strftime("%Y-%m-%d")

# ----------------------------------------------------------------
# Flexible date parsing (Trade/Value/Maturity)
# ----------------------------------------------------------------
def parse_flexible_date(s: str) -> Optional[date]:
    if not s:
        return None
    t = s.strip()
    # ISO
    try:
        return datetime.strptime(t, "%Y-%m-%d").date()
    except ValueError:
        pass
    # YYMMDD
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})", t)
    if m:
        yy, mm, dd = map(int, m.groups())
        y = 2000 + yy
        try: return date(y, mm, dd)
        except ValueError: return None
    # YY-MM-DD (or / .)
    m = re.fullmatch(r"(\d{2})-/.-/.", t)
    if m:
        yy, mm, dd = map(int, m.groups())
        y = 2000 + yy
        try: return date(y, mm, dd)
        except ValueError: return None
    # MMDD or DDMM (no sep)
    m = re.fullmatch(r"(\d{2})(\d{2})", t)
    if m:
        a, b = map(int, m.groups())
        y = date.today().year
        mm, dd = (b, a) if a > 12 and b <= 12 else (a, b)
        try: return date(y, mm, dd)
        except ValueError: return None
    # M/D or D/M with sep
    m = re.fullmatch(r"(\d{1,2})-/.", t)
    if m:
        a, b = map(int, m.groups())
        y = date.today().year
        mm, dd = (b, a) if a > 12 and b <= 12 else (a, b)
        try: return date(y, mm, dd)
        except ValueError: return None
    return None

def parse_trade_date() -> date:
    s = (trade_date.get() or "").strip()
    d = parse_flexible_date(s)
    return d if d else date.today()

# ----------------------------------------------------------------
# Amount parsing (m / mm; , or .)
# ----------------------------------------------------------------
def parse_amount_flex(text: str) -> float:
    if not text:
        return 0.0
    t = str(text).strip().lower().replace(' ', '')
    multiplier = 1.0
    if t.endswith('mm'):
        multiplier = 1_000_000.0; t = t[:-2]
    elif t.endswith('m'):
        multiplier = 1_000.0; t = t[:-1]
    if ',' in t and '.' in t:
        if t.rfind(',') > t.rfind('.'):
            t = t.replace('.', '')
            t = t.replace(',', '.')
        else:
            t = t.replace(',', '')
    else:
        if t.count(',') == 1 and t.count('.') == 0:
            t = t.replace(',', '.')
        else:
            t = t.replace(',', '')
    try:
        return float(t) * multiplier
    except Exception:
        return 0.0

def format_amount_entry(x: float) -> str:
    try:
        if abs(x - round(x)) < 1e-9:
            return f"{int(round(x)):,}".replace(",", " ")
        s = f"{x:,.6f}".rstrip('0').rstrip('.')
        return s.replace(",", " ")
    except Exception:
        return str(x)


# ----------------------------------------------------------------
# GUI layout
# ----------------------------------------------------------------
form_frame = ctk.CTkFrame(root)
form_frame.pack(padx=20, pady=20, fill="both", expand=True)
ctk.CTkLabel(form_frame, text="Trade Entry Form", font=("Arial", sp(14))).pack(pady=2)

# === top row (Branch/Portfolio/Counterparty • Dates • Currency/Deal Type) ===
top_row = ctk.CTkFrame(form_frame, fg_color="transparent")
branch_container   = ctk.CTkFrame(top_row)
currency_container = ctk.CTkFrame(top_row)
date_container     = ctk.CTkFrame(top_row)
branch_container.grid(  row=0, column=0, padx=(0,2), pady=0, sticky="nsew")
currency_container.grid(row=0, column=1, padx=2,     pady=0, sticky="nsew")
date_container.grid(    row=0, column=2, padx=(2,0), pady=0, sticky="nsew")
top_row.pack(pady=0, fill="x")
for c in range(3): top_row.grid_columnconfigure(c, weight=1)

# --- Branch(auto), Portfolio, Counterparty ---
branch_frame = ctk.CTkFrame(branch_container)
branch_frame.grid(row=0, column=0, padx=(0,6), pady=0, sticky="nsew")

ctk.CTkLabel(branch_frame, text="Branch (auto)").grid(row=0, column=0, padx=2, pady=2)
branch_var = tk.StringVar(value="")
branch_option = ctk.CTkEntry(branch_frame, width=70, textvariable=branch_var, state="disabled")
branch_option.grid(row=0, column=1, padx=2, pady=2, sticky="e")

# --- Portfolio dropdown (DB) ---
ctk.CTkLabel(branch_frame, text="Portfolio").grid(row=1, column=0, padx=2, pady=2)

vals_port = fetch_portfolios() or []

if has_ctk_combobox:
    portfolio_option = ctk.CTkComboBox(
        branch_frame,
        values=vals_port,
        width=180,
        state="readonly",
        corner_radius=8,            # runda hörn
        border_width=1,
        fg_color="#3B8ED0",
        text_color="#FFFFFF",
        button_color="#3B8ED0",
        button_hover_color="#36719F",
        command=lambda _: on_portfolio_change()
    )
    if vals_port:
        portfolio_option.set(vals_port[0])
else:
    # Fallback: se Alternativ B nedan (RoundedCombo)
    portfolio_option = RoundedCombo(
        branch_frame, values=vals_port, width=180,
        command=lambda _: on_portfolio_change(),
        corner_radius=8, border_width=1,
        frame_color="#FFFFFF", border_color="#A0A0A0", arrowsize=12
    )
    if vals_port and (portfolio_option.get() or "") not in vals_port:
        portfolio_option.set(vals_port[0])
portfolio_option.grid(row=1, column=1, padx=2, pady=2, sticky="e")

style_optionmenu(portfolio_option)

# init portfolios
try:
    vals_port = fetch_portfolios() or []
except Exception:
    vals_port = []
portfolio_option.configure(values=vals_port)
if vals_port:
    if (portfolio_option.get() or "") not in vals_port:
        portfolio_option.set(vals_port[0])
    try:
        init_br, _, _ = portfolio_info_db(portfolio_option.get())
        branch_var.set(init_br)
    except Exception:
        pass
else:
    portfolio_option.set("")
    branch_var.set("")

def allowed_counterparties(br: str) -> list[str]:
    return fetch_counterparties((br or "").strip())

def style_combobox(cb: "ctk.CTkComboBox"):
    """Seamless 'pill' look: samma färg på fält och pilknapp, en gemensam border."""
    try:
        base = "#FFFFFF"       # bakgrund på hela pillen
        accent = "#A0A0A0"     # border runt hela kontrollen
        cb.configure(
            corner_radius=8,
            border_width=1,
            fg_color=base,           # textfältets färg
            text_color="#000000",
            button_color=base,       # <- samma som fg_color
            button_hover_color=base, # <- samma som fg_color (eller svagt nyans)
            # Om du har dropdown-parametrar i din CTk-version:
            # dropdown_fg_color=base, dropdown_hover_color="#F2F2F2",
            # border_color=accent    # i nyare CTk: om stöd finns, sätt border-färg
        )
    except Exception:
        pass

ctk.CTkLabel(branch_frame, text="Counterparty").grid(row=2, column=0, padx=2, pady=2)

_counter_init_vals = allowed_counterparties(branch_var.get())

if has_ctk_combobox:
    counterparty_option = ctk.CTkComboBox(
        branch_frame,
        values=_counter_init_vals,
        width=180,
        state="readonly",
        corner_radius=8,
        border_width=1,
        fg_color="#3B8ED0",
        text_color="#FFFFFF",
        button_color="#3B8ED0",
        button_hover_color="#36719F",
        command=lambda _: on_counterparty_change()
    )
    if _counter_init_vals:
        counterparty_option.set(_counter_init_vals[0])
else:
    counterparty_option = RoundedCombo(
        branch_frame, values=_counter_init_vals, width=180,
        command=lambda _: on_counterparty_change(),
        corner_radius=8, border_width=1,
        frame_color="#FFFFFF", border_color="#A0A0A0", arrowsize=12
    )
    if _counter_init_vals and (counterparty_option.get() or "") not in _counter_init_vals:
        counterparty_option.set(_counter_init_vals[0])

counterparty_option.grid(row=2, column=1, padx=2, pady=2, sticky="e")

if _counter_init_vals:
    counterparty_option.set(_counter_init_vals[0])

ctk.CTkLabel(branch_frame, text="Deal purpose").grid(row=3, column=0, padx=2, pady=2)
deal_purpose_option = ctk.CTkOptionMenu(
    branch_frame,
    values=(fetch_deal_purposes() or [""]),  # hämtas från DB
    width=180,
    command=lambda _: update_summary_label()
)

deal_purpose_option.grid(row=3, column=1, padx=2, pady=2, sticky="e")
style_optionmenu(deal_purpose_option)
branch_frame.grid_columnconfigure(0, weight=0)
branch_frame.grid_columnconfigure(1, weight=1)

# --- Dates ---
date_frame = ctk.CTkFrame(date_container)
date_frame.grid(row=0, column=1, padx=6, pady=0, sticky="nsew")
date_frame.grid_columnconfigure(0, weight=0)
date_frame.grid_columnconfigure(1, weight=0)

ctk.CTkLabel(date_frame, text="Trade Date").grid(row=0, column=0, padx=2, pady=2, sticky="w")
trade_date = ctk.CTkEntry(date_frame, width=90)
trade_date.grid(row=0, column=1, pady=2, padx=2, sticky="e")

ctk.CTkLabel(date_frame, text="Value Date").grid(row=1, column=0, padx=2, pady=2, sticky="w")
value_date = ctk.CTkEntry(date_frame, width=90)
value_date.grid(row=1, column=1, pady=2, padx=2, sticky="e")

ctk.CTkLabel(date_frame, text="Maturity Date").grid(row=2, column=0, padx=2, pady=2, sticky="w")
maturity_date = ctk.CTkEntry(date_frame, width=90)
maturity_date.grid(row=2, column=1, padx=2, pady=2, sticky="e")

# select-all bindings
def _sel_all_focus_in(event):
    w = event.widget
    w.select_range(0, tk.END); w.icursor(tk.END)
def _sel_all_click(event):
    w = event.widget
    w.focus_set(); w.select_range(0, tk.END); w.icursor(tk.END)
    return "break"
def _sel_all_ctrl_a(event):
    w = event.widget
    w.select_range(0, tk.END); w.icursor(tk.END)
    return "break"

for w in (trade_date, value_date, maturity_date):
    w.bind("<FocusIn>", _sel_all_focus_in, add="+")
    w.bind("<Button-1>", _sel_all_click, add="+")
    w.bind("<Control-a>", _sel_all_ctrl_a, add="+")
today = date.today()
trade_date.delete(0, "end")
trade_date.insert(0, fmt(today))

def set_entry(e, d: date):
    e.delete(0, "end")
    e.insert(0, fmt(d))

# remember quick buttons
last_quick = {"call": None}
value_expr   = {"text": None}
maturity_expr= {"text": None}

# short expressions
def compute_value_from_expr(expr: str) -> Optional[date]:
    m = re.fullmatch(r"\s*(\d+)\s*d\s*", expr.lower())
    if not m: return None
    n = int(m.group(1))
    base = parse_trade_date()
    return following(base) if n == 0 else shift_business_days(base, n)

def compute_maturity_from_expr(expr: str, val_date: date) -> Optional[date]:
    m = re.fullmatch(r"\s*(\d+)\s*([wmy])\s*", expr.lower())
    if not m: return None
    n = int(m.group(1)); unit = m.group(2)
    if unit == "w": return shift_business_days(val_date, 5*n)
    if unit == "m": return following(add_months(val_date, n))
    if unit == "y": return following(add_months(val_date, 12*n))
    return None

def recompute_from_expressions():
    if value_expr["text"]:
        v_new = compute_value_from_expr(value_expr["text"])
        if v_new: set_entry(value_date, v_new)
        v_base = parse_flexible_date(value_date.get() or "") or parse_trade_date()
        v_base = following(v_base)
        if maturity_expr["text"]:
            m_new = compute_maturity_from_expr(maturity_expr["text"], v_base)
            if m_new: set_entry(maturity_date, m_new)

def on_value_entry_commit(event=None):
    txt = (value_date.get() or "").strip()
    v = compute_value_from_expr(txt)
    if v:
        set_entry(value_date, v)
        value_expr["text"] = txt
        if maturity_expr["text"]:
            recompute_from_expressions()
        update_summary_label()
        refresh_fixed_income()
        return
    v_abs = parse_flexible_date(txt)
    if v_abs:
        set_entry(value_date, v_abs)
        value_expr["text"] = None
        if maturity_expr["text"]:
            recompute_from_expressions()
        update_summary_label()
        refresh_fixed_income()
        return
    set_entry(value_date, following(parse_trade_date()))
    value_expr["text"] = None
    if maturity_expr["text"]:
        recompute_from_expressions()
    update_summary_label()
    refresh_fixed_income()

def on_maturity_entry_commit(event=None):
    txt = (maturity_date.get() or "").strip()
    v_base = parse_flexible_date(value_date.get() or "") or following(parse_trade_date())
    mdt = compute_maturity_from_expr(txt, v_base)
    if mdt:
        set_entry(maturity_date, mdt)
        maturity_expr["text"] = txt
        update_summary_label()
        return
    m_abs = parse_flexible_date(txt)
    if m_abs:
        set_entry(maturity_date, m_abs)
        maturity_expr["text"] = None
        update_summary_label()
        return
    set_entry(maturity_date, following(v_base))
    maturity_expr["text"] = None
    update_summary_label()

# auto-normalize patterns
_TWO_PART   = re.compile(r"^\s*\d{1,2}[-/.]\d{1,2}\s*$")
_FOUR_DIG   = re.compile(r"^\s*\d{4}\s*$")
_SIX_DIG    = re.compile(r"^\s*\d{6}\s*$")
_YY_SEP     = re.compile(r"^\s*\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*$")
_EXPR_V     = re.compile(r"^\s*\d+\s*d\s*$", re.IGNORECASE)
_EXPR_M     = re.compile(r"^\s*\d+\s*[wmy]\s*$", re.IGNORECASE)
_TRADE_SHORT= re.compile(r"^\s*\d{4}\s*$")
_TRADE_TWO  = re.compile(r"^\s*\d{1,2}[-/.]\d{1,2}\s*$")
_TRADE_SIX  = re.compile(r"^\s*\d{6}\s*$")
_TRADE_YY   = re.compile(r"^\s*\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*$")

def _maybe_auto_normalize_trade(event=None):
    t = (trade_date.get() or "").strip()
    if (_TRADE_SHORT.match(t) or _TRADE_TWO.match(t) or _TRADE_SIX.match(t) or _TRADE_YY.match(t)):
        on_trade_date_commit()
trade_date.bind("<KeyRelease>", _maybe_auto_normalize_trade, add="+")

def _maybe_auto_normalize_value(event=None):
    t = (value_date.get() or "").strip()
    if _EXPR_V.match(t) or _TWO_PART.match(t) or _FOUR_DIG.match(t) or _SIX_DIG.match(t) or _YY_SEP.match(t):
        on_value_entry_commit()
def _maybe_auto_normalize_maturity(event=None):
    t = (maturity_date.get() or "").strip()
    if len(t) >= 6 and (_EXPR_M.match(t) or _TWO_PART.match(t) or _FOUR_DIG.match(t) or _SIX_DIG.match(t) or _YY_SEP.match(t)):
        on_maturity_entry_commit()

trade_date.configure(placeholder_text="YYYY-MM-DD / MM-DD / YY-MM-DD / YYMMDD / MMDD")
value_date.configure(placeholder_text="YYYY-MM-DD / MM-DD / YY-MM-DD / YYMMDD / MMDD eller Nd (1d, 2d)")
maturity_date.configure(placeholder_text="YYYY-MM-DD / MM-DD / YY-MM-DD / YYMMDD / MMDD eller Nw/Nm/Ny (1w, 1m, 1y)")

value_date.bind("<KeyRelease>", _maybe_auto_normalize_value, add="+")
maturity_date.bind("<KeyRelease>", _maybe_auto_normalize_maturity, add="+")

# Quick buttons
quick_frame = ctk.CTkFrame(date_frame, fg_color="transparent")
quick_frame.grid(row=0, column=2, rowspan=3, padx=(8,0), pady=0, sticky="ne")

def _reset_expr_state():
    value_expr["text"] = None
    maturity_expr["text"] = None

def fill_on():
    base = parse_trade_date()
    val = base if is_business_day(base) else shift_business_days(base, 1)
    mat = shift_business_days(val, 1)
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_on
    _reset_expr_state()
    update_summary_label()

def fill_tn():
    base = parse_trade_date()
    val = shift_business_days(base, 1)
    mat = shift_business_days(val, 1)
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_tn
    _reset_expr_state()
    update_summary_label()

def fill_s1m():
    base = parse_trade_date()
    val = shift_business_days(base, 2)
    mat = following(add_months(val, 1))
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_s1m
    _reset_expr_state()
    update_summary_label()

def fill_s2m():
    base = parse_trade_date()
    val = shift_business_days(base, 2)
    mat = following(add_months(val, 2))
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_s2m
    _reset_expr_state()
    update_summary_label()

def fill_s3m():
    base = parse_trade_date()
    val = shift_business_days(base, 2)
    mat = following(add_months(val, 3))
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_s3m
    _reset_expr_state()
    update_summary_label()

def fill_s1y():
    base = parse_trade_date()
    val = shift_business_days(base, 2)
    mat = following(add_months(val, 12))
    set_entry(value_date, val)
    set_entry(maturity_date, mat)
    last_quick["call"] = fill_s1y
    _reset_expr_state()
    update_summary_label()

ctk.CTkButton(quick_frame, text="O/N",  width=px(52), height=px(26), command=fill_on).grid(row=0, column=0, pady=2, padx=2)
ctk.CTkButton(quick_frame, text="T/N",  width=px(52), height=px(26), command=fill_tn).grid(row=0, column=1, pady=2, padx=2)
ctk.CTkButton(quick_frame, text="S/1M", width=px(52), height=px(26), command=fill_s1m).grid(row=1, column=0, pady=2, padx=2)
ctk.CTkButton(quick_frame, text="S/2M", width=px(52), height=px(26), command=fill_s2m).grid(row=1, column=1, pady=2, padx=2)
ctk.CTkButton(quick_frame, text="S/3M", width=px(52), height=px(26), command=fill_s3m).grid(row=2, column=0, pady=2, padx=2)
ctk.CTkButton(quick_frame, text="S/1Y", width=px(52), height=px(26), command=fill_s1y).grid(row=2, column=1, pady=2, padx=2)

# --- Currency / Deal Type ---
currency_frame = ctk.CTkFrame(currency_container)
currency_frame.grid(row=0, column=2, padx=(6,0), pady=0, sticky="w")

ctk.CTkLabel(currency_frame, text="Deal Currency").grid(row=0, column=0, padx=2, pady=2, sticky="w")
deal_currency = ctk.CTkOptionMenu(currency_frame, width=70, values=fetch_currencies())
deal_currency.grid(row=0, column=1, padx=2, pady=2, sticky="w")
style_optionmenu(deal_currency)

dealtype_right = ctk.CTkFrame(currency_container)
dealtype_right.grid(row=1, column=2, padx=(6,0), pady=(6,0), sticky="w")
ctk.CTkLabel(dealtype_right, text="Deal Type").grid(row=0, column=0, rowspan=2, padx=2, pady=(2,0), sticky="w")

deal_type_var = tk.StringVar(value="Loan")
rb_loan    = ctk.CTkRadioButton(dealtype_right, text="Loan",        value="Loan",        variable=deal_type_var)
rb_deposit = ctk.CTkRadioButton(dealtype_right, text="Deposit",     value="Deposit",     variable=deal_type_var)
rb_fixed   = ctk.CTkRadioButton(dealtype_right, text="Fixed income",value="Fixed income",variable=deal_type_var)
rb_loan.grid(   row=0, column=1, columnspan=2, padx=2, pady=(2,2), sticky="w")
rb_deposit.grid(row=1, column=1, columnspan=2, padx=2, pady=(0,6), sticky="w")
rb_fixed.grid(  row=2, column=1, columnspan=2, padx=2, pady=(0,6), sticky="w")

# --- Fixed Income frame ---
fixed_income_frame = ctk.CTkFrame(form_frame)

instrument_row = ctk.CTkFrame(fixed_income_frame)
instrument_row.pack(anchor="w", padx=4, pady=4)
ctk.CTkLabel(instrument_row, text="Instrument").pack(side="left", padx=(0,8))
instrument_option = ctk.CTkOptionMenu(instrument_row, values=["(Laddas från DB)"], width=140)
instrument_option.pack(side="left")

sellbuy_var = tk.BooleanVar(value=True)  # True=Sell, False=Buy
sellbuy_switch = ctk.CTkSwitch(instrument_row, text="Sell", variable=sellbuy_var,
                               onvalue=True, offvalue=False,
                               command=lambda: (sellbuy_switch.configure(text="Sell" if sellbuy_var.get() else "Buy"),
                                                refresh_cashflow()))
sellbuy_switch.pack(side="left", padx=(8,0))

fi_price_label = ctk.CTkLabel(fixed_income_frame, text=" Clean Price: –")
fi_price_label.pack(anchor="w", padx=8)

NUM_INFO_COLS = 6
INSTRUMENT_FIELDS = ["Secid","Issue Date","Maturity Date","Coupon Rate","Fixed/Floater","Currency",
                     "Coupon frequency","Daycount basis","Product code","Product type",
                     "Settlement days","Spread Rate","EX-div days","Fixing Reference Rate",
                     "Cash amount decimals","Date Adjustment"]

# --- Daycount helpers & Excel PRICE equivalent (unchanged core math) ---
def _daycount_30_360_us(d1: date, d2: date) -> int:
    d1d = 30 if d1.day == 31 else d1.day
    d2d = d2.day
    if d2.day == 31 and d1d == 30:
        d2d = 30
    return 360*(d2.year-d1.year) + 30*(d2.month-d1.month) + (d2d-d1d)

def _daycount(basis: str, d1: date, d2: date) -> int:
    b = (basis or "").upper().strip()
    if b.startswith("30/360") or b == "US 30/360": return _daycount_30_360_us(d1, d2)
    if b in ("EBOND", "EUROPEAN 30/360"):         return _daycount_30_360_eu(d1, d2)
    if b in ("A/365","ACT/365","ACT/365F"):       return (d2-d1).days
    return (d2-d1).days  # default ACT/360 equivalent numerator

def _daycount_30_360_eu(d1: date, d2: date) -> int:
    d1d = 30 if d1.day == 31 else d1.day
    d2d = 30 if d2.day == 31 else d2.day
    return 360*(d2.year-d1.year) + 30*(d2.month-d1.month) + (d2d-d1d)

def _months_step_from_freq(freq: int) -> int:
    return {1:12, 2:6, 4:3, 12:1}.get(freq, 12)

def _add_months_unadjusted(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months)//12
    m = (d.month - 1 + months)%12 + 1
    dd = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, dd)

def _prev_coupon_date(maturity: date, freq: int, ref_after: date) -> date:
    step = _months_step_from_freq(freq)
    cur = maturity
    while True:
        prev_ = _add_months_unadjusted(cur, -step)
        if prev_ <= ref_after:
            return prev_
        cur = prev_

def _next_coupon_date(maturity: date, freq: int, ref_after: date) -> date:
    step = _months_step_from_freq(freq)
    cur = maturity
    while cur > ref_after:
        prev_ = _add_months_unadjusted(cur, -step)
        if prev_ <= ref_after:
            return cur
        cur = prev_
    return maturity

def _count_coupons(next_coupon: date, maturity: date, freq: int) -> int:
    step = _months_step_from_freq(freq)
    n = 0; cur = next_coupon
    while cur <= maturity:
        n += 1
        cur = _add_months_unadjusted(cur, step)
    return n

def excel_price_equivalent(settlement: date, maturity: date,
                           coupon_rate_pct: float, yield_pct: float,
                           freq: int, basis: str, redemption: float = 100.0) -> float:
    if settlement >= maturity:
        return 0.0
    if freq not in (1,2,4,12):
        freq = 1
    y = (yield_pct or 0.0)/100.0
    C = 100.0*(coupon_rate_pct or 0.0)/100.0/freq
    q = 1.0 + (y/freq)

    nextC = _next_coupon_date(maturity, freq, settlement)
    lastC = _prev_coupon_date(maturity, freq, settlement)

    E   = _daycount(basis, lastC, nextC)
    A   = _daycount(basis, lastC, settlement)
    DSC = _daycount(basis, settlement, nextC)
    if E <= 0:
        E = max(1, (nextC - lastC).days)
    phi = DSC/float(E)
    N   = _count_coupons(nextC, maturity, freq)

    if N <= 1:
        DSR = E - A
        T1  = C + redemption
        T2  = (y/freq)*(DSR/float(E)) + 1.0
        T3  = C*(A/float(E))
        return round((T1/T2) - T3, 3)

    pv = 0.0
    for k in range(1, N+1):
        exp = (k-1) + phi
        pv += C * (q ** (-exp))
    pv += redemption * (q ** (-(N-1+phi)))
    return round(pv - (C*(A/float(E))), 3)

# --- instrument info panel ---
FIELD_MAP = {
    "Secid":"Secid", "Issue Date":"Issue Date", "Mat. Date":"Maturity Date",
    "Coupon Rate":"Coupon Rate", "Fixed/Floater":"Fixed/Floater", "Currency":"Currency",
    "Coupon freq.":"Coupon frequency", "Daycount basis":"Daycount basis",
    "Product code":"Product code", "Product type":"Product type", "Settl. days":"Settlement days",
    "Spread Rate":"Spread Rate", "EX-div days":"EX-div days", "Fixing Ref. Rate":"Fixing Reference Rate",
    "Cash amt dec.":"Cash amount decimals", "Date Adjustment":"Date Adjustment"
}

instrument_info_container = ctk.CTkFrame(fixed_income_frame)

visible_fields_vars: dict[str, tk.BooleanVar] = {}

def get_visible_fields() -> list[str]:
    if visible_fields_vars:
        return [f for f, var in visible_fields_vars.items() if var.get()]
    flags = load_global_field_flags()
    if flags:
        return [f for f, vis in flags.items() if vis]
    prefs_list = load_visible_fields_prefs()
    if prefs_list:
        return prefs_list
    return ["Secid", "Currency", "Coupon Rate", "Maturity Date"]

def show_instrument_info(info: dict, columns: int = NUM_INFO_COLS):
    for w in instrument_info_container.winfo_children():
        w.destroy()
    fields_to_show = [f for f in get_visible_fields() if f in FIELD_MAP]
    if not fields_to_show:
        instrument_info_container.pack_forget()
        return
    instrument_info_container.pack(anchor="w", padx=4, pady=4)
    parts = []
    for gui_name in fields_to_show:
        db_name = FIELD_MAP.get(gui_name, gui_name)
        val = info.get(db_name, "")
        parts.append(f"{gui_name}: {val}")
    text_line = " | ".join(parts)
    ctk.CTkLabel(instrument_info_container, text=text_line, anchor="w", wraplength=900)\
        .pack(anchor="w", padx=4, pady=4)

def on_instrument_change(selected):
    info = fetch_instrument_info(selected)
    # 1) set Maturity Date from instrument
    mat_date = parse_flexible_date(info.get("Maturity Date", "") or "")
    if mat_date:
        set_entry(maturity_date, mat_date)
    # 2) Value Date = Trade Date + settlement_days
    td = parse_trade_date()
    try:
        settle_days = int(info.get("Settlement days", 0) or 0)
    except ValueError:
        settle_days = 0
    val_date = shift_business_days(td, settle_days)
    set_entry(value_date, val_date)
    # 3) refresh info panel
    show_instrument_info(info, columns=NUM_INFO_COLS)
    # 4) refresh FI pricing/cashflows
    refresh_fixed_income()
    refresh_cashflow()
    # 5) uppdatera summary-label (FI-produktkod/typ)
    try:
        update_summary_label()
    except Exception:
        pass

instrument_option.configure(command=on_instrument_change)

# --- Mid Row: Rate (left) / Cash (right) ---
mid_row = ctk.CTkFrame(form_frame, fg_color="transparent")
cash_container = ctk.CTkFrame(mid_row)  # right panel (we show it to the left for layout)
rate_container = ctk.CTkFrame(mid_row)  # left panel
cash_container.grid(row=0, column=0, padx=(0,2), pady=0, sticky="nsew")
rate_container.grid(row=0, column=1, padx=(2,0), pady=0, sticky="nw")
mid_row.grid_columnconfigure(0, weight=0)
mid_row.grid_columnconfigure(1, weight=1)
mid_row.pack(pady=(6,0), fill="x")

# Rate panel
index_frame = ctk.CTkFrame(rate_container)
index_frame.grid(row=0, column=0, sticky="nw")

ctk.CTkLabel(index_frame, text="Rate Type").grid(row=0, column=0, padx=2, pady=(2,0), sticky="w")
rate_type = ctk.CTkOptionMenu(index_frame, width=120, values=["Fixed", "Floating"])
rate_type.grid(row=0, column=1, padx=2, pady=(0,6), sticky="w")
style_optionmenu(rate_type)

reference_rate_label = ctk.CTkLabel(index_frame, text="Ref. Rate")
reference_rate = ctk.CTkOptionMenu(index_frame, width=120,
                                   values=["STIBOR","EURIBOR","SOFR","SONIA","NIBOR","SARON"])
spread_label = ctk.CTkLabel(index_frame, text="Spread (%)")
spread_entry = ctk.CTkEntry(index_frame, width=60)
frequency_label = ctk.CTkLabel(index_frame, text="Frequency")
frequency = ctk.CTkOptionMenu(index_frame, width=120,
                               values=["At Maturity","Discounted","Annually","Semi-Annually","Quarterly","Monthly"])

def on_frequency_change(choice: str):
    update_summary_label()
    if choice.strip() == "Discounted":
        rate_mode_switch.grid()  # show switch
    else:
        rate_mode_switch.grid_remove()

frequency.configure(command=on_frequency_change)

reference_rate_label.grid(row=0, column=2, padx=2, pady=(2,0), sticky="w")
reference_rate.grid(      row=0, column=3, padx=2, pady=(0,6), sticky="w")
style_optionmenu(reference_rate)
spread_label.grid(        row=0, column=4, padx=2, pady=(2,0), sticky="w")
spread_entry.grid(        row=0, column=5, padx=2, pady=(0,6), sticky="w")
frequency_label.grid(     row=1, column=0, padx=2, pady=(2,0), sticky="w")
frequency.grid(           row=1, column=1, padx=2, pady=(0,6), sticky="w")
style_optionmenu(frequency)

# Daycount + BTB
daycount_var = tk.StringVar(value="A/360")
daycount_frame = ctk.CTkFrame(index_frame, fg_color="transparent")
rb_dc_a360   = ctk.CTkRadioButton(daycount_frame, text="A/360",  value="A/360",  variable=daycount_var,
                                  command=lambda: update_summary_label())
rb_dc_a365   = ctk.CTkRadioButton(daycount_frame, text="A/365",  value="A/365",  variable=daycount_var,
                                  command=lambda: update_summary_label())
rb_dc_30360  = ctk.CTkRadioButton(daycount_frame, text="30/360", value="30/360", variable=daycount_var,
                                  command=lambda: update_summary_label())
btb_var      = tk.BooleanVar(value=False)
rb_btb       = ctk.CTkCheckBox(daycount_frame, text="BTB", variable=btb_var,
                               command=lambda: update_summary_label())
rb_dc_a360.grid( row=0, column=0, padx=(2,6), pady=(0,6), sticky="w")
rb_dc_a365.grid( row=0, column=1, padx=(0,6), pady=(0,6), sticky="w")
rb_dc_30360.grid(row=0, column=2, padx=(0,2), pady=(0,6), sticky="w")
rb_btb.grid(    row=0, column=3, padx=(0,2), pady=(0,6), sticky="w")
daycount_frame.grid(row=1, column=2, columnspan=4, padx=2, pady=(0,6), sticky="w")

def update_rate_type(choice: str):
    if choice == "Floating":
        reference_rate_label.grid(row=0, column=2, padx=2, pady=(2,0), sticky="w")
        reference_rate.grid(      row=0, column=3, padx=2, pady=(0,6), sticky="w")
        spread_label.grid(        row=0, column=4, padx=2, pady=(2,0), sticky="w")
        spread_entry.grid(        row=0, column=5, padx=2, pady=(0,6), sticky="w")
    else:
        reference_rate_label.grid_remove()
        reference_rate.grid_remove()
        spread_label.grid_remove()
        spread_entry.grid_remove()
        spread_entry.delete(0, "end")

def _on_rate_type_change(choice: str):
    update_rate_type(choice)
    update_summary_label()

rate_type.configure(command=_on_rate_type_change)
update_rate_type(rate_type.get())

# --- instrument change is already configured above ---

# --- Cash panel ---
cash_frame = ctk.CTkFrame(cash_container)
cash_frame.grid(row=0, column=0, sticky="nsew")
ctk.CTkLabel(cash_frame, text="Amount").grid(row=0, column=0, padx=2, pady=(2,0), sticky="w")
amount_entry = ctk.CTkEntry(cash_frame, width=120)
amount_entry.configure(placeholder_text="t.ex. 1,5m (1500) eller 1,5mm (1500000)")
amount_entry.bind("<KeyRelease>", lambda e: refresh_cashflow(), add="+")
amount_entry.bind("<FocusOut>",  lambda e: refresh_cashflow(), add="+")
amount_entry.grid(row=0, column=1, padx=2, pady=(0,6), sticky="ew")

# normalize on commit
def on_amount_commit(event=None):
    txt = (amount_entry.get() or "").strip()
    if not txt:
        try: refresh_cashflow()
        except Exception: pass
        return
    val = parse_amount_flex(txt)
    pretty = format_amount_entry(val)
    try:
        amount_entry.delete(0, 'end')
        amount_entry.insert(0, pretty)
    except Exception:
        pass
    try: refresh_cashflow()
    except Exception: pass
    try: update_summary_label()
    except Exception: pass

amount_entry.bind("<Return>",    on_amount_commit, add="+")
amount_entry.bind("<KP_Enter>",  on_amount_commit, add="+")
amount_entry.bind("<FocusOut>",  on_amount_commit, add="+")
_AM_SUFFIX = re.compile(r'^\s*[0-9\s]*(?:[.,]\d+)?\s*(mm|m)\s*$', re.IGNORECASE)
def _maybe_auto_normalize_amount(event=None):
    t = (amount_entry.get() or "").strip()
    if not t: return
    if _AM_SUFFIX.match(t): on_amount_commit()
amount_entry.bind("<KeyRelease>", _maybe_auto_normalize_amount, add="+")

ctk.CTkLabel(cash_frame, text="Interest Rate (%)").grid(row=1, column=0, padx=2, pady=(2,0), sticky="w")
interest_entry = ctk.CTkEntry(cash_frame, width=60)
interest_entry.grid(row=1, column=1, padx=2, pady=(0,6), sticky="e")
interest_entry.bind("<KeyRelease>", lambda e: refresh_cashflow(), add="+")
interest_entry.bind("<FocusOut>",  lambda e: refresh_cashflow(), add="+")
interest_entry.bind("<KeyRelease>", lambda e: refresh_fixed_income(), add="+")

# discounted / nominal switch (only visible when Frequency=Discounted)
rate_mode_var = tk.BooleanVar(value=False)  # False=Nominal, True=Discounted
rate_mode_switch = ctk.CTkSwitch(cash_frame, text="Nominal",
                                 variable=rate_mode_var, onvalue=True, offvalue=False,
                                 command=lambda: (rate_mode_switch.configure(text="Discounted" if rate_mode_var.get() else "Nominal"),
                                                  refresh_cashflow()))
rate_mode_switch.grid(row=2, column=0, columnspan=2, padx=2, pady=(0,6), sticky="w")
rate_mode_switch.grid_remove()

cash_frame.grid_columnconfigure(0, weight=1)
cash_frame.grid_columnconfigure(1, weight=1)

# ----------------------------------------------------------------
# Summary label (DB only – no 'matrix' checks)
# ----------------------------------------------------------------
def _norm_text(x: str) -> str:
    if x is None: return ""
    x = unicodedata.normalize("NFKD", str(x)).encode("ascii","ignore").decode("ascii")
    return re.sub(r"\s+", " ", x.strip())

summary_frame = ctk.CTkFrame(form_frame)
summary_frame.pack(pady=(6,0), fill="x")
summary_label = ctk.CTkLabel(
    summary_frame,
    text="Br: – | Portf short: – | Cost center: – | Produktkod: – | Produkttyp: –",
    anchor="w",
    font=("Arial", sp(12))
)
summary_label.pack(fill="x")

def portfolio_info(portf_long: str) -> tuple[str,str,str]:
    try:
        return portfolio_info_db(portf_long)
    except Exception:
        return ("","","")

def update_summary_label():
    # 1) branch from portfolio (DB)
    portflng = (portfolio_option.get() or "").strip()
    br_from_portfolio, portf_short2, cost_center2 = portfolio_info(portflng)

    # 2) Counterparty & purpose
    cp = (counterparty_option.get() or "").strip()
    deal_purpose = (deal_purpose_option.get() or "").strip()

    # 3) Special rule: HOG POLEN -> Branch 11
    effective_br = "11" if cp == "HOG POLEN" else br_from_portfolio

    # 4) Update Branch(auto)
    branch_var.set(effective_br)

    # 5) product code/type via DB
    dealtype = (deal_type_var.get() or "").strip()
    v = parse_flexible_date(value_date.get() or "") or following(parse_trade_date())
    m = parse_flexible_date(maturity_date.get() or "") or following(v)
    rt = (rate_type.get() or "").strip()

    # fallback: if short/cost not found with one-arg, try with branch+portfolio
    if not portf_short2 or not cost_center2:
        _, portf_short2, cost_center2 = portfolio_info_db(effective_br, portflng)

    # === Fixed income: hämta Produktkod/Produkttyp från valt instrument ===
    if dealtype == "Fixed income":
        instr_id = instrument_option.get() or ""
        info = fetch_instrument_info(instr_id) if instr_id and instr_id != "(Laddas från DB)" else {}
        produktkod = str(info.get("Product code", "") or "")
        produkttyp = str(info.get("Product type", "") or "")
    else:
        produktkod, produkttyp = fetch_product(
            effective_br, dealtype, rt, v, m, cp, deal_purpose
        )


    summary_label.configure(
        text=(
            f"Br: {effective_br or '–'} | "
            f"Portf short: {portf_short2 or '–'} | "
            f"Cost center: {cost_center2 or '–'} | "
            f"Produktkod: {produktkod or '–'} | "
            f"Produkttyp: {produkttyp or '–'}"
        )
    )
    try:
        refresh_cashflow()
    except Exception:
        pass

# ----------------------------------------------------------------
# Admin window (CRUD for data tables)
# ----------------------------------------------------------------
def open_admin_window():
    admin_win = ctk.CTkToplevel(root)
    admin_win.title("Admin Module")
    admin_win.geometry(f"{px(1000)}x{px(520)}")
    bring_over_top_once(admin_win, root_window=root, drop_after_ms=200)

    # --- Styling (clam; enkel & tillräcklig) ---
    style = ttk.Style()
    original_theme = style.theme_use()
    try:
        style.theme_use("clam")        # tema som respekterar heading/row-attribut bättre
    except Exception:
        pass

    # --- Återställ temat när Admin stängs ---
    def _restore_theme(_event=None):
        try:
            ttk.Style().theme_use(BASE_TTK_THEME)  # tillbaka till bas-temat
        except Exception:
            pass

    admin_win.protocol("WM_DELETE_WINDOW", lambda: (_restore_theme(), admin_win.destroy()))

    # 1) Sätt globala Tk-fonter (ttk tenderar att använda dessa under huven)
#    try:
#        tkfont.nametofont("TkDefaultFont").configure(family="Segoe UI", size=10)
#        tkfont.nametofont("TkTextFont").configure(family="Segoe UI", size=10)
#        tkfont.nametofont("TkHeadingFont").configure(family="Segoe UI", size=14, weight="bold")
#    except Exception:
#        pass

    # 2) Namngivna fonter för tydlig kontroll (ändra storlekarna som du vill)
    #    Tips: vill du garantera pixelstorlek, använd negativ size = pixlar (ex: size=-int(px(13)))
    admin_row_font  = tkfont.Font(name="AdminRowFont",  family="Segoe UI", size=14)
    admin_head_font = tkfont.Font(name="AdminHeadFont", family="Segoe UI", size=16, weight="bold")

    # 3) Stil + radhöjd (radhöjd avgör den visuella skillnaden)
    style.configure("Admin.Treeview",
                    font="AdminRowFont",
                    rowheight=px(24))
    style.configure("Admin.Treeview.Heading",
                    font="AdminHeadFont",
                    anchor="center",
                    padding=(px(6), px(8)))
    style.layout("Admin.Treeview", [('Treeview.treearea', {'sticky': 'nswe'})])

    # --- Tab-namn (droplist i stället för knapprad) ---
    tab_names = [
        "Portfolios",
        "Counterparties",
        "Products",
        "Counterparty→Currency",
        "Currency→RefRate",
        "Deal Purposes",     # << ny tabell
        "Currencies",        # << ny tabell
        "FI Counterparties",
    ]

    # --- Container & droplist för tabval ---


    tabs_bar = ctk.CTkFrame(admin_win); tabs_bar.pack(fill="x", pady=6)
    tab_container = ctk.CTkFrame(admin_win); tab_container.pack(fill="both", expand=True)
    tabs = {name: ctk.CTkFrame(tab_container) for name in tab_names}
    state = {"active": None}

    def show_tab(name):
        if state["active"]:
            tabs[state["active"]].grid_forget()
        tabs[name].grid(row=0, column=0, sticky="nsew")
        state["active"] = name
        populate_tree(name)

    tab_select = ctk.CTkOptionMenu(tabs_bar, values=tab_names, command=show_tab, width=260)
    tab_select.grid(row=0, column=0, padx=8, pady=(6, 6), sticky="w")
    style_optionmenu(tab_select)
    tab_container.grid_rowconfigure(0, weight=1)
    tab_container.grid_columnconfigure(0, weight=1)

    # --- Treeviews per tab ---
    trees = {}
    for name in tab_names:
        frame = tabs[name]
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=0)
        tree = ttk.Treeview(frame, show="headings", style="Admin.Treeview")
        tree.grid(row=0, column=0, sticky="nsew")
        tree.tag_configure("rowfont", font="AdminRowFont")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.grid(row=0, column=1, sticky="ns")
        trees[name] = tree

        # Bottenrad med CRUD-kontroller (nu droplist + knappar kan vara kvar; du bad om droplist för tab-val)
        btn_frame = ctk.CTkFrame(frame); btn_frame.grid(row=1, column=0, pady=6)
        ctk.CTkButton(btn_frame, text="Add",    command=lambda n=name: add_row_dialog(n)).grid(row=0, column=0, padx=4)
        ctk.CTkButton(btn_frame, text="Edit",   command=lambda n=name: edit_row_dialog(n)).grid(row=0, column=1, padx=4)
        ctk.CTkButton(btn_frame, text="Delete", command=lambda n=name: delete_row_ui(n)).grid(row=0, column=2, padx=4)

    # --- Kolumnmappar ---
    columns_map = {
        "Portfolios":            ["branch", "portfolio_long", "portfolio_short", "cost_center"],
        "Counterparties":        ["branch", "counterparty"],
        "Products":              ["branch", "deal_type", "rate_type", "counterparty", "deal_purpose", "tenor_pattern", "product_code", "product_type"],
        "Counterparty→Currency": ["counterparty", "currency"],
        "Currency→RefRate":      ["currency", "reference_rate"],
        "Deal Purposes":         ["name"],     # ny
        "Currencies":            ["code"],     # ny
        "FI Counterparties":     ["name"],
    }

    # --- Tabnamn -> DB tabell ---
    def name_to_table(name):
        return {
            "Portfolios":            "portfolios",
            "Counterparties":        "counterparties",
            "Products":              "products",
            "Counterparty→Currency": "counterparty_currency",
            "Currency→RefRate":      "currency_ref_rate",
            "Deal Purposes":         "deal_purposes",     # ny
            "Currencies":            "currencies",        # ny
            "FI Counterparties":     "fi_counterparties",
        }[name]

    def fetch_admin_rows(table: str) -> list[tuple]:
        """
        Gemensam, stabil sortering per tabell.
        Portfolios:      branch, portfolio_long
        Counterparties:  branch
        Products:        branch
        (Övriga får naturliga sorteringsnycklar)
        """
        conn = sqlite3.connect(DB_PATH)
        try:
            cur = conn.cursor()
            order_map = {
                "portfolios": "branch, portfolio_long",
                "counterparties": "branch",
                "products": "branch",
                # Bonus: rimlig ordning för övriga tabbar
                "counterparty_currency": "counterparty",
                "currency_ref_rate": "currency",
                "deal_purposes": "name",
                "currencies": "code",
                "fi_counterparties": "name",
            }
            if table in order_map:
                cur.execute(f"SELECT rowid, * FROM {table} ORDER BY {order_map[table]}")
            else:
                # Fallback om tabellen inte finns i order_map
                cur.execute(f"SELECT rowid, * FROM {table}")
            rows = cur.fetchall()
            return rows or []          # <-- garantera lista
        except Exception as ex:
            print(f"[Admin] fetch_admin_rows error for table '{table}': {ex}")
            return []                  # <-- garantera lista även vid fel
        finally:
            conn.close()

    # --- Förifyll droplist-källor (values) ---
    DEAL_TYPES = ["Loan", "Deposit", "Fixed income"]
    RATE_TYPES = ["Fixed", "Floating"]

    def populate_tree(name):
        tree = trees[name]
        cols = columns_map[name]
        cols_with_id = ["rowid"] + cols
        tree["columns"] = cols_with_id
        for c in cols_with_id:
            tree.heading(c, text=c, anchor="center")
        tree.column("rowid", width=1, stretch=False, anchor="center")
        for c in cols:
            tree.column(c, width=140, anchor="center")

        # clear & fill
        for iid in tree.get_children():
            tree.delete(iid)
        rows = fetch_admin_rows(name_to_table(name))
        rows = rows or []  # <-- skydd mot None
        for r in rows:
            tree.insert("", "end", values=r)

    # --- Bygg entry/option per kolumn beroende på tabell/kolumn ---
    def _make_input_widget(parent, table_name: str, col: str, initial_text: str = "") -> ctk.CTkBaseClass:
        # Products: droplistor för branch, deal_type, rate_type, deal_purpose
        if table_name == "products":
            if col == "branch":
                vals = fetch_branches() or [""]
                w = ctk.CTkOptionMenu(parent, values=vals, width=180); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else (vals[0] if vals else ""))
                return w
            if col == "deal_type":
                vals = DEAL_TYPES
                w = ctk.CTkOptionMenu(parent, values=vals, width=180); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else vals[0])
                return w
            if col == "rate_type":
                vals = RATE_TYPES
                w = ctk.CTkOptionMenu(parent, values=vals, width=160); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else vals[0])
                return w
            if col == "deal_purpose":
                vals = fetch_deal_purposes() or [""]
                w = ctk.CTkOptionMenu(parent, values=vals, width=220); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else (vals[0] if vals else ""))
                return w

        # Counterparty→Currency: båda fälten via droplistor
        if table_name == "counterparty_currency":
            if col == "counterparty":
                vals = fetch_all_counterparties() or [""]
                w = ctk.CTkOptionMenu(parent, values=vals, width=220); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else (vals[0] if vals else ""))
                return w
            if col == "currency":
                vals = fetch_currencies() or [""]
                w = ctk.CTkOptionMenu(parent, values=vals, width=120); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else (vals[0] if vals else ""))
                return w

        # Currency→RefRate: currency via droplist; ref rate fri text
        if table_name == "currency_ref_rate":
            if col == "currency":
                vals = fetch_currencies() or [""]
                w = ctk.CTkOptionMenu(parent, values=vals, width=120); style_optionmenu(w)
                w.set(initial_text if initial_text in vals else (vals[0] if vals else ""))
                return w

        # Deal Purposes & Currencies: enkla entries/optioner
        if table_name in ("deal_purposes", "fi_counterparties"):
            # En kolumn; låt det vara Entry för fri text
            e = ctk.CTkEntry(parent, width=240); e.insert(0, initial_text or "")
            return e
        if table_name == "currencies":
            vals = fetch_currencies() or []
            # För 'currencies' tabben vill vi kunna lägga nya koder -> Entry
            e = ctk.CTkEntry(parent, width=140); e.insert(0, initial_text or "")
            return e

        # Default: vanlig CTkEntry
        e = ctk.CTkEntry(parent, width=200); e.insert(0, initial_text or "")
        return e

    # --- Add dialog ---
    def add_row_dialog(name):
        table = name_to_table(name)
        cols = columns_map[name]
        dialog = ctk.CTkToplevel(admin_win)
        bring_over_top_once(dialog, root_window=admin_win, drop_after_ms=200)
        dialog.title(f"Add {name}")
        entries = {}
        for i, col in enumerate(cols):
            ctk.CTkLabel(dialog, text=col).grid(row=i, column=0, padx=4, pady=4, sticky="e")
            w = _make_input_widget(dialog, table, col, "")
            w.grid(row=i, column=1, padx=4, pady=4, sticky="ew")
            entries[col] = w

        info_lbl = ctk.CTkLabel(dialog, text="", text_color="red")
        info_lbl.grid(row=len(cols), column=0, columnspan=2, pady=(2, 0))

        def _get_val(widget):
            return widget.get() if hasattr(widget, "get") else ""

        def on_save():
            values = tuple(_get_val(w) for w in entries.values())
            try:
                insert_row(table, cols, values)
                dialog.destroy()
                populate_tree(name)
            except Exception as ex:
                info_lbl.configure(text=f"Insert misslyckades: {ex}")

        ctk.CTkButton(dialog, text="Save", command=on_save).grid(row=len(cols)+1, column=0, columnspan=2, pady=8)

    # --- Edit dialog (Update + Save as New) ---
    def edit_row_dialog(name):
        table = name_to_table(name)
        tree = trees[name]
        sel = tree.selection()
        if not sel: return
        values = tree.item(sel[0], "values")
        rowid = values[0]
        cols = columns_map[name]

        dialog = ctk.CTkToplevel(admin_win)
        bring_over_top_once(dialog, root_window=admin_win, drop_after_ms=200)
        dialog.title(f"Edit {name}")
        entries = {}
        for i, col in enumerate(cols):
            ctk.CTkLabel(dialog, text=col).grid(row=i, column=0, padx=4, pady=4, sticky="e")
            w = _make_input_widget(dialog, table, col, str(values[i+1]))
            w.grid(row=i, column=1, padx=4, pady=4, sticky="ew")
            entries[col] = w

        info_lbl = ctk.CTkLabel(dialog, text="", text_color="red")
        info_lbl.grid(row=len(cols), column=0, columnspan=2, pady=(2, 0))

        def _get_val(widget):
            return widget.get() if hasattr(widget, "get") else ""

        def on_save_update():
            new_vals = tuple(_get_val(w) for w in entries.values())
            try:
                update_row(table, cols, new_vals, "rowid", rowid)
                dialog.destroy()
                populate_tree(name)
            except Exception as ex:
                info_lbl.configure(text=f"Update misslyckades: {ex}")

        def on_save_as_new():
            new_vals = tuple(_get_val(w) for w in entries.values())
            try:
                insert_row(table, cols, new_vals)
                dialog.destroy()
                populate_tree(name)
            except Exception as ex:
                info_lbl.configure(text=f"Save as New misslyckades: {ex}")

        btn_row = len(cols)+1
        ctk.CTkButton(dialog, text="Save (Update)",       command=on_save_update).grid(row=btn_row, column=0, padx=6, pady=8, sticky="ew")
        ctk.CTkButton(dialog, text="Save as New (Insert)", command=on_save_as_new).grid(row=btn_row, column=1, padx=6, pady=8, sticky="ew")

    # --- Delete (radspecifik via rowid) ---
    def delete_row_ui(name):
        table = name_to_table(name)
        tree = trees[name]
        sel = tree.selection()
        if not sel: return
        values = tree.item(sel[0], "values")
        rowid = values[0]
        delete_row(table, "rowid", rowid)
        populate_tree(name)

    # Visa första fliken via droplisten
    tab_select.set(tab_names[0])
    show_tab(tab_names[0])

# ----------------------------------------------------------------
# Deal-type change (DB lists only)
# ----------------------------------------------------------------
def on_deal_type_change():
    if (deal_type_var.get() or "") == "Fixed income":
        # show FI frame and raise window height
        fixed_income_frame.pack_configure(pady=(6,0), fill="x", expand=True)
        fixed_income_frame.pack(before=mid_row)
        root.geometry(f"{px(1000)}x{px(600)}")
        instrument_option.set("(Laddas från DB)")
        instrument_info_container.grid_forget()
        # DB lists:
        portfolio_option.configure(values=fetch_portfolios())
        cp_list = fetch_fi_counterparties()
        counterparty_option.configure(values=cp_list)
        if cp_list and counterparty_option.get() not in cp_list:
            counterparty_option.set(cp_list[0])
    else:
        # hide FI frame
        fixed_income_frame.pack_forget()
        root.geometry(f"{px(1000)}x{px(500)}")
        instrument_option.set("(Laddas från DB)")
        instrument_info_container.grid_forget()
        # restore DB lists
        portfolio_option.configure(values=fetch_portfolios())
        update_counterparty_options()
    update_summary_label()

rb_loan.configure(command=on_deal_type_change)
rb_deposit.configure(command=on_deal_type_change)
rb_fixed.configure(command=on_deal_type_change)

# ----------------------------------------------------------------
# FI pricing refresh
# ----------------------------------------------------------------
def refresh_fixed_income():
    global price, accrued, gross_price, face_value, FI_VALID
    try:
        if (deal_type_var.get() or "") != "Fixed income":
            return
        sel = instrument_option.get()
        if not sel or sel == "(Laddas från DB)":
            fi_price_label.configure(text="Clean Price: –")
            return

        info = fetch_instrument_info(sel)
        coup_rate = float(str(info.get("Coupon Rate", "0")).replace(",", "."))
        mat_date = parse_flexible_date(info.get("Maturity Date", "") or "")
        freq_text = info.get("Coupon frequency", "") or ""
        basis_text= info.get("Daycount basis", "A/360") or "A/360"
        freq_map = {"Annually":1,"Semi-Annually":2,"Quarterly":4,"Monthly":12}
        freq = freq_map.get(freq_text, 1)

        amount_val = parse_amount_flex(amount_entry.get() or "")
        yld_pct = float((interest_entry.get() or "0").replace(",", "."))

        td = parse_trade_date()
        v_gui = parse_flexible_date(value_date.get() or "") or following(td)
        settlement = following(v_gui)

        if not mat_date:
            mat_date = parse_flexible_date(maturity_date.get() or "") or following(settlement)
        if not mat_date or settlement >= mat_date or freq <= 0:
            fi_price_label.configure(text="Clean Price: –")
            return

        price = excel_price_equivalent(
            settlement=settlement, maturity=mat_date, coupon_rate_pct=coup_rate,
            yield_pct=yld_pct, freq=freq, basis=basis_text
        )
        lastC = _prev_coupon_date(mat_date, freq, settlement)
        nextC = _next_coupon_date(mat_date, freq, settlement)
        E = _daycount(basis_text, lastC, nextC)
        A = _daycount(basis_text, lastC, settlement)
        C = 100.0 * (coup_rate/100.0) / freq
        accrued = C * (A/float(E)) if E > 0 else 0.0
        gross_price = price + accrued
        face_value = (price * amount_val / 100.0) + (accrued * amount_val / 100.0)
        FI_VALID = True

        fi_price_label.configure(
            text=f"Clean price: {price:.6f} | Gross Price: {gross_price:,.8f} | Face Value: {face_value:,.2f}".replace(",", " ")
        )
    except Exception as e:
        print("[Fixed Income] refresh error:", e)
        FI_VALID = False
        price = accrued = gross_price = 0.0

# ----------------------------------------------------------------
# Counterparty options (DB only)
# ----------------------------------------------------------------
def update_counterparty_options():
    if (deal_type_var.get() or "").strip() == "Fixed income":
        cp_list = fetch_fi_counterparties()
        counterparty_option.configure(values=cp_list)
        if cp_list and counterparty_option.get() not in cp_list:
            counterparty_option.set(cp_list[0])
        return
    br = branch_var.get()
    allowed = allowed_counterparties(br)
    counterparty_option.configure(values=allowed)
    if allowed and counterparty_option.get() not in allowed:
        counterparty_option.set(allowed[0])

def on_counterparty_change(*_):
    cp = (counterparty_option.get() or '').strip()
    if cp.upper() == 'HOG POLEN':
        branch_var.set('11')
    try:
        update_counterparty_options()
    except Exception:
        pass
    try:
        target_cur = (get_currency_for_counterparty(cp) or 'SEK')
        current_cur = (deal_currency.get() or '').strip()
        if current_cur != target_cur:
            deal_currency.set(target_cur)
            _on_deal_currency_change(target_cur)
    except Exception:
        pass
    try:
        update_summary_label()
    except Exception:
        pass

counterparty_option.configure(command=on_counterparty_change)

# ----------------------------------------------------------------
# Cashflow tab (unchanged layout; DB-backed values used)
# ----------------------------------------------------------------
tab_names = ["Calculation","Amortisation","Conventions","Interpol. & Rate Adj.","Instruments","Cash-flows"]
tabs_bar = ctk.CTkFrame(form_frame); tabs_bar.pack(fill="x", pady=(8,0))
for i in range(len(tab_names)): tabs_bar.grid_columnconfigure(i, weight=1)
tab_container = ctk.CTkFrame(form_frame); tab_container.pack(pady=(6,0), fill="both", expand=True)
tab_container.grid_rowconfigure(0, weight=1)
tab_container.grid_columnconfigure(0, weight=1)
tabs = {name: ctk.CTkFrame(tab_container) for name in tab_names}

calc_tab = tabs["Calculation"]
calc_tab.grid_rowconfigure(0, weight=1)
calc_tab.grid_columnconfigure(0, weight=1)
ctk.CTkLabel(calc_tab, text="Calculation Content", font=("Arial", 12)).grid(row=0, column=0, padx=10, pady=10)

# Cash-flows tab & helpers (same as before)
cash_tab = tabs.get("Cash-flows")
if cash_tab is not None:
    cash_tab.grid_rowconfigure(0, weight=0)
    cash_tab.grid_rowconfigure(1, weight=1)
    cash_tab.grid_columnconfigure(0, weight=1)

    def _dc_label(dc: str) -> str:
        return {"A/360": "ACT/360", "A/365": "ACT/365", "30/360": "30/360"}.get((dc or "").strip(), "ACT/360")

    cashflow_header_label = ctk.CTkLabel(
        cash_tab,
        text=f"Cashflow schedule ({_dc_label(daycount_var.get())}, Following)",
        font=("Arial", 12)
    )
    cashflow_header_label.grid(row=0, column=0, sticky="w", padx=8, pady=(2,0))

    _cf_cols = ("start","coupon","end","nominal","days","rate","interest","amort","total")
    _cf_headers = {
        "start":"Startdatum","coupon":"Ränteförfallodatum","end":"Slutdatum","nominal":"Nominal",
        "days":"Dagar","rate":"Ränta (%)","interest":"Ränta","amort":"Amort","total":"Total betalning",
    }
    _cf_tree = ttk.Treeview(cash_tab, columns=_cf_cols, show="headings", height=14)
    for c in _cf_cols:
        _cf_tree.heading(c, text=_cf_headers[c])
        _cf_tree.column("start",   width=70, anchor="center")
        _cf_tree.column("coupon",  width=70, anchor="center")
        _cf_tree.column("end",     width=70, anchor="center")
        _cf_tree.column("nominal", width=70, anchor="center")
        _cf_tree.column("days",    width=40, anchor="center")
        _cf_tree.column("rate",    width=50, anchor="center")
        _cf_tree.column("interest",width=90, anchor="e")
        _cf_tree.column("amort",   width=90, anchor="e")
        _cf_tree.column("total",   width=90, anchor="e")
    _cf_vsb = ttk.Scrollbar(cash_tab, orient="vertical", command=_cf_tree.yview)
    _cf_tree.configure(yscrollcommand=_cf_vsb.set)
    _cf_tree.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)
    _cf_vsb.grid(row=1, column=1, sticky="ns", pady=2)

    row_font = tkfont.Font(family="Segoe UI", size=sp(12))
    head_font= tkfont.Font(family="Segoe UI", size=sp(12), weight="bold")
    style_cf = ttk.Style()
    style_cf.configure("Cash.Treeview", font=row_font, rowheight=px(20))
    style_cf.configure("Cash.Treeview.Heading", font=head_font)
    _cf_tree.configure(style="Cash.Treeview")

    def _fmt_money(x: float) -> str:
        return f"{x:,.2f}".replace(",", " ")

    def _months_from_frequency(freq: str) -> int:
        m = {"At Maturity":0,"Annually":12,"Semi-Annually":6,"Quarterly":3,"Monthly":1}
        return m.get((freq or '').strip(), 0)

    def _day_count_30360_us(start_d: date, end_d: date) -> int:
        d1 = start_d.day; d2 = end_d.day
        m1 = start_d.month; m2 = end_d.month
        y1 = start_d.year;  y2 = end_d.year
        if d1 == 31: d1 = 30
        if d2 == 31 and d1 in (30,31): d2 = 30
        return 360*(y2-y1) + 30*(m2-m1) + (d2-d1)

    def _days_and_denom(start_d: date, end_adj: date, conv: str) -> tuple[int,int]:
        c = (conv or "").strip().upper()
        if c == "A/365":
            return (end_adj - start_d).days, 365
        if c == "30/360":
            return _day_count_30360_us(start_d, end_adj), 360
        return (end_adj - start_d).days, 360

    def compute_cashflow_rows():
        td = parse_trade_date()
        v  = parse_flexible_date(value_date.get() or '') or following(td)
        v  = following(v)

        # Fixed Income schedule
        if (deal_type_var.get() or "").strip() == "Fixed income":
            if not FI_VALID:
                return []
            amount_val   = parse_amount_flex(amount_entry.get() or "")
            sign_init    = +1 if sellbuy_var.get() else -1
            sign_coupon  = -sign_init
            sign_amort   = -sign_init

            rows = []
            rows.append((fmt(v), fmt(v), fmt(v),
                         _fmt_money(amount_val), "0", "",
                         _fmt_money(0.0), _fmt_money(0.0), _fmt_money(sign_init * face_value)))

            sel  = instrument_option.get()
            info = fetch_instrument_info(sel)
            coup_rate = float(str(info.get("Coupon Rate","0")).replace(",", "."))
            freq_text = info.get("Coupon frequency","")
            freq = {"Annually":1,"Semi-Annually":2,"Quarterly":4,"Monthly":12}.get(freq_text, 1)
            months_step = {1:12,2:6,4:3,12:1}.get(freq, 6)
            unmodified = (info.get("Date Adjustment") or "").lower() == "unmodified"
            mty = parse_flexible_date(info.get("Maturity Date","") or "") or following(v)
            coupon_amount = (coup_rate/100.0/freq) * amount_val

            def _add_fi_row(start_d: date, end_unadj: date, is_last: bool):
                end_adj = end_unadj if unmodified else following(end_unadj)
                days    = _day_count_30360_us(start_d, end_adj)
                interest= coupon_amount
                amort   = amount_val if is_last else 0.0
                total   = (sign_coupon*interest) + (sign_amort*amort)
                rows.append((
                    fmt(start_d), fmt(end_adj), fmt(end_unadj),
                    _fmt_money(amount_val), str(days), f"{coup_rate:.4f}",
                    _fmt_money(sign_coupon*interest), _fmt_money(sign_amort*amort), _fmt_money(total)
                ))

            start_date = _prev_coupon_date(mty, freq, v)
            cur_start  = start_date
            cur_coupon = _next_coupon_date(mty, freq, v)
            while cur_coupon <= mty:
                _add_fi_row(cur_start, cur_coupon, cur_coupon == mty)
                cur_start  = cur_coupon
                cur_coupon = _add_months_unadjusted(cur_coupon, months_step)
            return rows

        # Loan/Deposit schedule
        nominal = parse_amount_flex(amount_entry.get())
        freq    = frequency.get()
        deal_is_loan = (deal_type_var.get() or "").strip().lower().startswith("l")
        sign_interest= +1 if deal_is_loan else -1
        sign_amort   = +1 if deal_is_loan else -1
        sign_init    = -1 if deal_is_loan else +1
        try:
            rate_pct = float((interest_entry.get() or '0').strip().replace(',', '.'))
        except ValueError:
            rate_pct = 0.0
        mty = parse_flexible_date(maturity_date.get() or '') or following(v)

        if (freq or "").strip() == "Discounted":
            dc = daycount_var.get()
            days, denom = _days_and_denom(v, mty, dc)
            r = rate_pct/100.0
            if rate_mode_var.get():
                if denom > 0 and (denom - (days * r)) != 0:
                    r = (denom * r) / (denom - (days * r))
            pv = nominal / (1.0 + (r * (days / float(denom)) if denom else 0.0))
            rows = []
            rows.append((fmt(v), fmt(v), fmt(v),
                         _fmt_money(nominal), "0", f"{r * 100:.4f}",
                         _fmt_money(0.0), _fmt_money(0.0), _fmt_money(sign_init * pv)))
            rows.append((fmt(v), fmt(mty), fmt(mty),
                         _fmt_money(nominal), str(days), f"{r * 100:.4f}",
                         _fmt_money(0.0), _fmt_money(sign_amort * nominal), _fmt_money(sign_amort * nominal)))
            return rows

        mstep = _months_from_frequency(freq)
        rows = []
        rows.append((fmt(v), fmt(v), fmt(v),
                     _fmt_money(nominal), "0", "",
                     _fmt_money(0.0), _fmt_money(0.0), _fmt_money(sign_init * nominal)))
        cur_start = v

        def _add_row(start_d: date, end_unadj: date, is_last: bool):
            end_adj = following(end_unadj)
            dc = daycount_var.get()
            days, denom = _days_and_denom(start_d, end_adj, dc)
            interest_raw = nominal * (rate_pct/100.0) * (days / float(denom))
            amort_raw    = nominal if is_last else 0.0
            interest     = sign_interest * interest_raw
            amort        = sign_amort * amort_raw
            total        = interest + amort
            rows.append((
                fmt(start_d), fmt(end_adj), fmt(end_unadj),
                _fmt_money(nominal), str(days), f"{rate_pct:.4f}",
                _fmt_money(interest), _fmt_money(amort), _fmt_money(total)
            ))

        if mstep == 0:
            _add_row(cur_start, mty, True)
        else:
            while True:
                next_unadj = add_months(cur_start, mstep)
                if next_unadj >= mty:
                    _add_row(cur_start, mty, True)
                    break
                else:
                    _add_row(cur_start, next_unadj, False)
                    cur_start = following(next_unadj)
        return rows

    def refresh_cashflow():
        try:
            if (frequency.get() or "").strip() == "Discounted":
                rate_mode_switch.grid()
            else:
                rate_mode_switch.grid_remove()
            dc = daycount_var.get()
            cashflow_header_label.configure(text=f"Cashflow schedule ({_dc_label(dc)}, Following)")
            for iid in _cf_tree.get_children():
                _cf_tree.delete(iid)
            for row in compute_cashflow_rows():
                _cf_tree.insert('', 'end', values=row)
        except Exception as e:
            print('[Cashflow] refresh error:', e)

# ----------------------------------------------------------------
# Tabs bar controls
# ----------------------------------------------------------------
INACTIVE_FG    = "#A7A7A7"
INACTIVE_HOVER = "#868686"
state_tabs = {"active": None}
buttons_tabs = {}
def update_button_states():
    for name, btn in buttons_tabs.items():
        if state_tabs["active"] == name:
            btn.configure(fg_color=ACTIVE_FG, hover_color=ACTIVE_HOVER, border_width=1)
        else:
            btn.configure(fg_color=INACTIVE_FG, hover_color=INACTIVE_HOVER, border_width=1)

def hide_active_tab():
    if state_tabs["active"]:
        tabs[state_tabs["active"]].grid_forget()
        state_tabs["active"] = None
        update_button_states()
    root.geometry(f"{px(1000)}x{px(600 if (deal_type_var.get() or '') == 'Fixed income' else px(500))}")

def show_tab(name: str):
    if state_tabs["active"] and state_tabs["active"] != name:
        tabs[state_tabs["active"]].grid_forget()
    tabs[name].grid(row=0, column=0, sticky="nsew")
    state_tabs["active"] = name
    update_button_states()
    root.geometry(f"{px(1000)}x{px(870)}")

def on_tab_button(name: str):
    if state_tabs["active"] == name:
        hide_active_tab()
    else:
        show_tab(name)

for col, name in enumerate(tab_names):
    btn = ctk.CTkButton(
        tabs_bar, text=name, command=lambda n=name: on_tab_button(n),
        height=px(26), corner_radius=6, border_width=1,
        fg_color=INACTIVE_FG, hover_color=INACTIVE_HOVER
    )
    btn.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 4), pady=4)
    buttons_tabs[name] = btn

# ----------------------------------------------------------------
# Recalc on trade date edit & commits
# ----------------------------------------------------------------
def _recalc_on_trade_date_edit(event=None):
    if (deal_type_var.get() or "").strip() == "Fixed income":
        sel = instrument_option.get()
        info = fetch_instrument_info(sel)
        td = parse_trade_date()
        try:
            settle_days = int(info.get("Settlement days", 0) or 0)
        except ValueError:
            settle_days = 0
        val_date = shift_business_days(td, settle_days)
        set_entry(value_date, val_date)
        mat_date = parse_flexible_date(info.get("Maturity Date", "") or "")
        if mat_date:
            set_entry(maturity_date, mat_date)
        else:
            set_entry(maturity_date, following(val_date))
        refresh_fixed_income()
        refresh_cashflow()
        return
    if value_expr["text"] or maturity_expr["text"]:
        recompute_from_expressions()
    else:
        fn = last_quick.get("call")
        if callable(fn):
            fn()
        else:
            fill_tn()

def on_trade_date_commit(event=None):
    txt = (trade_date.get() or "").strip()
    d = parse_flexible_date(txt) or date.today()
    set_entry(trade_date, d)
    _recalc_on_trade_date_edit()
    update_summary_label()

trade_date.bind("<FocusOut>", on_trade_date_commit, add="+")
trade_date.bind("<Return>",   on_trade_date_commit, add="+")
trade_date.bind("<KP_Enter>", on_trade_date_commit, add="+")

value_date.bind("<Return>",    on_value_entry_commit, add="+")
value_date.bind("<KP_Enter>",  on_value_entry_commit, add="+")
value_date.bind("<FocusOut>",  on_value_entry_commit, add="+")
maturity_date.bind("<Return>",   on_maturity_entry_commit, add="+")
maturity_date.bind("<KP_Enter>", on_maturity_entry_commit, add="+")
maturity_date.bind("<FocusOut>", on_maturity_entry_commit, add="+")

# ----------------------------------------------------------------
# Currency change (calendar, daycount, ref rate, recompute)
# ----------------------------------------------------------------
def _on_deal_currency_change(cur: str):
    current_cal_code["code"] = CURRENCY_TO_CAL.get(cur, "SE")
    if cur == "GBP": daycount_var.set("A/365")
    else:            daycount_var.set("A/360")
    try:
        target_ref = get_ref_rate_for_currency(cur)
        if target_ref and (reference_rate.get() or "") != target_ref:
            reference_rate.set(target_ref)
    except Exception:
        pass
    if value_expr["text"] or maturity_expr["text"]:
        recompute_from_expressions()
    else:
        fn = last_quick.get("call")
        (fn() if callable(fn) else fill_tn())
    update_summary_label()

deal_currency.configure(command=_on_deal_currency_change)
_on_deal_currency_change(deal_currency.get())  # init

# ----------------------------------------------------------------
# Portfolio change (DB-only lookups)
# ----------------------------------------------------------------
def on_portfolio_change(*_):
    br, _, _ = portfolio_info(portfolio_option.get())
    cp = (counterparty_option.get() or "").strip()
    branch_var.set("11" if cp == "HOG POLEN" else br)
    update_counterparty_options()
    # CP -> currency
    try:
        target_cur = get_currency_for_counterparty(cp.upper())
        if (deal_currency.get() or "").strip() != target_cur:
            deal_currency.set(target_cur)
            _on_deal_currency_change(target_cur)
    except Exception:
        pass
    update_summary_label()

portfolio_option.configure(command=lambda _: on_portfolio_change())

# ----------------------------------------------------------------
# Submit: collect, preview, save to DB
# ----------------------------------------------------------------
def _parse_float_safe(s: str, default: float = 0.0) -> float:
    if not s: return default
    t = s.strip().replace(' ', '')
    if t.count(',') == 1 and t.count('.') == 0:
        t = t.replace(',', '.')
    try: return float(t)
    except Exception: return default

def _fmt_money(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ")

def _collect_trade_inputs() -> dict:
    td = parse_trade_date()
    vd = parse_flexible_date(value_date.get() or '') or following(td)
    md = parse_flexible_date(maturity_date.get() or '') or following(vd)

    portfolio_lng = (portfolio_option.get() or '').strip()
    cp = (counterparty_option.get() or '').strip()
    deal_purpose = (deal_purpose_option.get() or '').strip()
    cur = (deal_currency.get() or '').strip()

    dealtype = (deal_type_var.get() or '').strip()
    rtype   = (rate_type.get() or '').strip()
    ref_rate = (reference_rate.get() or '').strip() if rtype == "Floating" else ""

    spread = _parse_float_safe(spread_entry.get() or "0")
    freq   = (frequency.get() or '').strip()
    dcount = (daycount_var.get() or '').strip()

    amount = parse_amount_flex(amount_entry.get())
    irate  = _parse_float_safe(interest_entry.get())

    instrument_id = instrument_option.get() if deal_type_var.get() == "Fixed income" else ""

    # --- Branch måste beräknas före produktkod/typ ---
    br_from_port, _, _ = portfolio_info(portfolio_lng)
    effective_br = "11" if cp == "HOG POLEN" else br_from_port

    # --- Produktkod/Produkttyp ---
    if dealtype == "Fixed income":
        info = fetch_instrument_info(instrument_id) if instrument_id and instrument_id != "(Laddas från DB)" else {}
        product_code = str(info.get("Product code", "") or "")
        product_type = str(info.get("Product type", "") or "")
    else:
        product_code, product_type = fetch_product(
            effective_br, dealtype, rtype, vd, md, cp, deal_purpose
        )

    return {
        "Branch": effective_br,
        "Portfolio": portfolio_lng,
        "Counterparty": cp,
        "DealPurpose": deal_purpose,
        "Currency": cur,
        "DealType": dealtype,
        "RateType": rtype,
        "ReferenceRate": ref_rate,
        "SpreadPct": spread,
        "Frequency": freq,
        "DayCount": dcount,
        "TradeDate": fmt(td),
        "ValueDate": fmt(following(vd)),
        "MaturityDate": fmt(following(md)),
        "Amount": _fmt_money(amount),
        "Instrument": instrument_id,
        "InterestRatePct": irate,
        "BTB": bool(btb_var.get()),
        "ProductCode": product_code,
        "ProductType": product_type,
    }


def _make_btb_mirror(primary: dict) -> Optional[dict]:
    orig_portf = primary["Portfolio"]
    orig_cp    = primary["Counterparty"]
    # Mirror only if CP exists as a portfolio in DB
    if orig_cp not in fetch_portfolios():
        return None
    br_mirror, _, _ = portfolio_info(orig_cp)
    mirror = primary.copy()
    mirror["Branch"]     = br_mirror
    mirror["Portfolio"]  = orig_cp
    mirror["Counterparty"]= orig_portf
    mirror["DealType"]   = "Deposit" if (primary["DealType"].lower().startswith("l")) else "Loan"
    return mirror

# mock trader id (smartcard not wired here)
_TRADER_NAME = "Okänd"
_TRADER_UPN  = ""

def save_trades_to_db(trades: list[dict]) -> int:
    if not trades:
        return 0
    conn = sqlite3.connect(DB_PATH)
    saved = 0
    try:
        cur = conn.cursor()
        for t in trades:
            cur.execute("""
                INSERT INTO trades (
                    trader_name, trader_upn, branch, portfolio, counterparty, currency,
                    deal_type, rate_type, reference_rate, spread_pct, frequency, day_count,
                    trade_date, value_date, maturity_date, amount, interest_rate_pct, btb,
                    product_code, product_type, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                    _TRADER_NAME, _TRADER_UPN,
                    t.get("Branch"), t.get("Portfolio"), t.get("Counterparty"), t.get("Currency"),
                    t.get("DealType"), t.get("RateType"), t.get("ReferenceRate"), t.get("SpreadPct"),
                    t.get("Frequency"), t.get("DayCount"),
                    t.get("TradeDate"), t.get("ValueDate"), t.get("MaturityDate"),
                    t.get("Amount"), t.get("InterestRatePct"),
                    1 if t.get("BTB") else 0,
                    t.get("ProductCode"), t.get("ProductType"),
                    datetime.now().isoformat(timespec="seconds")
                ))
            saved += 1
        conn.commit()
    except Exception as e:
        print("[DB] save_trades_to_db error:", e)
    finally:
        conn.close()
    return saved

def fetch_trades_today() -> list[tuple]:
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.cursor()
        today_str = date.today().isoformat()

        # Först: försök med SELECT som inkluderar product_code/product_type
        try:
            cur.execute("""
                SELECT trader_name, branch, portfolio, counterparty, product_code, product_type, currency,
                       deal_type, rate_type, reference_rate, spread_pct, frequency, day_count,
                       trade_date, value_date, maturity_date, amount, interest_rate_pct, btb, timestamp
                FROM trades
                WHERE trade_date = ?
                ORDER BY timestamp DESC
            """, (today_str,))
            rows = cur.fetchall()
            return rows or []

        except Exception as ex1:
            # Fallback om kolumnerna inte finns: gör SELECT utan dem och injicera tomfält
            print("[Today] SELECT with product_code/product_type failed, fallback used:", ex1)
            cur.execute("""
                SELECT trader_name, branch, portfolio, counterparty, currency,
                       deal_type, rate_type, reference_rate, spread_pct, frequency, day_count,
                       trade_date, value_date, maturity_date, amount, interest_rate_pct, btb, timestamp
                FROM trades
                WHERE trade_date = ?
                ORDER BY timestamp DESC
            """, (today_str,))
            base_rows = cur.fetchall()
            # Injicera "", "" för product_code, product_type direkt efter counterparty
            fixed_rows = [
                (
                    r[0], r[1], r[2], r[3], "", "",  # counterparty, product_code, product_type
                    r[4], r[5], r[6], r[7], r[8], r[9],
                    r[10], r[11], r[12], r[13], r[14], r[15], r[16], r[17]
                )
                for r in base_rows
            ]
            return fixed_rows or []

    except Exception as ex:
        print("[Today] fetch_trades_today error:", ex)
        return []
    finally:
        conn.close()

def _compute_summary_for_trade(trade: dict) -> dict:
    portflng = (trade.get("Portfolio") or "").strip()
    br_eff = (trade.get("Branch") or "").strip()
    if not br_eff:
        br_from_portfolio, _, _ = portfolio_info(portflng)
        br_eff = br_from_portfolio
    if (trade.get("Counterparty") or "").strip() == "HOG POLEN":
        br_eff = "11"
    try:
        v = date.fromisoformat((trade.get("ValueDate") or "").strip())
    except Exception:
        td = parse_trade_date()
        v = parse_flexible_date(trade.get("ValueDate") or "") or following(td)
    try:
        m = date.fromisoformat((trade.get("MaturityDate") or "").strip())
    except Exception:
        m = parse_flexible_date(trade.get("MaturityDate") or "") or following(v)

    dealtype = (trade.get("DealType") or "").strip()
    rt = (trade.get("RateType") or "").strip()
    _, portf_short, cost_center = portfolio_info_db(br_eff, portflng)
    # Fixed income: läs produktkod/typ från instrumentet (inte från matrisen)
    if dealtype == "Fixed income":
        instr_id = trade.get("Instrument") or (instrument_option.get() if 'instrument_option' in globals() else "")
        info = fetch_instrument_info(instr_id) if instr_id and instr_id != "(Laddas från DB)" else {}
        produktkod = str(info.get("Product code", "") or "")
        produkttyp = str(info.get("Product type", "") or "")
    else:
        produktkod, produkttyp = fetch_product(
            br_eff, dealtype, rt, v, m, trade.get("Counterparty", ""), trade.get("DealPurpose", "")
        )

    return {
        "Br": br_eff or "–",
        "Portf short": portf_short or "–",
        "Cost center": cost_center or "–",
        "Produktkod": produktkod or "–",
        "Produkttyp": produkttyp or "–",
    }

def _trades_to_csv(trades: list[dict], summaries: list[dict]) -> str:
    cols = [
        "Branch","Portfolio","Portf short","Cost center","Counterparty",
        "Produktkod","Produkttyp",
        "Currency","DealType","RateType","ReferenceRate","SpreadPct",
        "Frequency","DayCount",
        "TradeDate","ValueDate","MaturityDate",
        "Amount","InterestRatePct","BTB"
    ]
    rows = [";".join(cols)]
    def _fmt_csv(v):
        v = "" if v is None else str(v)
        if ("," in v) or ('"' in v):
            v = '"' + v.replace('"','""') + '"'
        return v
    for i, t in enumerate(trades):
        s = summaries[i] if i < len(summaries) else {}
        data = {
            "Branch": s.get("Br", t.get("Branch","")),
            "Portfolio": t.get("Portfolio",""),
            "Portf short": s.get("Portf short",""),
            "Cost center": s.get("Cost center",""),
            "Counterparty": t.get("Counterparty",""),
            "Produktkod": s.get("Produktkod",""),
            "Produkttyp": s.get("Produkttyp",""),
            "Currency": t.get("Currency",""),
            "DealType": t.get("DealType",""),
            "RateType": t.get("RateType",""),
            "ReferenceRate": t.get("ReferenceRate",""),
            "SpreadPct": t.get("SpreadPct",""),
            "Frequency": t.get("Frequency",""),
            "DayCount": t.get("DayCount",""),
            "TradeDate": t.get("TradeDate",""),
            "ValueDate": t.get("ValueDate",""),
            "MaturityDate": t.get("MaturityDate",""),
            "Amount": t.get("Amount",""),
            "InterestRatePct": t.get("InterestRatePct",""),
            "BTB": "Yes" if t.get("BTB") else ""
        }
        rows.append(";".join(_fmt_csv(data[c]) for c in cols))
    return "\n".join(rows)

def _show_trades_preview(trades: list[dict], summaries: list[dict]):
    top = ctk.CTkToplevel(root)
    top.title("Submit preview")
    top.geometry(f"{px(1700)}x{px(400)}")
    bring_over_top_once(top, root_window=root, drop_after_ms=200)

    table_frame = ctk.CTkFrame(top)
    table_frame.pack(fill="both", expand=True, padx=10, pady=(10,10))

    cols = (
        "Branch","Portfolio","PortfShort","CostCenter","Counterparty",
        "Produktkod","Produkttyp",
        "Currency","DealType","RateType","ReferenceRate","SpreadPct",
        "Frequency","DayCount",
        "TradeDate","ValueDate","MaturityDate",
        "Amount","InterestRatePct","BTB"
    )
    headers = {
        "Branch":"Branch","Portfolio":"Portfolio","PortfShort":"Portf short",
        "CostCenter":"Cost center","Counterparty":"Counterparty",
        "Produktkod":"Produktkod","Produkttyp":"Produkttyp",
        "Currency":"Currency","DealType":"Deal Type","RateType":"Rate Type",
        "ReferenceRate":"Reference Rate","SpreadPct":"Spread (%)",
        "Frequency":"Frequency","DayCount":"Day Count",
        "TradeDate":"Trade Date","ValueDate":"Value Date","MaturityDate":"Maturity Date",
        "Amount":"Amount","InterestRatePct":"Interest Rate (%)","BTB":"BTB"
    }
    tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=12)
    preview_row_font  = tkfont.Font(family="Segoe UI", size=sp(12))
    preview_head_font = tkfont.Font(family="Segoe UI", size=sp(12), weight="bold")
    style = ttk.Style()
    style.configure("Preview.Treeview", font=preview_row_font, rowheight=px(20))
    style.configure("Preview.Treeview.Heading", font=preview_head_font)
    tree.configure(style="Preview.Treeview")

    DEFAULT_WIDTHS = {
        "Branch":70, "Portfolio":150, "PortfShort":120, "CostCenter":110, "Counterparty":150,
        "Produktkod":100, "Produkttyp":100,
        "Currency":80, "DealType":90, "RateType":90, "ReferenceRate":120, "SpreadPct":90,
        "Frequency":120, "DayCount":90,
        "TradeDate":100, "ValueDate":100, "MaturityDate":110,
        "Amount":120, "InterestRatePct":130, "BTB":60
    }
    RIGHT_ALIGN = {"Amount","InterestRatePct","SpreadPct"}
    STRETCH = {"Counterparty","Portfolio"}
    for c in cols:
        tree.heading(c, text=headers[c])
        anchor = "e" if c in RIGHT_ALIGN else "center"
        tree.column(c, width=px(DEFAULT_WIDTHS.get(c, 90)), minwidth=px(60), stretch=(c in STRETCH), anchor=anchor)

    vsb = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    table_frame.grid_rowconfigure(0, weight=1)
    table_frame.grid_columnconfigure(0, weight=1)

    for i, t in enumerate(trades):
        s = summaries[i] if i < len(summaries) else {}
        row_values = (
            s.get("Br", t.get("Branch","")),
            t.get("Portfolio",""),
            s.get("Portf short",""),
            s.get("Cost center",""),
            t.get("Counterparty",""),
            s.get("Produktkod",""),
            s.get("Produkttyp",""),
            t.get("Currency",""),
            t.get("DealType",""),
            t.get("RateType",""),
            t.get("ReferenceRate",""),
            t.get("SpreadPct",""),
            t.get("Frequency",""),
            t.get("DayCount",""),
            t.get("TradeDate",""),
            t.get("ValueDate",""),
            t.get("MaturityDate",""),
            t.get("Amount",""),
            t.get("InterestRatePct",""),
            "Yes" if t.get("BTB") else ""
        )
        tree.insert("", "end", values=row_values)

    PADDING_PX = px(16)
    MIN_COL_PX = px(60)
    MAX_COL_PX = px(520)
    def _measure(text: str, is_header=False) -> int:
        f = preview_head_font if is_header else preview_row_font
        return f.measure("" if text is None else str(text))
    def _autosize_columns():
        try:
            for c in cols:
                max_w = _measure(headers[c], is_header=True)
                for iid in tree.get_children(""):
                    val = tree.set(iid, c)
                    max_w = max(max_w, _measure(val))
                target = max(MIN_COL_PX, min(max_w + PADDING_PX, MAX_COL_PX))
                tree.column(c, width=target)
        except Exception:
            pass
    tree.update_idletasks()
    top.after(0, _autosize_columns)

    _resize_job = {"id": None}
    def _on_table_resize(_event=None):
        if _resize_job["id"]:
            try: top.after_cancel(_resize_job["id"])
            except Exception: pass
        _resize_job["id"] = top.after(120, _autosize_columns)
    table_frame.bind("<Configure>", _on_table_resize)

    btns = ctk.CTkFrame(top); btns.pack(pady=(4,8))
    def _copy_csv():
        csv_s = _trades_to_csv(trades, summaries)
        try:
            root.clipboard_clear()
            root.clipboard_append(csv_s)
        except Exception:
            pass
    ctk.CTkButton(btns, text="Copy CSV to Clipboard", command=_copy_csv).grid(row=0, column=0, padx=6)
    ctk.CTkButton(btns, text="Close", command=top.destroy).grid(row=0, column=1, padx=6)

# ----------------------------------------------------------------
# Submit button + Today’s trades
# ----------------------------------------------------------------
def on_submit_trade():
    primary = _collect_trade_inputs()
    trades = [primary]
    if primary.get("BTB", False):
        mirror = _make_btb_mirror(primary)
        if mirror is not None:
            trades.append(mirror)
        else:
            print("[BTB] Motparten finns inte som portfölj – spegelaffär hoppades över.")
    summaries = [_compute_summary_for_trade(t) for t in trades]
    _show_trades_preview(trades, summaries)

    saved = save_trades_to_db(trades)
    _text = f"Inloggad trader: {_TRADER_NAME}"
    if _TRADER_UPN: _text += f" • {_TRADER_UPN}"
    _text += f" • {saved} trade(s) saved"
    status_label.configure(text=_text)
    print(f"[DB] {saved} trade(s) sparade i {DB_PATH}")

def show_trades_today_window():
    rows = fetch_trades_today() or []  # defensivt, aldrig None

    top = ctk.CTkToplevel(root)
    top.title("Dagens trades")
    top.geometry(f"{px(1700)}x{px(400)}")
    bring_over_top_once(top, root_window=root, drop_after_ms=200)

    frame = ctk.CTkFrame(top)
    frame.pack(fill="both", expand=True, padx=10, pady=10)

    # --- Treeview-stil: radhöjd; låt tema sköta heading (vi sätter font nedan) ---
    style_today = ttk.Style()
    style_today.configure("Today.Treeview", rowheight=px(20))
    style_today.layout("Today.Treeview", [('Treeview.treearea', {'sticky': 'nswe'})])

    # --- Exakta px-fonts (negativ size = pixlar i Tk) ---
    row_font  = tkfont.Font(family="Segoe UI", size=-12)
    head_font = tkfont.Font(family="Segoe UI", size=-12, weight="bold")  # rubriker

    # Sätt rubrikfont på båda stilarna (klass + vår), så Windows-teman lyder
    style_today.configure("Treeview.Heading",       font=head_font)
    style_today.configure("Today.Treeview.Heading", font=head_font)
    # Extra bälte & hängslen: Tcl-anrop direkt mot ttk::style
    try:
        top.tk.call("ttk::style", "configure", "Treeview.Heading", "-font", head_font)
    except Exception:
        pass

    # --- Kolumner ---
    cols = [
        "Trader","Branch","Portfolio","Counterparty","ProductCode","ProductType","Currency",
        "DealType","RateType","ReferenceRate","SpreadPct","Frequency","DayCount",
        "TradeDate","ValueDate","MaturityDate","Amount","InterestRatePct","BTB","Timestamp"
    ]

    # --- Skapa Treeview (rubriker synliga), applicera vår rad-stil ---
    tree = ttk.Treeview(frame, columns=cols, show="headings", height=14, style="Today.Treeview")

    # Rubriker: behåll temat (fetstil) + vår head_font via stilen ovan
    for c in cols:
        tree.heading(c, text=c)
        anchor = "e" if c in ("Amount","InterestRatePct","SpreadPct") else "center"
        tree.column(c, width=px(120), anchor=anchor)

    # --- RADFONTER via TAGG (överstyr temat radvis) ---
    tree.tag_configure("row12px", font=row_font)
    for r in rows:
        tree.insert("", "end", values=r, tags=("row12px",))

    # Scroll
    vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    frame.grid_rowconfigure(0, weight=1)
    frame.grid_columnconfigure(0, weight=1)

    # --- Autosize (mät radtext med vår radfont; rubrikerna kan vara bold) ---
    PADDING_PX = px(16)
    MIN_COL_PX = px(60)
    MAX_COL_PX = px(520)

    def _measure_row(text: str) -> int:
        return row_font.measure("" if text is None else str(text))

    def _autosize_columns():
        try:
            for c in cols:
                # Starta från rubrikbredd (bold), sedan max med radtext
                heading_width = head_font.measure(c)
                max_w = heading_width
                for iid in tree.get_children(""):
                    val = tree.set(iid, c)
                    max_w = max(max_w, _measure_row(val))
                target = max(MIN_COL_PX, min(max_w + PADDING_PX, MAX_COL_PX))
                tree.column(c, width=target)
        except Exception:
            pass

    tree.update_idletasks()
    top.after(0, _autosize_columns)

btn_container = ctk.CTkFrame(summary_frame)
btn_container.pack(pady=10)
submit_btn = ctk.CTkButton(btn_container, text="Submit Trade", command=on_submit_trade)
submit_btn.grid(row=0, column=0, padx=6)
btn_today = ctk.CTkButton(btn_container, text="Show today's trades", command=show_trades_today_window)
btn_today.grid(row=0, column=1, padx=6)

# ----------------------------------------------------------------
# Instruments tab (with visible fields toggles saved to DB)
# ----------------------------------------------------------------
instruments_tab = tabs["Instruments"]
fields = ["Secid","Issue Date","Mat. Date","Coupon Rate","Fixed/Floater","Currency",
          "Coupon freq.","Daycount basis","Product code","Product type",
          "Settl. days","Spread Rate","EX-div days","Fixing Ref. Rate",
          "Cash amt dec.","Date Adjustment"]

form_frame_instr = ctk.CTkFrame(instruments_tab)
form_frame_instr.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
NUM_FORM_COLS = 3
entries_instr: dict[str, tk.Widget] = {}
visible_fields_vars = {}

global_flags = load_global_field_flags()
for i, f in enumerate(fields):
    row = i // NUM_FORM_COLS
    base_col = (i % NUM_FORM_COLS) * 3
    lbl = ctk.CTkLabel(form_frame_instr, text=f)
    lbl.grid(row=row, column=base_col, padx=(2,1), pady=2, sticky="w")

    if f == "Date Adjustment":
        e = ctk.CTkOptionMenu(form_frame_instr, values=["Modified","Unmodified"])
        e.grid(row=row, column=base_col+1, padx=(1,1), pady=2, sticky="ew")
    else:
        e = ctk.CTkEntry(form_frame_instr, width=90)
        e.grid(row=row, column=base_col+1, padx=(1,1), pady=2, sticky="ew")
    entries_instr[f] = e

    var = tk.BooleanVar(value=global_flags.get(f, True))
    visible_fields_vars[f] = var

    def _on_flag_toggle(field=f, var=var):
        save_global_field_flags({field: bool(var.get())})
        sel = instrument_option.get()
        if sel and sel not in ("", "(Laddas från DB)"):
            info = fetch_instrument_info(sel)
            show_instrument_info(info, columns=NUM_INFO_COLS)

    chk = ctk.CTkCheckBox(form_frame_instr, text="", variable=var, command=_on_flag_toggle)
    chk.grid(row=row, column=base_col+2, padx=(1,2), pady=2, sticky="w")

max_cols = NUM_FORM_COLS * 3
for c in range(max_cols):
    form_frame_instr.grid_columnconfigure(c, weight=1)

form_rows = (len(fields) + NUM_FORM_COLS - 1) // NUM_FORM_COLS
buttons_row = form_rows + 1

def save_instrument():
    GUI_TO_DB = {
        "Secid":"secid",
        "Issue Date":"issue_date",
        "Mat. Date":"maturity_date",
        "Coupon Rate":"coupon_rate",
        "Fixed/Floater":"fixed_floater",
        "Currency":"currency",
        "Coupon freq.":"coupon_frequency",
        "Daycount basis":"daycount_basis",
        "Product code":"product_code",
        "Product type":"product_type",
        "Settl. days":"settlement_days",
        "Spread Rate":"spread_rate",
        "EX-div days":"ex_div_days",
        "Fixing Ref. Rate":"fixing_reference_rate",
        "Cash amt dec.":"cash_amount_decimals",
        "Date Adjustment":"date_adjustment",
    }
    data = {}
    for gui_name, entry in entries_instr.items():
        db_key = GUI_TO_DB.get(gui_name)
        if db_key:
            val = entry.get() if hasattr(entry, "get") else ""
            data[db_key] = (val or "").strip()
    secid = data.get("secid","")
    if not secid:
        print("[ERROR] Secid är tomt – instrumentet sparas inte.")
        return
    try:
        insert_instrument(data)
        print(f"[OK] Instrument '{secid}' sparat i DB.")
        new_list = fetch_instruments()
        instrument_select.configure(values=new_list)
        instrument_select.set(secid)
        instrument_option.configure(values=new_list)
        instrument_option.set(secid)
        on_instrument_select(secid)
    except Exception as e:
        print("[ERROR] Misslyckades att spara instrument:", e)

buttons_frame_instr = ctk.CTkFrame(instruments_tab)
buttons_frame_instr.grid(row=buttons_row, column=0, sticky="ew", padx=6, pady=(4,10))
ctk.CTkButton(buttons_frame_instr, text="Save Instrument", command=save_instrument)\
    .grid(row=0, column=0, padx=4)

instrument_select = ctk.CTkOptionMenu(buttons_frame_instr, values=["(Laddas från DB)"])
instrument_select.grid(row=0, column=1, padx=4)

def on_instrument_select(selected):
    if not selected or selected == "(Laddas från DB)":
        return
    info = fetch_instrument_info(selected)
    if not info:
        print("[INFO] Instrumentet hittades inte i DB.")
        return
    for gui_name, db_name in FIELD_MAP.items():
        entry = entries_instr.get(gui_name)
        if not entry: continue
        value = str(info.get(db_name, "") or "")
        if isinstance(entry, ctk.CTkOptionMenu):
            vals = list(entry.cget("values"))
            if value and value in vals:
                entry.set(value)
            else:
                default_val = "Modified" if "Modified" in vals else (vals[0] if vals else "")
                entry.set(default_val)
        else:
            try:
                entry.delete(0, "end")
                entry.insert(0, value)
            except Exception:
                try:
                    entry.configure(text=value)
                except Exception:
                    pass

instrument_select.configure(command=on_instrument_select)

def clear_form_instr():
    for e in entries_instr.values():
        try:
            e.delete(0, "end")
        except Exception:
            pass

ctk.CTkButton(buttons_frame_instr, text="Clear", command=clear_form_instr).grid(row=0, column=2, padx=4)

# Init instruments dropdowns from DB
bootstrap_global_flags_from_prefs_if_empty()
instrument_option.configure(values=fetch_instruments())
instrument_select.configure(values=fetch_instruments())

# ----------------------------------------------------------------
# Final init
# ----------------------------------------------------------------
update_counterparty_options()
update_summary_label()
root.mainloop()
