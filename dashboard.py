from __future__ import annotations

import json
import os

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
HEADERS = {"Authorization": "Bearer demo-token"}

st.set_page_config(page_title="ETF Portfolio AI Agent", layout="wide")
st.title("ETF Portfolio AI Agent Demo")
st.caption("Local-first demo: FastAPI + SQLite + LM Studio + tool calls + Streamlit")


def api_get(path: str, auth: bool = True):
    headers = HEADERS if auth else None
    response = requests.get(f"{API_URL}{path}", headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()


def api_post(path: str, payload=None, auth: bool = True):
    headers = HEADERS if auth else None
    response = requests.post(f"{API_URL}{path}", headers=headers, json=payload, timeout=180)
    response.raise_for_status()
    return response.json()


with st.sidebar:
    st.header("Demo Control")
    st.write("FastAPI URL")
    st.code(API_URL)
    st.write("Auth token")
    st.code("demo-token")

    if st.button("1. Seed / Reset Demo Data", use_container_width=True):
        try:
            result = api_post("/seed", auth=False)
            st.success(result["message"])
        except Exception as exc:
            st.error(f"Seed failed: {exc}")

    st.divider()
    st.subheader("Status")
    try:
        health = api_get("/health", auth=False)
        st.success(f"Backend: {health['status']}")
    except Exception as exc:
        st.error(f"Backend not reachable: {exc}")

    try:
        lm_status = api_get("/lmstudio/status", auth=False)
        if lm_status.get("ok"):
            st.success("LM Studio: connected")
            models = lm_status.get("models", [])
            if models:
                st.caption("Loaded model")
                st.code(lm_status.get("selected_model") or models[0])
        else:
            st.warning("LM Studio: not connected")
            st.caption("Local fallback agent still works without LM Studio.")
    except Exception as exc:
        st.warning(f"LM Studio status failed: {exc}")


tab1, tab2, tab3, tab4 = st.tabs(["Portfolio Dashboard", "ETF Data", "AI Agent Chat", "API / Logs"])


with tab1:
    st.subheader("Portfolio Summary")
    try:
        summary = api_get("/portfolio/1/summary")
        allocation = api_get("/portfolio/1/allocation")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Value", f"${summary['total_value']}")
        c2.metric("Total Cost", f"${summary['total_cost']}")
        c3.metric("P/L", f"${summary['total_pnl']}")
        c4.metric("Return", f"{summary['return_pct']}%")

        st.subheader("Holdings")
        holdings_df = pd.DataFrame(summary["holdings"])
        st.dataframe(holdings_df, use_container_width=True, hide_index=True)

        st.subheader("Allocation")
        allocation_df = pd.DataFrame(allocation)
        st.dataframe(allocation_df, use_container_width=True, hide_index=True)
        st.bar_chart(allocation_df.set_index("symbol")[["allocation_pct"]])
    except Exception as exc:
        st.warning("未有 demo data。請先喺左邊按 Seed / Reset Demo Data。")
        st.exception(exc)


with tab2:
    st.subheader("ETF Price History")
    symbol = st.selectbox("Choose ETF", ["SPY", "QQQ", "VOO", "TLT"])

    try:
        latest = api_get(f"/etfs/{symbol}/price")
        history = api_get(f"/etfs/{symbol}/history")
        df = pd.DataFrame(history)
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")

        st.metric(f"{symbol} Latest Demo Price", f"${latest['close']}")
        st.line_chart(df[["close"]])
        st.dataframe(df.reset_index(), use_container_width=True, hide_index=True)
    except Exception as exc:
        st.warning("請先 seed demo data。")
        st.exception(exc)


with tab3:
    st.subheader("Ask the Agent")
    mode = st.radio(
        "Agent mode",
        ["LM Studio Agent", "Local Fallback Agent"],
        horizontal=True,
        help="LM Studio Agent uses your local model. Local Fallback Agent proves the backend tools work even without an LLM.",
    )
    endpoint = "/agent/lmstudio-chat" if mode == "LM Studio Agent" else "/agent/local-chat"

    examples = [
        "我個 portfolio 有咩風險？",
        "QQQ 同 SPY 邊個近期表現好啲？",
        "SPY 最新價係幾多？",
        "幫我建議一個 rebalance plan，要講原因。",
    ]
    question = st.selectbox("Example questions", examples)
    custom_question = st.text_input("Or type your own question", value=question)

    if st.button("Ask Agent", type="primary", use_container_width=True):
        try:
            result = api_post(endpoint, {"message": custom_question, "user_id": 1})
            st.subheader("Agent Answer")
            st.write(result["answer"])

            c1, c2 = st.columns(2)
            with c1:
                st.subheader("Mode / Model")
                st.code(result.get("mode", "unknown"))
                if result.get("model"):
                    st.code(result["model"])
            with c2:
                st.subheader("Tool Calls")
                st.json(result.get("tool_calls", []))

            st.subheader("Tool Results")
            st.json(result.get("tool_results", {}))
        except requests.HTTPError as exc:
            st.error("Agent call failed.")
            try:
                st.json(exc.response.json())
            except Exception:
                st.exception(exc)
        except Exception as exc:
            st.error("Agent call failed.")
            st.exception(exc)


with tab4:
    st.subheader("Swagger / OpenAPI")
    st.write(f"Open Swagger docs in your browser: {API_URL}/docs")
    st.code(f"{API_URL}/docs")

    st.subheader("Recent Agent Logs")
    if st.button("Refresh Logs"):
        pass
    try:
        logs = api_get("/agent/logs")
        if logs:
            for log in logs:
                with st.expander(f"{log['created_at']} | {log['mode']} | {log['user_message']}"):
                    st.write(log["answer"])
                    st.json(log["tool_calls"])
        else:
            st.info("No logs yet. Ask the agent first.")
    except Exception as exc:
        st.warning("Logs unavailable. Seed data and ask the agent first.")
        st.exception(exc)
