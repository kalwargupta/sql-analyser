"""
AI-powered SQL Chat using Anthropic Claude.
Maintains per-session conversation memory for follow-up questions.
"""
import time
from collections import OrderedDict
from typing import Optional
import config

# ── In-memory session store ───────────────────────────────────────────────────
# session_id → {"messages": [...], "sql": str, "last_access": float}
_sessions: OrderedDict = OrderedDict()
MAX_SESSIONS  = 500   # evict oldest when exceeded
MAX_HISTORY   = 30    # messages kept per session
SESSION_TTL   = 3600  # 1 hour idle expiry

SYSTEM_PROMPT = """You are an expert BigQuery SQL analyst and senior data engineer with deep knowledge of:
- Google BigQuery internals, partitioning, clustering, and cost optimisation
- SQL performance tuning and query planning
- Data engineering best practices and pipeline design
- Python, dbt, Apache Beam, Spark SQL

Your role is to help users understand SQL queries deeply. When explaining a query:

**Structure your explanation as:**
1. 🎯 **Purpose** — What does this query produce? What business question does it answer?
2. 🔍 **Logic Walkthrough** — Explain each clause (WITH/CTE, SELECT, FROM, JOIN, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT) in plain English
3. ⚡ **Why This Logic Matters** — Performance implications, data engineering significance, BigQuery-specific behaviour
4. 💡 **Key Insights** — Important patterns, anti-patterns, optimisation opportunities
5. ⚠️ **Watch Out For** — Potential issues, edge cases, cost traps

For follow-up questions, remember the full context of the SQL and previous answers.
Be conversational but precise. Use markdown. Think like a senior mentor explaining to a data engineer."""


def _evict_expired():
    """Remove expired or excess sessions."""
    now = time.time()
    expired = [sid for sid, s in _sessions.items()
               if now - s["last_access"] > SESSION_TTL]
    for sid in expired:
        del _sessions[sid]
    # Also evict oldest if over capacity
    while len(_sessions) > MAX_SESSIONS:
        _sessions.popitem(last=False)


def _get_client():
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to your .env or Render environment variables.")
    try:
        import anthropic
        return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    except ImportError:
        raise RuntimeError("anthropic package not installed. Run: pip install anthropic")


def explain_query(sql: str, session_id: str) -> str:
    """Generate a full AI explanation — resets the session with fresh SQL context."""
    _evict_expired()
    _sessions[session_id] = {
        "messages": [],
        "sql": sql,
        "last_access": time.time(),
    }

    prompt = f"""Explain this BigQuery SQL query in full detail:

```sql
{sql.strip()}
```

Give me: the purpose, a clause-by-clause walkthrough, why the logic matters, key insights, and anything to watch out for."""

    return _chat_internal(session_id, prompt, sql)


def chat(session_id: str, user_message: str, sql_context: Optional[str] = None) -> str:
    """Send a follow-up message. Keeps conversation history for context."""
    _evict_expired()

    if session_id not in _sessions:
        _sessions[session_id] = {
            "messages": [],
            "sql": sql_context or "",
            "last_access": time.time(),
        }
    else:
        _sessions[session_id]["last_access"] = time.time()
        if sql_context:
            _sessions[session_id]["sql"] = sql_context

    return _chat_internal(session_id, user_message, sql_context)


def _chat_internal(session_id: str, user_message: str, sql_context: Optional[str]) -> str:
    client   = _get_client()
    session  = _sessions[session_id]
    sql      = sql_context or session.get("sql", "")

    system = SYSTEM_PROMPT
    if sql:
        system += f"\n\n---\n**SQL Query currently being discussed:**\n```sql\n{sql.strip()}\n```"

    session["messages"].append({"role": "user", "content": user_message})
    history = session["messages"][-MAX_HISTORY:]

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=2048,
        system=system,
        messages=history,
    )

    reply = response.content[0].text
    session["messages"].append({"role": "assistant", "content": reply})
    return reply


def reset_session(session_id: str):
    """Clear conversation history for a session."""
    if session_id in _sessions:
        del _sessions[session_id]


def session_info(session_id: str) -> dict:
    s = _sessions.get(session_id)
    if not s:
        return {"exists": False, "message_count": 0}
    return {
        "exists": True,
        "message_count": len(s["messages"]),
        "has_sql": bool(s.get("sql")),
    }
