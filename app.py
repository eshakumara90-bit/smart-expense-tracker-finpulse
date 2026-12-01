"""HTTP server and REST API for FinPulse Smart Expense Tracker & AI Financial Insights."""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import re
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from analytics import (
    answer_chatbot_query,
    auto_categorize,
    clean_and_prepare_csv,
    compute_insights,
    generate_monthly_pdf,
)
from database import CATEGORIES, CURRENCIES, Database

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
SESSION_COOKIE = "finpulse_session"


def create_handler(db: Database):
    """Factory returning a RequestHandler bound to a specific Database instance."""

    class ExpenseRequestHandler(BaseHTTPRequestHandler):
        server_version = "FinPulse/2.0"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _get_session_token(self) -> Optional[str]:
            raw_cookie = self.headers.get("Cookie", "")
            if not raw_cookie:
                return None
            cookie = SimpleCookie()
            cookie.load(raw_cookie)
            morsel = cookie.get(SESSION_COOKIE)
            return morsel.value if morsel else None

        def _current_user(self) -> Optional[Dict[str, Any]]:
            return db.get_user_by_session(self._get_session_token())

        def _require_user(self) -> Optional[Dict[str, Any]]:
            user = self._current_user()
            if not user:
                self._send_error_json(HTTPStatus.UNAUTHORIZED, "Authentication required")
                return None
            return user

        def _send_json(
            self, status: int, payload: Any, set_cookie: Optional[str] = None, clear_cookie: bool = False
        ) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if set_cookie:
                self.send_header("Set-Cookie", f"{SESSION_COOKIE}={set_cookie}; Path=/; HttpOnly; SameSite=Lax")
            elif clear_cookie:
                self.send_header("Set-Cookie", f"{SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)

        def _send_error_json(self, status: int, message: str) -> None:
            self._send_json(status, {"error": message})

        def _read_body_bytes(self) -> bytes:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return b""
            return self.rfile.read(length)

        def _read_json(self) -> Dict[str, Any]:
            raw = self._read_body_bytes()
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, rel_path: str) -> None:
            safe_rel = os.path.normpath(rel_path).lstrip("\\/")
            if safe_rel in ("", "."):
                safe_rel = "index.html"
            full_path = os.path.abspath(os.path.join(STATIC_DIR, safe_rel))
            if not full_path.startswith(os.path.abspath(STATIC_DIR)) or not os.path.isfile(full_path):
                self._send_error_json(HTTPStatus.NOT_FOUND, "Static file not found")
                return

            mime_type, _ = mimetypes.guess_type(full_path)
            with open(full_path, "rb") as f:
                data = f.read()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/" or not path.startswith("/api/"):
                rel = "index.html" if path == "/" else path.removeprefix("/static/").lstrip("/")
                self._serve_static(rel)
                return

            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "categories": CATEGORIES, "currencies": CURRENCIES})
                return

            if path == "/api/currencies":
                self._send_json(HTTPStatus.OK, {"currencies": CURRENCIES})
                return

            if path == "/api/auth/me":
                user = self._current_user()
                self._send_json(HTTPStatus.OK, {"user": user})
                return

            user = self._require_user()
            if not user:
                return
            uid = int(user["id"])

            if path == "/api/expenses":
                min_amt = qs.get("min_amount", [None])[0]
                max_amt = qs.get("max_amount", [None])[0]
                items = db.list_expenses(
                    user_id=uid,
                    category=qs.get("category", [None])[0],
                    month=qs.get("month", [None])[0],
                    search=qs.get("search", [None])[0],
                    date_from=qs.get("date_from", [None])[0],
                    date_to=qs.get("date_to", [None])[0],
                    min_amount=float(min_amt) if min_amt else None,
                    max_amount=float(max_amt) if max_amt else None,
                )
                self._send_json(HTTPStatus.OK, {"expenses": items, "count": len(items)})
                return

            if path == "/api/analytics":
                month = qs.get("month", [None])[0]
                curr = qs.get("currency", [user.get("currency", "INR")])[0]
                expenses = db.list_expenses(uid)
                budgets = db.get_budgets(uid)
                goals = db.list_goals(uid)
                insights = compute_insights(expenses, budgets, goals=goals, selected_month=month, display_currency=curr)
                self._send_json(HTTPStatus.OK, insights)
                return

            if path == "/api/budgets":
                self._send_json(HTTPStatus.OK, {"budgets": db.get_budgets(uid)})
                return

            if path == "/api/goals":
                self._send_json(HTTPStatus.OK, {"goals": db.list_goals(uid)})
                return

            if path == "/api/export-csv":
                expenses = db.list_expenses(uid)
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(["date", "title", "category", "amount", "currency", "payment_method", "notes"])
                for item in expenses:
                    writer.writerow(
                        [
                            item["date"],
                            item["title"],
                            item["category"],
                            f"{item['amount']:.2f}",
                            item.get("currency", "INR"),
                            item["payment_method"],
                            item["notes"],
                        ]
                    )
                data = buf.getvalue().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="finpulse_expenses.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/api/export-pdf":
                month = qs.get("month", [None])[0]
                curr = qs.get("currency", [user.get("currency", "INR")])[0]
                expenses = db.list_expenses(uid)
                budgets = db.get_budgets(uid)
                goals = db.list_goals(uid)
                insights = compute_insights(expenses, budgets, goals=goals, selected_month=month, display_currency=curr)
                pdf_bytes = generate_monthly_pdf(insights, goals, user["name"])
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", 'attachment; filename="finpulse_financial_report.pdf"')
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self.end_headers()
                self.wfile.write(pdf_bytes)
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                # Public Auth Routes
                if path == "/api/auth/register":
                    body = self._read_json()
                    user = db.create_user(
                        name=str(body.get("name", "")),
                        email=str(body.get("email", "")),
                        password=str(body.get("password", "")),
                    )
                    token = db.create_session(int(user["id"]))
                    self._send_json(HTTPStatus.CREATED, {"user": user}, set_cookie=token)
                    return

                if path == "/api/auth/login":
                    body = self._read_json()
                    user = db.authenticate_user(str(body.get("email", "")), str(body.get("password", "")))
                    if not user:
                        self._send_error_json(HTTPStatus.UNAUTHORIZED, "Invalid email or password")
                        return
                    token = db.create_session(int(user["id"]))
                    self._send_json(HTTPStatus.OK, {"user": user}, set_cookie=token)
                    return

                if path == "/api/auth/demo":
                    user = db.ensure_demo_user()
                    token = db.create_session(int(user["id"]))
                    self._send_json(HTTPStatus.OK, {"user": user}, set_cookie=token)
                    return

                if path == "/api/auth/logout":
                    token = self._get_session_token()
                    if token:
                        db.delete_session(token)
                    self._send_json(HTTPStatus.OK, {"ok": True}, clear_cookie=True)
                    return

                if path == "/api/categorize":
                    body = self._read_json()
                    cat, conf = auto_categorize(str(body.get("title", "")), str(body.get("notes", "")))
                    self._send_json(HTTPStatus.OK, {"category": cat, "confidence": conf})
                    return

                # Protected Routes
                user = self._require_user()
                if not user:
                    return
                uid = int(user["id"])

                if path == "/api/expenses":
                    body = self._read_json()
                    title = str(body.get("title", "")).strip()
                    notes = str(body.get("notes", "")).strip()
                    date_str = str(body.get("date", "")).strip()
                    amount = float(body.get("amount", 0))
                    payment_method = str(body.get("payment_method", "UPI")).strip()
                    category = str(body.get("category", "Auto")).strip()

                    if not date_str:
                        raise ValueError("Date is required")
                    if not category or category == "Auto":
                        category, _ = auto_categorize(title, notes)

                    created = db.add_expense(
                        user_id=uid,
                        date_str=date_str,
                        title=title,
                        category=category,
                        amount=amount,
                        currency=str(body.get("currency", user.get("currency", "INR"))).strip().upper(),
                        payment_method=payment_method,
                        notes=notes,
                    )
                    self._send_json(HTTPStatus.CREATED, {"expense": created})
                    return

                if path == "/api/goals":
                    body = self._read_json()
                    goal = db.add_goal(
                        user_id=uid,
                        name=str(body.get("name", "")),
                        target_amount=float(body.get("target_amount", 0)),
                        current_amount=float(body.get("current_amount", 0) or 0),
                        target_date=str(body.get("target_date", "")),
                    )
                    self._send_json(HTTPStatus.CREATED, {"goal": goal})
                    return

                goal_contrib_match = re.fullmatch(r"/api/goals/(\d+)/contribute", path)
                if goal_contrib_match:
                    body = self._read_json()
                    goal_id = int(goal_contrib_match.group(1))
                    updated = db.contribute_goal(uid, goal_id, float(body.get("amount", 0)))
                    if not updated:
                        self._send_error_json(HTTPStatus.NOT_FOUND, "Goal not found")
                        return
                    self._send_json(HTTPStatus.OK, {"goal": updated})
                    return

                if path == "/api/chat":
                    body = self._read_json()
                    question = str(body.get("question", ""))
                    month = body.get("month")
                    curr = str(body.get("currency", user.get("currency", "INR"))).strip().upper()
                    expenses = db.list_expenses(uid)
                    budgets = db.get_budgets(uid)
                    goals = db.list_goals(uid)
                    insights = compute_insights(expenses, budgets, goals=goals, selected_month=month, display_currency=curr)
                    reply = answer_chatbot_query(question, insights, goals)
                    self._send_json(HTTPStatus.OK, {"reply": reply})
                    return

                if path == "/api/import-csv":
                    content_type = self.headers.get("Content-Type", "")
                    if "application/json" in content_type:
                        body = self._read_json()
                        csv_text = str(body.get("csv", ""))
                    else:
                        csv_text = self._read_body_bytes().decode("utf-8-sig")

                    existing = {
                        (r["date"], r["title"].lower(), round(float(r["amount"]), 2))
                        for r in db.list_expenses(uid)
                    }
                    cleaned, report = clean_and_prepare_csv(csv_text, existing_keys=existing)
                    inserted = db.bulk_insert_expenses(uid, cleaned)
                    report["imported_rows"] = inserted
                    self._send_json(HTTPStatus.OK, {"report": report})
                    return

                if path == "/api/seed":
                    count = db.clear_and_seed_sample_data(uid)
                    self._send_json(HTTPStatus.OK, {"seeded_count": count})
                    return

                self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            user = self._require_user()
            if not user:
                return
            uid = int(user["id"])

            try:
                if parsed.path == "/api/preferences":
                    body = self._read_json()
                    currency = db.update_user_currency(uid, str(body.get("currency", "INR")))
                    self._send_json(HTTPStatus.OK, {"currency": currency})
                    return

                if parsed.path == "/api/budgets":
                    body = self._read_json()
                    updates = body.get("budgets", body)
                    if not isinstance(updates, dict):
                        raise ValueError("Invalid budgets payload")
                    updated = db.update_budgets(uid, updates)
                    self._send_json(HTTPStatus.OK, {"budgets": updated})
                    return

                exp_match = re.fullmatch(r"/api/expenses/(\d+)", parsed.path)
                if exp_match:
                    body = self._read_json()
                    expense_id = int(exp_match.group(1))
                    updated = db.update_expense(
                        user_id=uid,
                        expense_id=expense_id,
                        date_str=str(body.get("date", "")).strip(),
                        title=str(body.get("title", "")).strip(),
                        category=str(body.get("category", "Others")).strip(),
                        amount=float(body.get("amount", 0)),
                        currency=str(body.get("currency", user.get("currency", "INR"))).strip().upper(),
                        payment_method=str(body.get("payment_method", "UPI")).strip(),
                        notes=str(body.get("notes", "")).strip(),
                    )
                    if not updated:
                        self._send_error_json(HTTPStatus.NOT_FOUND, "Expense not found")
                        return
                    self._send_json(HTTPStatus.OK, {"expense": updated})
                    return

                self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {parsed.path}")
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            user = self._require_user()
            if not user:
                return
            uid = int(user["id"])

            exp_match = re.fullmatch(r"/api/expenses/(\d+)", parsed.path)
            if exp_match:
                expense_id = int(exp_match.group(1))
                if db.delete_expense(uid, expense_id):
                    self._send_json(HTTPStatus.OK, {"deleted": True, "id": expense_id})
                else:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Expense not found")
                return

            goal_match = re.fullmatch(r"/api/goals/(\d+)", parsed.path)
            if goal_match:
                goal_id = int(goal_match.group(1))
                if db.delete_goal(uid, goal_id):
                    self._send_json(HTTPStatus.OK, {"deleted": True, "id": goal_id})
                else:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Goal not found")
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {parsed.path}")

    return ExpenseRequestHandler


def run_server(host: str = "127.0.0.1", port: int = 8000, db: Optional[Database] = None) -> None:
    database = db or Database()
    database.ensure_demo_user()

    server = ThreadingHTTPServer((host, port), create_handler(database))
    print(f"FinPulse running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    host_env = os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    port_env = int(os.environ.get("PORT", "8000"))
    run_server(host=host_env, port=port_env)
