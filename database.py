"""SQLite database layer with multi-user auth, expenses, budgets, and savings goals."""

from __future__ import annotations

import hashlib
import hmac
import os
import random
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Dict, Iterator, List, Optional

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "expenses.db")

CURRENCIES: Dict[str, Dict[str, Any]] = {
    "INR": {"code": "INR", "name": "Indian Rupee", "symbol": "₹", "locale": "en-IN", "rate_from_inr": 1.0},
    "USD": {"code": "USD", "name": "US Dollar", "symbol": "$", "locale": "en-US", "rate_from_inr": 0.0119},
    "EUR": {"code": "EUR", "name": "Euro", "symbol": "€", "locale": "de-DE", "rate_from_inr": 0.0110},
    "GBP": {"code": "GBP", "name": "British Pound", "symbol": "£", "locale": "en-GB", "rate_from_inr": 0.0094},
    "JPY": {"code": "JPY", "name": "Japanese Yen", "symbol": "¥", "locale": "ja-JP", "rate_from_inr": 1.80},
    "AUD": {"code": "AUD", "name": "Australian Dollar", "symbol": "A$", "locale": "en-AU", "rate_from_inr": 0.0183},
    "CAD": {"code": "CAD", "name": "Canadian Dollar", "symbol": "C$", "locale": "en-CA", "rate_from_inr": 0.0167},
    "SGD": {"code": "SGD", "name": "Singapore Dollar", "symbol": "S$", "locale": "en-SG", "rate_from_inr": 0.0160},
    "AED": {"code": "AED", "name": "UAE Dirham", "symbol": "د.إ", "locale": "en-AE", "rate_from_inr": 0.0437},
    "CHF": {"code": "CHF", "name": "Swiss Franc", "symbol": "CHF ", "locale": "de-CH", "rate_from_inr": 0.0105},
}


def convert_currency(amount: float, from_curr: str = "INR", to_curr: str = "INR") -> float:
    """Converts an amount between any two supported currencies via INR base rate."""
    src = from_curr if from_curr in CURRENCIES else "INR"
    dst = to_curr if to_curr in CURRENCIES else "INR"
    if src == dst:
        return round(float(amount), 2)
    in_inr = float(amount) / CURRENCIES[src]["rate_from_inr"]
    return round(in_inr * CURRENCIES[dst]["rate_from_inr"], 2)


CATEGORIES = [
    "Food",
    "Travel",
    "Shopping",
    "College",
    "Healthcare",
    "Entertainment",
    "Bills",
    "Others",
]

DEFAULT_BUDGETS: Dict[str, float] = {
    "Food": 8000.0,
    "Travel": 4000.0,
    "Shopping": 5000.0,
    "College": 6000.0,
    "Healthcare": 3000.0,
    "Entertainment": 2500.0,
    "Bills": 3500.0,
    "Others": 2000.0,
}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return hmac.compare_digest(actual, expected)


class Database:
    """Manages SQLite persistence for users, sessions, expenses, budgets, and savings goals."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            # Handle seamless upgrade if v1 expenses table lacks user_id
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
            if cols and "user_id" not in cols:
                conn.execute("DROP TABLE IF EXISTS expenses")
                conn.execute("DROP TABLE IF EXISTS budgets")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'INR',
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    amount REAL NOT NULL CHECK(amount > 0),
                    currency TEXT NOT NULL DEFAULT 'INR',
                    payment_method TEXT NOT NULL DEFAULT 'UPI',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            # Migrate existing DBs that lack currency columns
            user_cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            if "currency" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN currency TEXT NOT NULL DEFAULT 'INR'")
            exp_cols = [r["name"] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
            if "currency" not in exp_cols:
                conn.execute("ALTER TABLE expenses ADD COLUMN currency TEXT NOT NULL DEFAULT 'INR'")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS budgets (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    monthly_limit REAL NOT NULL CHECK(monthly_limit >= 0),
                    PRIMARY KEY (user_id, category)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS savings_goals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    target_amount REAL NOT NULL CHECK(target_amount > 0),
                    current_amount REAL NOT NULL DEFAULT 0 CHECK(current_amount >= 0),
                    target_date TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )

    # ---- Auth & Users ----

    def create_user(self, name: str, email: str, password: str) -> Dict[str, Any]:
        clean_name = name.strip()
        clean_email = email.strip().lower()
        if not clean_name:
            raise ValueError("Name is required")
        if "@" not in clean_email or "." not in clean_email:
            raise ValueError("Valid email is required")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")

        pw_hash = hash_password(password)
        with self.connect() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
            if existing:
                raise ValueError("An account with this email already exists")
            cur = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (clean_name, clean_email, pw_hash),
            )
            user_id = int(cur.lastrowid)
            conn.executemany(
                "INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?, ?, ?)",
                [(user_id, cat, limit) for cat, limit in DEFAULT_BUDGETS.items()],
            )
            row = conn.execute("SELECT id, name, email, currency, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row)

    def authenticate_user(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        clean_email = email.strip().lower()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, name, email, currency, password_hash, created_at FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "currency": row["currency"],
            "created_at": row["created_at"],
        }

    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self.connect() as conn:
            conn.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user_id))
        return token

    def get_user_by_session(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.name, u.email, u.currency, u.created_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
        return dict(row) if row else None

    def update_user_currency(self, user_id: int, currency: str) -> str:
        code = currency.strip().upper()
        if code not in CURRENCIES:
            raise ValueError(f"Unsupported currency: {currency}")
        with self.connect() as conn:
            conn.execute("UPDATE users SET currency = ? WHERE id = ?", (code, user_id))
        return code

    def delete_session(self, token: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def ensure_demo_user(self) -> Dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, name, email, currency, created_at FROM users WHERE email = ?",
                ("demo@finpulse.ai",),
            ).fetchone()
        if row:
            user = dict(row)
        else:
            user = self.create_user("Alex Rivera", "demo@finpulse.ai", "demo1234")
        if self.count_expenses(user["id"]) == 0:
            self.clear_and_seed_sample_data(user["id"])
        return user

    # ---- Expenses ----

    def count_expenses(self, user_id: int) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM expenses WHERE user_id = ?", (user_id,)).fetchone()[0])

    def list_expenses(
        self,
        user_id: int,
        category: Optional[str] = None,
        month: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        min_amount: Optional[float] = None,
        max_amount: Optional[float] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        query = (
            "SELECT id, user_id, date, title, category, amount, currency, payment_method, notes, created_at "
            "FROM expenses WHERE user_id = ?"
        )
        params: List[Any] = [user_id]

        if category and category != "All":
            query += " AND category = ?"
            params.append(category)
        if month and month != "All":
            query += " AND substr(date, 1, 7) = ?"
            params.append(month)
        if date_from:
            query += " AND date >= ?"
            params.append(date_from)
        if date_to:
            query += " AND date <= ?"
            params.append(date_to)
        if min_amount is not None:
            query += " AND amount >= ?"
            params.append(float(min_amount))
        if max_amount is not None:
            query += " AND amount <= ?"
            params.append(float(max_amount))
        if search:
            like = f"%{search.strip()}%"
            query += " AND (title LIKE ? OR notes LIKE ? OR category LIKE ?)"
            params.extend([like, like, like])

        query += " ORDER BY date DESC, id DESC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(int(limit))

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def add_expense(
        self,
        user_id: int,
        date_str: str,
        title: str,
        category: str,
        amount: float,
        currency: str = "INR",
        payment_method: str = "UPI",
        notes: str = "",
    ) -> Dict[str, Any]:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Title cannot be empty")
        if amount <= 0:
            raise ValueError("Amount must be greater than 0")
        clean_cat = category if category in CATEGORIES else "Others"
        clean_curr = currency.upper() if currency and currency.upper() in CURRENCIES else "INR"

        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO expenses (user_id, date, title, category, amount, currency, payment_method, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    date_str,
                    clean_title,
                    clean_cat,
                    round(float(amount), 2),
                    clean_curr,
                    payment_method.strip() or "UPI",
                    notes.strip(),
                ),
            )
            row = conn.execute(
                "SELECT id, user_id, date, title, category, amount, currency, payment_method, notes, created_at FROM expenses WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
        return dict(row)

    def update_expense(
        self,
        user_id: int,
        expense_id: int,
        date_str: str,
        title: str,
        category: str,
        amount: float,
        currency: str = "INR",
        payment_method: str = "UPI",
        notes: str = "",
    ) -> Optional[Dict[str, Any]]:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Title cannot be empty")
        if amount <= 0:
            raise ValueError("Amount must be greater than 0")
        clean_cat = category if category in CATEGORIES else "Others"
        clean_curr = currency.upper() if currency and currency.upper() in CURRENCIES else "INR"

        with self.connect() as conn:
            cur = conn.execute(
                """
                UPDATE expenses
                SET date = ?, title = ?, category = ?, amount = ?, currency = ?, payment_method = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    date_str,
                    clean_title,
                    clean_cat,
                    round(float(amount), 2),
                    clean_curr,
                    payment_method.strip() or "UPI",
                    notes.strip(),
                    expense_id,
                    user_id,
                ),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT id, user_id, date, title, category, amount, currency, payment_method, notes, created_at FROM expenses WHERE id = ?",
                (expense_id,),
            ).fetchone()
        return dict(row)

    def bulk_insert_expenses(self, user_id: int, records: List[Dict[str, Any]]) -> int:
        if not records:
            return 0
        payload = [{**r, "user_id": user_id, "currency": r.get("currency", "INR")} for r in records]
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO expenses (user_id, date, title, category, amount, currency, payment_method, notes)
                VALUES (:user_id, :date, :title, :category, :amount, :currency, :payment_method, :notes)
                """,
                payload,
            )
        return len(payload)

    def delete_expense(self, user_id: int, expense_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id))
            return cur.rowcount > 0

    # ---- Budgets ----

    def get_budgets(self, user_id: int) -> Dict[str, float]:
        with self.connect() as conn:
            rows = conn.execute("SELECT category, monthly_limit FROM budgets WHERE user_id = ?", (user_id,)).fetchall()
        budgets = {r["category"]: float(r["monthly_limit"]) for r in rows}
        for cat in CATEGORIES:
            budgets.setdefault(cat, DEFAULT_BUDGETS.get(cat, 100.0))
        return budgets

    def update_budgets(self, user_id: int, updates: Dict[str, float]) -> Dict[str, float]:
        with self.connect() as conn:
            for cat, limit_val in updates.items():
                if cat in CATEGORIES:
                    val = max(0.0, round(float(limit_val), 2))
                    conn.execute(
                        """
                        INSERT INTO budgets (user_id, category, monthly_limit)
                        VALUES (?, ?, ?)
                        ON CONFLICT(user_id, category) DO UPDATE SET monthly_limit = excluded.monthly_limit
                        """,
                        (user_id, cat, val),
                    )
        return self.get_budgets(user_id)

    # ---- Savings Goals ----

    def list_goals(self, user_id: int) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, user_id, name, target_amount, current_amount, target_date, created_at "
                "FROM savings_goals WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def add_goal(
        self,
        user_id: int,
        name: str,
        target_amount: float,
        current_amount: float = 0.0,
        target_date: str = "",
    ) -> Dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Goal name is required")
        if target_amount <= 0:
            raise ValueError("Target amount must be greater than 0")
        if current_amount < 0:
            raise ValueError("Current amount cannot be negative")

        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO savings_goals (user_id, name, target_amount, current_amount, target_date)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, clean_name, round(float(target_amount), 2), round(float(current_amount), 2), target_date.strip()),
            )
            row = conn.execute(
                "SELECT id, user_id, name, target_amount, current_amount, target_date, created_at FROM savings_goals WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
        return dict(row)

    def contribute_goal(self, user_id: int, goal_id: int, delta: float) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT current_amount FROM savings_goals WHERE id = ? AND user_id = ?",
                (goal_id, user_id),
            ).fetchone()
            if not row:
                return None
            new_amt = max(0.0, round(float(row["current_amount"]) + float(delta), 2))
            conn.execute(
                "UPDATE savings_goals SET current_amount = ? WHERE id = ? AND user_id = ?",
                (new_amt, goal_id, user_id),
            )
            updated = conn.execute(
                "SELECT id, user_id, name, target_amount, current_amount, target_date, created_at FROM savings_goals WHERE id = ?",
                (goal_id,),
            ).fetchone()
        return dict(updated)

    def delete_goal(self, user_id: int, goal_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, user_id))
            return cur.rowcount > 0

    # ---- Sample Dataset Seeder ----

    def clear_and_seed_sample_data(self, user_id: int, reference_date: Optional[date] = None) -> int:
        ref = reference_date or date.today()
        rng = random.Random(42)

        templates = {
            "Food": [
                ("Campus Canteen Lunch", 90.0, 180.0, "UPI"),
                ("Starbucks Iced Latte", 220.0, 360.0, "Card"),
                ("Zomato Dinner Order", 240.0, 520.0, "UPI"),
                ("Fresh Mart Groceries", 350.0, 950.0, "Debit Card"),
                ("Evening Chai & Snacks", 40.0, 110.0, "Cash"),
            ],
            "Travel": [
                ("Metro Smart Card Recharge", 200.0, 500.0, "UPI"),
                ("Uber Ride to Campus", 140.0, 340.0, "UPI"),
                ("City Bus Pass", 300.0, 450.0, "UPI"),
                ("Auto Rickshaw Commute", 60.0, 160.0, "Cash"),
            ],
            "College": [
                ("Data Science Textbook", 450.0, 1100.0, "Card"),
                ("Lab Printouts & Binding", 80.0, 220.0, "Cash"),
                ("Coursera / Udemy Course", 499.0, 899.0, "Card"),
                ("Stationery & Notebooks", 120.0, 320.0, "UPI"),
            ],
            "Shopping": [
                ("Amazon Electronics Cable", 249.0, 699.0, "Card"),
                ("Uniqlo Casual Tee", 599.0, 1299.0, "Debit Card"),
                ("Backpack Organizer", 399.0, 899.0, "UPI"),
            ],
            "Healthcare": [
                ("Pharmacy Vitamins & Meds", 180.0, 480.0, "UPI"),
                ("Campus Clinic Checkup", 300.0, 600.0, "Card"),
                ("Dental Hygiene Kit", 150.0, 320.0, "Cash"),
            ],
            "Entertainment": [
                ("Spotify Student Plan", 59.0, 59.0, "UPI"),
                ("Weekend Movie Ticket", 220.0, 450.0, "UPI"),
                ("Bowling with Friends", 350.0, 650.0, "UPI"),
            ],
            "Bills": [
                ("Mobile Data Plan", 299.0, 499.0, "UPI"),
                ("Hostel Wi-Fi & Electricity", 650.0, 1100.0, "UPI"),
                ("Cloud Storage Subscription", 130.0, 199.0, "Card"),
            ],
            "Others": [
                ("Laundry & Dry Cleaning", 120.0, 260.0, "Cash"),
                ("Gift for Friend", 250.0, 600.0, "UPI"),
            ],
        }

        records: List[Dict[str, Any]] = []
        for days_ago in range(89, -1, -1):
            d = ref - timedelta(days=days_ago)
            is_weekend = d.weekday() >= 5
            num_entries = rng.choices([1, 2, 3], weights=[0.35, 0.45, 0.20])[0]
            if is_weekend:
                num_entries += rng.choice([0, 1])

            for idx in range(num_entries):
                if idx == 0:
                    cat = "Food"
                else:
                    cat = rng.choices(
                        CATEGORIES,
                        weights=[0.26, 0.20, 0.14, 0.12, 0.08, 0.09, 0.07, 0.04],
                    )[0]
                title, lo, hi, method = rng.choice(templates[cat])
                amt = round(rng.uniform(lo, hi), 2)
                if is_weekend and cat in ("Food", "Shopping"):
                    amt = round(amt * 1.18, 2)
                records.append(
                    {
                        "user_id": user_id,
                        "date": d.isoformat(),
                        "title": title,
                        "category": cat,
                        "amount": amt,
                        "payment_method": method,
                        "notes": "Sample dataset entry",
                    }
                )

        # Realistic anomaly spikes
        records.append(
            {
                "user_id": user_id,
                "date": ref.isoformat(),
                "title": "Noise-Cancelling Headphones (Sale)",
                "category": "Shopping",
                "amount": 3499.00,
                "payment_method": "Card",
                "notes": "Impulse electronics upgrade",
            }
        )
        records.append(
            {
                "user_id": user_id,
                "date": (ref - timedelta(days=10)).isoformat(),
                "title": "Annual Exam Registration Fee",
                "category": "College",
                "amount": 2800.00,
                "payment_method": "UPI",
                "notes": "Semester certification",
            }
        )

        with self.connect() as conn:
            conn.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
            conn.executemany(
                """
                INSERT INTO expenses (user_id, date, title, category, amount, payment_method, notes)
                VALUES (:user_id, :date, :title, :category, :amount, :payment_method, :notes)
                """,
                records,
            )
            conn.execute("DELETE FROM budgets WHERE user_id = ?", (user_id,))
            conn.executemany(
                "INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?, ?, ?)",
                [(user_id, cat, limit) for cat, limit in DEFAULT_BUDGETS.items()],
            )
            conn.execute("DELETE FROM savings_goals WHERE user_id = ?", (user_id,))
            conn.executemany(
                """
                INSERT INTO savings_goals (user_id, name, target_amount, current_amount, target_date)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (user_id, "Emergency Fund", 25000.0, 10500.0, (ref + timedelta(days=150)).isoformat()),
                    (user_id, "Data Science Laptop", 55000.0, 28000.0, (ref + timedelta(days=90)).isoformat()),
                    (user_id, "Semester Break Trip", 12000.0, 6200.0, (ref + timedelta(days=60)).isoformat()),
                ],
            )
        return len(records)
