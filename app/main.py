from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openai import OpenAI
from pydantic import BaseModel, Field
from sqlalchemy import Column, Date, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

load_dotenv()

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/demo.db")
LM_STUDIO_BASE_URL = os.getenv("LM_STUDIO_BASE_URL", "http://localhost:1234/v1")
LM_STUDIO_API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
LM_STUDIO_MODEL = os.getenv("LM_STUDIO_MODEL", "")
DEMO_TOKEN = "demo-token"


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    if not database_url.startswith("sqlite"):
        return

    if database_url.startswith("sqlite:////"):
        db_path = "/" + database_url.replace("sqlite:////", "", 1)
    elif database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
    else:
        return

    if db_path and db_path != ":memory:":
        Path(db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_parent_dir(DATABASE_URL)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# -----------------------------------------------------------------------------
# Database models
# -----------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)


class Holding(Base):
    __tablename__ = "holdings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    symbol = Column(String, index=True, nullable=False)
    shares = Column(Float, nullable=False)
    avg_cost = Column(Float, nullable=False)
    asset_class = Column(String, nullable=False)
    sector = Column(String, nullable=False)


class ETFPrice(Base):
    __tablename__ = "etf_prices"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    trade_date = Column(Date, index=True, nullable=False)
    close = Column(Float, nullable=False)


class AgentLog(Base):
    __tablename__ = "agent_logs"

    id = Column(Integer, primary_key=True, index=True)
    mode = Column(String, nullable=False)
    user_message = Column(Text, nullable=False)
    tool_calls = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


# -----------------------------------------------------------------------------
# FastAPI setup
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="ETF Portfolio AI Agent Demo",
    description=(
        "Local-first demo: FastAPI backend, SQLite database, ETF portfolio tools, "
        "LM Studio function calling, Streamlit dashboard, and Docker support."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict[str, Any]:
    if credentials.credentials != DEMO_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid demo token. Use: Bearer demo-token")
    return {"user_id": 1, "username": "demo"}


# -----------------------------------------------------------------------------
# Request / response models
# -----------------------------------------------------------------------------
class ChatRequest(BaseModel):
    message: str = Field(..., examples=["我個 portfolio 有咩風險？"])
    user_id: int = 1


class ChatResponse(BaseModel):
    answer: str
    mode: str
    model: str | None = None
    tool_calls: list[dict[str, Any]]
    tool_results: dict[str, Any]


# -----------------------------------------------------------------------------
# Core database helper functions. These are the backend tools exposed to Agent.
# -----------------------------------------------------------------------------
def latest_price(db: Session, symbol: str) -> ETFPrice:
    row = (
        db.query(ETFPrice)
        .filter(ETFPrice.symbol == symbol.upper())
        .order_by(ETFPrice.trade_date.desc())
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"No price found for {symbol}. Run POST /seed first.")
    return row


def get_etf_price_tool(db: Session, symbol: str) -> dict[str, Any]:
    row = latest_price(db, symbol)
    return {
        "symbol": row.symbol,
        "date": row.trade_date.isoformat(),
        "close": round(row.close, 2),
    }


def get_etf_history_tool(db: Session, symbol: str) -> list[dict[str, Any]]:
    prices = (
        db.query(ETFPrice)
        .filter(ETFPrice.symbol == symbol.upper())
        .order_by(ETFPrice.trade_date.asc())
        .all()
    )
    return [
        {"symbol": p.symbol, "date": p.trade_date.isoformat(), "close": round(p.close, 2)}
        for p in prices
    ]


def get_portfolio_tool(db: Session, user_id: int) -> list[dict[str, Any]]:
    holdings = db.query(Holding).filter(Holding.user_id == user_id).order_by(Holding.symbol.asc()).all()
    if not holdings:
        raise HTTPException(status_code=404, detail="No portfolio found. Run POST /seed first.")
    return [
        {
            "symbol": h.symbol,
            "shares": h.shares,
            "avg_cost": round(h.avg_cost, 2),
            "asset_class": h.asset_class,
            "sector": h.sector,
        }
        for h in holdings
    ]


def calculate_portfolio_summary_tool(db: Session, user_id: int) -> dict[str, Any]:
    holdings = db.query(Holding).filter(Holding.user_id == user_id).all()
    if not holdings:
        raise HTTPException(status_code=404, detail="No portfolio found. Run POST /seed first.")

    rows: list[dict[str, Any]] = []
    total_cost = 0.0
    total_value = 0.0

    for h in holdings:
        price = latest_price(db, h.symbol).close
        cost = h.shares * h.avg_cost
        market_value = h.shares * price
        pnl = market_value - cost
        total_cost += cost
        total_value += market_value

        rows.append(
            {
                "symbol": h.symbol,
                "shares": h.shares,
                "avg_cost": round(h.avg_cost, 2),
                "latest_price": round(price, 2),
                "cost": round(cost, 2),
                "market_value": round(market_value, 2),
                "pnl": round(pnl, 2),
                "return_pct": round((pnl / cost) * 100, 2) if cost else 0,
                "asset_class": h.asset_class,
                "sector": h.sector,
            }
        )

    total_pnl = total_value - total_cost
    return {
        "user_id": user_id,
        "total_cost": round(total_cost, 2),
        "total_value": round(total_value, 2),
        "total_pnl": round(total_pnl, 2),
        "return_pct": round((total_pnl / total_cost) * 100, 2) if total_cost else 0,
        "holdings": rows,
    }


def calculate_allocation_tool(db: Session, user_id: int) -> list[dict[str, Any]]:
    summary = calculate_portfolio_summary_tool(db, user_id)
    total_value = summary["total_value"]
    allocation = []
    for row in summary["holdings"]:
        allocation.append(
            {
                "symbol": row["symbol"],
                "asset_class": row["asset_class"],
                "sector": row["sector"],
                "market_value": row["market_value"],
                "allocation_pct": round((row["market_value"] / total_value) * 100, 2) if total_value else 0,
            }
        )
    return allocation


def compare_etfs_tool(db: Session, symbols: list[str]) -> list[dict[str, Any]]:
    result = []
    for symbol in symbols:
        symbol = symbol.upper().strip()
        prices = (
            db.query(ETFPrice)
            .filter(ETFPrice.symbol == symbol)
            .order_by(ETFPrice.trade_date.asc())
            .all()
        )
        if len(prices) < 2:
            result.append({"symbol": symbol, "error": "Not enough price history"})
            continue
        start = prices[0].close
        end = prices[-1].close
        result.append(
            {
                "symbol": symbol,
                "start_price": round(start, 2),
                "end_price": round(end, 2),
                "period_days": len(prices),
                "period_return_pct": round(((end - start) / start) * 100, 2),
            }
        )
    return result


def suggest_rebalance_tool(db: Session, user_id: int) -> dict[str, Any]:
    allocation = calculate_allocation_tool(db, user_id)
    largest = max(allocation, key=lambda x: x["allocation_pct"])
    equity_pct = sum(x["allocation_pct"] for x in allocation if x["asset_class"] == "equity")
    bond_pct = sum(x["allocation_pct"] for x in allocation if x["asset_class"] == "bond")
    tech_pct = sum(x["allocation_pct"] for x in allocation if x["sector"] == "technology")

    suggestions: list[str] = []
    risk_score = 35

    if largest["allocation_pct"] > 40:
        risk_score += 20
        suggestions.append(
            f"{largest['symbol']} 佔比 {largest['allocation_pct']}%，單一 ETF 偏集中；可考慮降到 30%-35%。"
        )
    if equity_pct > 80:
        risk_score += 20
        suggestions.append(
            f"股票 ETF 佔比 {round(equity_pct, 2)}%，整體偏進取；可考慮加債券 ETF 或現金類資產。"
        )
    if tech_pct > 45:
        risk_score += 15
        suggestions.append(
            f"科技相關佔比約 {round(tech_pct, 2)}%，行業集中度較高；可加入更分散的 broad market ETF。"
        )
    if bond_pct < 15:
        risk_score += 10
        suggestions.append("債券比例偏低；如果目標係降低波動，可以提升 TLT 或其他 bond ETF 佔比。")
    if not suggestions:
        suggestions.append("暫時未見明顯集中風險，配置相對平均。")

    risk_score = min(risk_score, 95)
    risk_level = "低" if risk_score < 45 else "中" if risk_score < 70 else "高"

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "largest_position": largest,
        "equity_pct": round(equity_pct, 2),
        "bond_pct": round(bond_pct, 2),
        "technology_pct": round(tech_pct, 2),
        "suggestions": suggestions,
        "disclaimer": "Demo only. Not financial advice.",
    }


# -----------------------------------------------------------------------------
# Demo data
# -----------------------------------------------------------------------------
@app.post("/seed")
def seed_demo_data(db: Session = Depends(get_db)):
    db.query(AgentLog).delete()
    db.query(ETFPrice).delete()
    db.query(Holding).delete()
    db.query(User).delete()
    db.commit()

    db.add(User(id=1, username="demo", password="demo"))
    db.add_all(
        [
            Holding(user_id=1, symbol="SPY", shares=5, avg_cost=480, asset_class="equity", sector="broad_market"),
            Holding(user_id=1, symbol="QQQ", shares=3, avg_cost=420, asset_class="equity", sector="technology"),
            Holding(user_id=1, symbol="VOO", shares=2, avg_cost=500, asset_class="equity", sector="broad_market"),
            Holding(user_id=1, symbol="TLT", shares=8, avg_cost=92, asset_class="bond", sector="treasury"),
        ]
    )

    base_prices = {"SPY": 500.0, "QQQ": 430.0, "VOO": 502.0, "TLT": 90.0}
    daily_trends = {"SPY": 0.0012, "QQQ": 0.0019, "VOO": 0.0011, "TLT": -0.0002}
    today = date.today()

    for symbol, base in base_prices.items():
        for i in range(30):
            trade_date = today - timedelta(days=29 - i)
            wiggle = ((i % 7) - 3) * 0.0015
            close = base * (1 + daily_trends[symbol] * i + wiggle)
            db.add(ETFPrice(symbol=symbol, trade_date=trade_date, close=round(close, 2)))

    db.commit()
    return {
        "message": "Seeded demo user, portfolio holdings, 30 days of ETF prices, and empty agent logs.",
        "demo_token": DEMO_TOKEN,
        "next_step": "Open http://localhost:8501 and ask the agent a question.",
    }


# -----------------------------------------------------------------------------
# Public/basic routes
# -----------------------------------------------------------------------------
@app.get("/health")
def health():
    return {
        "status": "ok",
        "database_url": DATABASE_URL,
        "lm_studio_base_url": LM_STUDIO_BASE_URL,
    }


@app.get("/lmstudio/status")
def lmstudio_status():
    try:
        client = OpenAI(base_url=LM_STUDIO_BASE_URL, api_key=LM_STUDIO_API_KEY)
        models = client.models.list()
        model_ids = [m.id for m in models.data]
        return {"ok": True, "base_url": LM_STUDIO_BASE_URL, "models": model_ids, "selected_model": LM_STUDIO_MODEL or (model_ids[0] if model_ids else None)}
    except Exception as exc:  # pragma: no cover - depends on external local server
        return {"ok": False, "base_url": LM_STUDIO_BASE_URL, "error": str(exc)}


@app.post("/login")
def login():
    return {"access_token": DEMO_TOKEN, "token_type": "bearer", "note": "Use this token in Swagger Authorize."}


# -----------------------------------------------------------------------------
# ETF API routes
# -----------------------------------------------------------------------------
@app.get("/etfs/compare")
def compare_etfs(symbols: str = "SPY,QQQ", db: Session = Depends(get_db), user=Depends(verify_token)):
    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    return compare_etfs_tool(db, symbol_list)


@app.get("/etfs/{symbol}/price")
def get_etf_price(symbol: str, db: Session = Depends(get_db), user=Depends(verify_token)):
    return get_etf_price_tool(db, symbol)


@app.get("/etfs/{symbol}/history")
def get_etf_history(symbol: str, db: Session = Depends(get_db), user=Depends(verify_token)):
    return get_etf_history_tool(db, symbol)


# -----------------------------------------------------------------------------
# Portfolio API routes
# -----------------------------------------------------------------------------
@app.get("/portfolio/{user_id}")
def get_portfolio(user_id: int, db: Session = Depends(get_db), user=Depends(verify_token)):
    return get_portfolio_tool(db, user_id)


@app.get("/portfolio/{user_id}/summary")
def get_portfolio_summary(user_id: int, db: Session = Depends(get_db), user=Depends(verify_token)):
    return calculate_portfolio_summary_tool(db, user_id)


@app.get("/portfolio/{user_id}/allocation")
def get_portfolio_allocation(user_id: int, db: Session = Depends(get_db), user=Depends(verify_token)):
    return calculate_allocation_tool(db, user_id)


@app.get("/portfolio/{user_id}/rebalance")
def get_rebalance_suggestion(user_id: int, db: Session = Depends(get_db), user=Depends(verify_token)):
    return suggest_rebalance_tool(db, user_id)


# -----------------------------------------------------------------------------
# Agent tools and orchestration
# -----------------------------------------------------------------------------
LMSTUDIO_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_etf_price",
            "description": "Get the latest ETF price by symbol.",
            "parameters": {
                "type": "object",
                "properties": {"symbol": {"type": "string", "description": "ETF symbol, e.g. SPY, QQQ, VOO, TLT"}},
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_portfolio",
            "description": "Get the user's ETF portfolio holdings.",
            "parameters": {
                "type": "object",
                "properties": {"user_id": {"type": "integer", "description": "User ID. Use 1 for demo user."}},
                "required": ["user_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_portfolio_summary",
            "description": "Calculate total value, cost, P/L, return percentage, and holding-level metrics.",
            "parameters": {
                "type": "object",
                "properties": {"user_id": {"type": "integer", "description": "User ID. Use 1 for demo user."}},
                "required": ["user_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_allocation",
            "description": "Calculate allocation percentage by ETF, asset class, and sector.",
            "parameters": {
                "type": "object",
                "properties": {"user_id": {"type": "integer", "description": "User ID. Use 1 for demo user."}},
                "required": ["user_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_etfs",
            "description": "Compare multiple ETFs over the demo price history period.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "ETF symbols, e.g. ['SPY', 'QQQ']",
                    }
                },
                "required": ["symbols"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "suggest_rebalance",
            "description": "Suggest portfolio rebalance actions based on concentration and allocation risk.",
            "parameters": {
                "type": "object",
                "properties": {"user_id": {"type": "integer", "description": "User ID. Use 1 for demo user."}},
                "required": ["user_id"],
            },
        },
    },
]


def execute_tool(db: Session, name: str, arguments: dict[str, Any]) -> Any:
    if name == "get_etf_price":
        return get_etf_price_tool(db, arguments.get("symbol", "SPY"))
    if name == "get_portfolio":
        return get_portfolio_tool(db, int(arguments.get("user_id", 1)))
    if name == "calculate_portfolio_summary":
        return calculate_portfolio_summary_tool(db, int(arguments.get("user_id", 1)))
    if name == "calculate_allocation":
        return calculate_allocation_tool(db, int(arguments.get("user_id", 1)))
    if name == "compare_etfs":
        symbols = arguments.get("symbols", ["SPY", "QQQ"])
        if isinstance(symbols, str):
            symbols = [s.strip() for s in symbols.split(",") if s.strip()]
        return compare_etfs_tool(db, symbols)
    if name == "suggest_rebalance":
        return suggest_rebalance_tool(db, int(arguments.get("user_id", 1)))
    raise ValueError(f"Unknown tool: {name}")


def plan_tools_from_text(message: str, user_id: int = 1) -> list[dict[str, Any]]:
    lower = message.lower()
    known_symbols = ["SPY", "QQQ", "VOO", "TLT"]
    mentioned = [s for s in known_symbols if s.lower() in lower]

    wants_price = any(word in lower for word in ["price", "價", "價格", "行情", "幾多錢"]) and len(mentioned) == 1
    wants_compare = any(word in lower for word in ["compare", "比較", "邊個", "vs", "表現", "better"]) or len(mentioned) >= 2
    wants_risk = any(word in lower for word in ["risk", "風險", "集中", "rebalance", "再平衡", "配置", "建議"])
    wants_portfolio = any(word in lower for word in ["portfolio", "持倉", "投資組合", "盈虧", "回報", "summary", "overview"])

    planned: list[dict[str, Any]] = []
    if wants_price:
        planned.append({"name": "get_etf_price", "arguments": {"symbol": mentioned[0]}})
    if wants_compare:
        planned.append({"name": "compare_etfs", "arguments": {"symbols": mentioned or ["SPY", "QQQ"]}})
    if wants_portfolio or wants_risk or not planned:
        planned.extend(
            [
                {"name": "get_portfolio", "arguments": {"user_id": user_id}},
                {"name": "calculate_portfolio_summary", "arguments": {"user_id": user_id}},
                {"name": "calculate_allocation", "arguments": {"user_id": user_id}},
            ]
        )
    if wants_risk:
        planned.append({"name": "suggest_rebalance", "arguments": {"user_id": user_id}})
    return planned


def build_local_answer(tool_results: dict[str, Any]) -> str:
    parts: list[str] = []
    summary = tool_results.get("calculate_portfolio_summary")
    allocation = tool_results.get("calculate_allocation")
    rebalance = tool_results.get("suggest_rebalance")
    comparison = tool_results.get("compare_etfs")
    price = tool_results.get("get_etf_price")

    if summary:
        parts.append(
            f"你目前 portfolio 市值約 ${summary['total_value']}，成本 ${summary['total_cost']}，"
            f"總盈虧 ${summary['total_pnl']}，回報 {summary['return_pct']}%。"
        )
    if allocation:
        largest = max(allocation, key=lambda x: x["allocation_pct"])
        parts.append(f"最大持倉係 {largest['symbol']}，佔 {largest['allocation_pct']}%。")
    if rebalance:
        parts.append(f"整體風險評分係 {rebalance['risk_score']}/100，屬於「{rebalance['risk_level']}」風險。")
        parts.append("建議：")
        for suggestion in rebalance["suggestions"]:
            parts.append(f"- {suggestion}")
    if comparison:
        parts.append("ETF 近 30 日 demo 數據比較：")
        for item in comparison:
            if "error" in item:
                parts.append(f"- {item['symbol']}: {item['error']}")
            else:
                parts.append(f"- {item['symbol']}: {item['period_return_pct']}%")
    if price:
        parts.append(f"{price['symbol']} 最新 demo 價格係 ${price['close']}，日期 {price['date']}。")

    parts.append("\n注意：呢個係 demo 分析，唔係專業投資建議。")
    return "\n".join(parts)


def run_planned_tools(db: Session, planned: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tool_calls_for_ui: list[dict[str, Any]] = []
    tool_results: dict[str, Any] = {}
    call_counts: dict[str, int] = {}

    for planned_call in planned:
        name = planned_call["name"]
        args = planned_call.get("arguments", {})
        result = execute_tool(db, name, args)

        call_counts[name] = call_counts.get(name, 0) + 1
        result_key = name if call_counts[name] == 1 else f"{name}_{call_counts[name]}"
        tool_calls_for_ui.append({"name": name, "arguments": args})
        tool_results[result_key] = result

    return tool_calls_for_ui, tool_results


@app.post("/agent/local-chat", response_model=ChatResponse)
def local_agent_chat(req: ChatRequest, db: Session = Depends(get_db), user=Depends(verify_token)):
    planned = plan_tools_from_text(req.message, req.user_id)
    tool_calls_for_ui, tool_results = run_planned_tools(db, planned)
    answer = build_local_answer(tool_results)

    db.add(
        AgentLog(
            mode="local-rule-agent",
            user_message=req.message,
            tool_calls=json.dumps(tool_calls_for_ui, ensure_ascii=False),
            answer=answer,
        )
    )
    db.commit()
    return ChatResponse(answer=answer, mode="local-rule-agent", model=None, tool_calls=tool_calls_for_ui, tool_results=tool_results)


@app.post("/agent/lmstudio-chat", response_model=ChatResponse)
def lmstudio_agent_chat(req: ChatRequest, db: Session = Depends(get_db), user=Depends(verify_token)):
    client = OpenAI(base_url=LM_STUDIO_BASE_URL, api_key=LM_STUDIO_API_KEY)

    try:
        models = client.models.list()
        model_ids = [m.id for m in models.data]
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Cannot connect to LM Studio at {LM_STUDIO_BASE_URL}. Start LM Studio Local Server first. Error: {exc}",
        ) from exc

    if not model_ids and not LM_STUDIO_MODEL:
        raise HTTPException(status_code=503, detail="No model loaded in LM Studio. Load a model and start the server.")

    model = LM_STUDIO_MODEL or model_ids[0]
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a financial AI portfolio assistant for a local demo ETF portfolio system. "
                "Answer in Cantonese. Do not invent portfolio data. "
                "Use tools whenever the user asks about holdings, portfolio, prices, allocation, performance, risk, comparison, or rebalancing. "
                "After tools are used, explain the key data points clearly. "
                "Always include a short note that this is demo analysis and not professional investment advice. /no_think"
            ),
        },
        {"role": "user", "content": req.message},
    ]

    tool_calls_for_ui: list[dict[str, Any]] = []
    tool_results: dict[str, Any] = {}

    try:
        first_response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=LMSTUDIO_TOOLS,
            tool_choice="auto",
            temperature=0.2,
            max_tokens=512,
        )
        assistant_message = first_response.choices[0].message
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LM Studio chat completion failed: {exc}") from exc

    if assistant_message.tool_calls:
        messages.append(assistant_message.model_dump(exclude_none=True))

        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name
            raw_args = tool_call.function.arguments or "{}"
            try:
                arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                arguments = {}

            result = execute_tool(db, tool_name, arguments)
            tool_calls_for_ui.append({"name": tool_name, "arguments": arguments})
            key = tool_name if tool_name not in tool_results else f"{tool_name}_{len(tool_results) + 1}"
            tool_results[key] = result

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

        final_response = client.chat.completions.create(model=model, messages=messages, temperature=0.2, max_tokens=512)
        answer = final_response.choices[0].message.content or build_local_answer(tool_results)
        mode = "lmstudio-function-calling"
    else:
        # Some local models do not emit OpenAI-style tool calls reliably.
        # This fallback still uses backend tools, then asks LM Studio to write the final answer.
        planned = plan_tools_from_text(req.message, req.user_id)
        tool_calls_for_ui, tool_results = run_planned_tools(db, planned)
        fallback_prompt = [
            {
                "role": "system",
                "content": (
                    "You are writing the final answer for a portfolio agent demo. "
                    "Answer in Cantonese. Use only the supplied tool results. "
                    "Do not invent facts. Include a short demo/not-investment-advice note."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"User question: {req.message}\n\n"
                    f"Tool calls: {json.dumps(tool_calls_for_ui, ensure_ascii=False)}\n\n"
                    f"Tool results: {json.dumps(tool_results, ensure_ascii=False)}"
                ),
            },
        ]
        try:
            final_response = client.chat.completions.create(model=model, messages=fallback_prompt, temperature=0.2,  max_tokens=512)
            answer = final_response.choices[0].message.content or build_local_answer(tool_results)
        except Exception:
            answer = build_local_answer(tool_results)
        mode = "lmstudio-with-planner-fallback"

    db.add(
        AgentLog(
            mode=mode,
            user_message=req.message,
            tool_calls=json.dumps(tool_calls_for_ui, ensure_ascii=False),
            answer=answer,
        )
    )
    db.commit()
    return ChatResponse(answer=answer, mode=mode, model=model, tool_calls=tool_calls_for_ui, tool_results=tool_results)


@app.get("/agent/logs")
def get_agent_logs(db: Session = Depends(get_db), user=Depends(verify_token)):
    logs = db.query(AgentLog).order_by(AgentLog.created_at.desc()).limit(20).all()
    return [
        {
            "id": log.id,
            "mode": log.mode,
            "user_message": log.user_message,
            "tool_calls": json.loads(log.tool_calls),
            "answer": log.answer,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]
