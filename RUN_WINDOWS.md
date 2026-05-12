# Windows 11 Installation and Demo Recording Guide

This guide assumes you are using Windows 11 and want to record a video demo.

## 0. What this demo does

You will run everything locally:

```text
LM Studio local LLM:   http://localhost:1234/v1
FastAPI backend:      http://localhost:8000
Streamlit dashboard:  http://localhost:8501
SQLite database file: .\data\demo.db
```

The important demo point:

```text
User question
-> LLM decides / planner decides tools
-> Backend calls portfolio and ETF tools
-> Tool results return to the LLM
-> Dashboard shows final answer + tool calls + raw tool data
```

## 1. Install prerequisites

### 1.1 Install Python

Install Python 3.11 or 3.12 for Windows.

Important: tick **Add Python to PATH** during install.

After install, open PowerShell and check:

```powershell
py --version
py -3 --version
```

### 1.2 Install LM Studio

Install LM Studio, download a chat/instruct model, and start the local server.

Recommended models for this demo:

```text
Qwen2.5-7B-Instruct
Qwen2.5-14B-Instruct, if your machine can run it
Llama-3.1-8B-Instruct
Mistral / Ministral Instruct
```

In LM Studio:

1. Open LM Studio
2. Download / load a model
3. Go to Developer / Local Server
4. Start Server
5. Make sure the base URL is:

```text
http://localhost:1234/v1
```

### 1.3 Optional: Install Docker Desktop

Docker is optional. The easiest way is normal Python scripts. Use Docker only if you want to show Docker Compose.

## 2. Unzip project

Unzip the project to somewhere simple, for example:

```text
C:\Users\YOUR_NAME\Desktop\etf-agent-demo
```

Avoid folders with very long names or special characters.

## 3. Install Python packages

Open PowerShell inside the project folder.

Run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\install_windows.ps1
```

This creates:

```text
.venv\
data\
```

And installs all Python packages.

## 4. Start backend

In the same PowerShell, run:

```powershell
.\scripts\run_backend_windows.ps1
```

Keep this window open.

Backend URLs:

```text
http://localhost:8000/health
http://localhost:8000/docs
```

## 5. Start dashboard

Open a second PowerShell in the project folder.

Run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\run_dashboard_windows.ps1
```

Open:

```text
http://localhost:8501
```

## 6. Seed demo data

In the Streamlit dashboard sidebar, click:

```text
1. Seed / Reset Demo Data
```

This creates:

- demo user
- SPY / QQQ / VOO / TLT holdings
- 30 days of mock ETF prices
- empty agent logs

## 7. Test Swagger API

Open:

```text
http://localhost:8000/docs
```

Click **Authorize** and enter:

```text
demo-token
```

Then test:

```text
GET /portfolio/1/summary
GET /portfolio/1/allocation
GET /portfolio/1/rebalance
GET /etfs/compare?symbols=SPY,QQQ
POST /agent/lmstudio-chat
```

Sample body for `/agent/lmstudio-chat`:

```json
{
  "message": "我個 portfolio 有咩風險？",
  "user_id": 1
}
```

## 8. Best video recording flow

Record in this order:

### Scene 1: Architecture intro

Say:

```text
This is a local-first ETF Portfolio AI Agent. The LLM runs locally with LM Studio, the backend is FastAPI, the database is local SQLite, and the dashboard shows agent tool calls and raw tool results.
```

### Scene 2: Show LM Studio

Show LM Studio local server running at:

```text
http://localhost:1234/v1
```

### Scene 3: Show FastAPI Swagger

Open:

```text
http://localhost:8000/docs
```

Show the routes:

```text
portfolio summary
allocation
rebalance
ETF price/history
agent chat
```

### Scene 4: Show Streamlit dashboard

Open:

```text
http://localhost:8501
```

Click seed data.

Show:

- total value
- P/L
- holdings table
- allocation chart

### Scene 5: Show ETF data

Go to ETF Data tab and choose SPY / QQQ.

Say:

```text
The ETF prices are stored in the local database and exposed as backend APIs.
```

### Scene 6: Show Agent tool calls

Go to AI Agent Chat tab.

Choose:

```text
LM Studio Agent
```

Ask:

```text
我個 portfolio 有咩風險？
```

Show:

- answer
- mode / model
- tool calls
- tool results

Say:

```text
The model does not just chat. It uses backend tools such as calculate_portfolio_summary, calculate_allocation, and suggest_rebalance. The dashboard displays the tool calls and raw tool data so the process is observable.
```

### Scene 7: Show fallback reliability

Switch to:

```text
Local Fallback Agent
```

Ask the same question.

Say:

```text
If the local model does not emit OpenAI-style tool calls reliably, the fallback planner still executes the same backend tools. This makes the demo robust for recording.
```

## 9. Troubleshooting

### PowerShell says running scripts is disabled

Run this in the same PowerShell window:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then run the script again.

### `py` is not recognized

Python is not installed or not added to PATH. Reinstall Python and tick **Add Python to PATH**.

### Dashboard says backend not reachable

Make sure backend is running:

```powershell
.\scripts\run_backend_windows.ps1
```

Then open:

```text
http://localhost:8000/health
```

### LM Studio not connected

Check:

1. LM Studio is open
2. A model is loaded
3. Local Server is started
4. Server uses port 1234
5. Browser can open:

```text
http://localhost:1234/v1/models
```

### LM Studio Agent returns no function calls

Use the built-in fallback:

```text
AI Agent Chat -> Local Fallback Agent
```

Or use a model with better tool calling support, such as Qwen2.5 Instruct or Llama 3.1 Instruct.

### Database looks wrong

Click:

```text
Seed / Reset Demo Data
```

Or delete:

```text
.\data\demo.db
```

Then seed again.
