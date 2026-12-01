"""Unit and integration tests for FinPulse AI Smart Expense Tracker."""

from __future__ import annotations

import http.cookiejar
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from analytics import answer_chatbot_query, auto_categorize, clean_and_prepare_csv, compute_insights
from app import create_handler
from database import CURRENCIES, Database, convert_currency


class TestFinPulseApp(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_finpulse.db")
        self.db = Database(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_auto_categorize_all_categories(self) -> None:
        self.assertEqual(auto_categorize("Starbucks Iced Latte")[0], "Food")
        self.assertEqual(auto_categorize("Uber Ride to Campus")[0], "Travel")
        self.assertEqual(auto_categorize("Data Science Textbook")[0], "College")
        self.assertEqual(auto_categorize("Amazon USB-C Cable")[0], "Shopping")
        self.assertEqual(auto_categorize("Pharmacy Vitamins & Clinic")[0], "Healthcare")
        self.assertEqual(auto_categorize("Electricity & WiFi Bill")[0], "Bills")
        self.assertEqual(auto_categorize("Cinema Movie Ticket")[0], "Entertainment")

    def test_csv_cleaning_pipeline(self) -> None:
        messy_csv = (
            "Date,Description,Category,Amount,Payment\n"
            "2026-11-01,Starbucks Coffee,,$5.75,Card\n"
            "02/11/2026,Uber Ride,Travel,14.50,UPI\n"
            "2026-11-01,Starbucks Coffee,,$5.75,Card\n"
            "2026-11-03,Invalid Row,Food,-10.00,Cash\n"
            "2026-11-04,,Others,12.00,Cash\n"
        )
        cleaned, report = clean_and_prepare_csv(messy_csv)
        self.assertEqual(report["total_rows"], 5)
        self.assertEqual(report["imported_rows"], 2)
        self.assertEqual(report["duplicates_skipped"], 1)
        self.assertEqual(report["invalid_rows_dropped"], 2)
        self.assertEqual(report["auto_categorized_rows"], 1)

    def test_ten_currencies_and_conversion(self) -> None:
        self.assertEqual(len(CURRENCIES), 10)
        for code in ("INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD", "AED", "CHF"):
            self.assertIn(code, CURRENCIES)
        usd_amt = convert_currency(1000.0, "INR", "USD")
        self.assertGreater(usd_amt, 0)
        roundtrip = convert_currency(usd_amt, "USD", "INR")
        self.assertAlmostEqual(roundtrip, 1000.0, delta=5.0)

    def test_insights_stacked_chatbot_and_goals(self) -> None:
        user = self.db.ensure_demo_user()
        uid = int(user["id"])
        expenses = self.db.list_expenses(uid)
        budgets = self.db.get_budgets(uid)
        goals = self.db.list_goals(uid)
        insights = compute_insights(expenses, budgets, goals=goals, selected_month="All")

        self.assertGreater(insights["kpis"]["total_spend"], 0)
        self.assertGreater(insights["kpis"]["next_month_prediction"], 0)
        self.assertTrue(len(insights["monthly_category_stacked"]) >= 2)
        self.assertTrue(len(insights["anomalies"]) >= 1)
        self.assertTrue(len(insights["notifications"]) >= 1)

        reply = answer_chatbot_query("What is my remaining budget?", insights, goals)
        self.assertIn("remaining balance", reply.lower())

    def test_full_http_auth_crud_goals_chat_and_pdf(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(self.db))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

            def req(path: str, method: str = "GET", payload=None):
                data = json.dumps(payload).encode("utf-8") if payload is not None else None
                r = urllib.request.Request(
                    f"{base}{path}",
                    data=data,
                    headers={"Content-Type": "application/json"},
                    method=method,
                )
                return opener.open(r)

            # Register user
            with req(
                "/api/auth/register",
                "POST",
                {"name": "Test User", "email": "test@finpulse.ai", "password": "secret123"},
            ) as resp:
                self.assertEqual(resp.status, 201)

            # Create expense
            with req(
                "/api/expenses",
                "POST",
                {"date": "2026-12-01", "title": "Campus Clinic", "category": "Auto", "amount": 22.5},
            ) as resp:
                self.assertEqual(resp.status, 201)
                created = json.loads(resp.read().decode())["expense"]
                self.assertEqual(created["category"], "Healthcare")

            # Edit expense
            with req(
                f"/api/expenses/{created['id']}",
                "PUT",
                {
                    "date": "2026-12-01",
                    "title": "Campus Clinic Updated",
                    "category": "Healthcare",
                    "amount": 25.0,
                    "payment_method": "Card",
                    "notes": "Checkup",
                },
            ) as resp:
                self.assertEqual(resp.status, 200)
                updated = json.loads(resp.read().decode())["expense"]
                self.assertEqual(updated["amount"], 25.0)

            # Create & contribute to savings goal
            with req("/api/goals", "POST", {"name": "Laptop", "target_amount": 500}) as resp:
                goal = json.loads(resp.read().decode())["goal"]
            with req(f"/api/goals/{goal['id']}/contribute", "POST", {"amount": 50}) as resp:
                goal2 = json.loads(resp.read().decode())["goal"]
                self.assertEqual(goal2["current_amount"], 50.0)

            # Chatbot
            with req("/api/chat", "POST", {"question": "How much did I spend on Healthcare?"}) as resp:
                reply = json.loads(resp.read().decode())["reply"]
                self.assertIn("Healthcare", reply)

            # Switch user preference to USD and verify analytics returns USD
            with req("/api/preferences", "PUT", {"currency": "USD"}) as resp:
                self.assertEqual(json.loads(resp.read().decode())["currency"], "USD")
            with req("/api/analytics") as resp:
                an = json.loads(resp.read().decode())
                self.assertEqual(an["currency"], "USD")

            # PDF Export
            with req("/api/export-pdf") as resp:
                pdf_bytes = resp.read()
                self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
