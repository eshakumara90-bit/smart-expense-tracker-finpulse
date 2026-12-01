# FinPulse AI — Smart Expense Tracker & Financial Insights Visualizer

A full-stack Python + SQLite + Pandas/NumPy/Matplotlib web application covering **User Authentication, Expense Management, 5 Interactive Charts, Budget Alerts, Savings Goals, ML Predictions, Unusual Spending Detection, AI Chatbot, Voice Expense Entry, and PDF/CSV Financial Reports**.

## Features Included

1. **User Authentication**: Registration, login, logout, salted PBKDF2-HMAC-SHA256 password hashing, HTTP-only session cookies, plus a 1-click Demo Account (`demo@finpulse.ai`).
2. **Expense Management**: Add, **Edit**, Delete, and track daily expenses, plus messy CSV bulk import & cleaning.
3. **8 Expense Categories**: `Food`, `Travel`, `Shopping`, `College`, `Healthcare`, `Entertainment`, `Bills`, `Others` + smart auto-categorizer.
4. **Interactive Dashboard**: Total Budget, Total Expenses, Total Savings, Remaining Balance, and ML Next-Month Prediction.
5. **5 Data Visualizations**:
   - **Line Chart**: Daily spending trends & 7-day moving average
   - **Pie Chart**: Category-wise spending distribution
   - **Doughnut Chart**: Monthly budget utilization
   - **Bar Chart**: Day-of-week expense comparison
   - **Stacked Bar Chart**: Monthly category comparison
6. **Budget Management & Smart Notifications**: Per-category monthly budgets with 80%/100% alerts, unusual spending alerts, and savings goal reminders.
7. **AI Financial Insights & ML**: Personalized saving tips, Linear Regression next-month & EOM predictions (`numpy.polyfit`), and Z-score anomaly detection (`>= 1.9σ`).
8. **Savings Goal Tracker**: Set targets, contribute savings, and monitor progress bars.
9. **AI Chatbot & Voice Expense Entry**: Ask natural questions about your finances and log expenses using browser Voice Recognition.
10. **Monthly PDF & CSV Reports** + **Multi-Filter Search** (date range, category, min/max amount, keyword).

## Run Locally

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:8000` in your browser.

## Run Tests

```bash
python -m unittest discover -s tests -v
```
