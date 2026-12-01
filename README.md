# FinPulse AI — Smart Expense Tracker & Financial Insights Visualizer

![Python](https://img.shields.io/badge/Python-3.13-blue?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![Analytics](https://img.shields.io/badge/Analytics-Pandas%20%7C%20NumPy%20%7C%20Matplotlib-green)
![Currencies](https://img.shields.io/badge/Currencies-10%20Supported-orange)

A full-stack, zero-cost **Smart Expense Tracker & AI-Powered Financial Insights Visualizer** built with Python, SQLite, Pandas, NumPy, Matplotlib, and a responsive HTML5 Canvas frontend. It covers the complete data analyst workflow: **data ingestion, cleaning, aggregation, multi-currency conversion, visualization, ML forecasting, anomaly detection, and AI-driven saving insights**.

---

## Key Features

- **User Authentication**: Registration, login, logout, salted PBKDF2-HMAC-SHA256 password hashing, HTTP-only session cookies, per-user data isolation, and a 1-click **Demo Account** (`demo@finpulse.ai`).
- **Multi-Currency Support (10 Currencies)**:
  - Supports **INR (`₹`)**, **USD (`$`)**, **EUR (`€`)**, **GBP (`£`)**, **JPY (`¥`)**, **AUD (`A$`)**, **CAD (`C$`)**, **SGD (`S$`)**, **AED (`د.إ`)**, and **CHF (`CHF`)**.
  - Switch your display currency anytime or log individual transactions in foreign currencies with automatic conversion across charts, budgets, forecasts, chatbot, and PDF reports.
- **Expense Management & 8 Categories**:
  - Add, **Edit**, Delete, and track expenses across `Food`, `Travel`, `Shopping`, `College`, `Healthcare`, `Entertainment`, `Bills`, and `Others`.
  - **Smart Auto-Categorizer** predicts categories as you type.
  - **Voice Expense Entry** using the browser Web Speech API (e.g., *"Spent 250 rupees on Starbucks coffee"*).
- **CSV Data Cleaning Pipeline**:
  - Upload or paste messy CSV files with flexible headers, currency symbols, and missing categories; automatically cleans, deduplicates, auto-categorizes, and generates an import report.
- **Interactive Dashboard & 5 Data Visualizations**:
  - **KPI Cards**: Total Budget, Total Expenses, Total Savings, Remaining Balance, and ML Next-Month Prediction.
  - **Line Chart**: Daily & monthly spending trends with a 7-day moving average and interactive hover tooltips.
  - **Pie Chart**: Category-wise spending distribution.
  - **Doughnut Chart**: Monthly budget utilization percentage.
  - **Bar Chart**: Day-of-week expense comparison.
  - **Stacked Bar Chart**: Month-over-month category comparison.
- **AI Insights, ML & Smart Alerts**:
  - **Linear Regression Forecasting** (`numpy.polyfit`) for end-of-month and next-month spend prediction.
  - **Z-Score Anomaly Detection** (`>= 1.9σ`) flagging unusual spending spikes.
  - **AI Financial Assistant (Chatbot)** for natural-language Q&A on budgets, categories, forecasts, and savings.
  - **Smart Notifications** for budget thresholds (80% / 100%), spending spikes, and savings goal reminders.
- **Savings Goal Tracker**: Set targets, add contributions, and monitor progress bars.
- **Monthly PDF & CSV Reports** + **Multi-Filter Search** (date range, category, min/max amount, keyword).

---

## Project Structure

```text
├── app.py              # HTTP server & REST API endpoints
├── database.py         # SQLite schema, auth, multi-currency rates, & 90-day seeder
├── analytics.py        # CSV cleaning, ML forecasting, Z-score anomalies, chatbot, & PDF export
├── static/
│   ├── index.html      # Dashboard, auth gate, modals, & workspace UI
│   ├── styles.css      # Responsive dark/light theme styling
│   ├── charts.js       # Zero-dependency high-DPI HTML5 Canvas charts (5 chart types)
│   └── app.js          # Frontend state, API client, voice entry, & live filters
├── tests/
│   └── test_app.py     # Unit & integration tests
├── requirements.txt    # Python dependencies (pandas, numpy, matplotlib)
├── render.yaml         # One-click Render.com Blueprint config
├── Procfile            # Process file for PaaS hosting
└── Dockerfile          # Containerized deployment config
```

---

## Quick Start (Run Locally)

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
2. **Start the server**:
   ```bash
   python app.py
   ```
3. **Open in your browser**:
   Navigate to `http://127.0.0.1:8000` and click **Launch Instant Demo Account** (or register your own account).

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Deployment

This repository includes `render.yaml`, `Procfile`, and `Dockerfile` for instant cloud hosting:
- **Render**: Click **New → Blueprint** on [Render](https://render.com) and connect this repository.
- **Docker**:
  ```bash
  docker build -t finpulse-ai .
  docker run -p 8000:8000 finpulse-ai
  ```
