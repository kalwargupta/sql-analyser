"""
SQL Analyser – FastAPI backend
Endpoints:
  GET  /              → Serve the web UI
  POST /api/analyse   → Full analysis (explain + optimize + cost)
  POST /api/report    → Download Excel report
"""
import os
import io
import uvicorn
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional

import config
from sql_analyzer import SQLExplainer, SQLOptimizer, BQCostEstimator, ReportGenerator
from sql_analyzer.ai_chat import explain_query as ai_explain_query, chat as ai_chat_fn, reset_session, session_info

# ── Absolute paths so Render / any working directory works ────────────────────
BASE_DIR       = Path(__file__).resolve().parent
TEMPLATES_DIR  = BASE_DIR / "templates"
STATIC_DIR     = BASE_DIR / "static"

app = FastAPI(
    title="SQL Analyser",
    description="BigQuery SQL Explainer, Optimizer & Cost Estimator",
    version="1.0.0",
)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

explainer = SQLExplainer()
optimizer = SQLOptimizer()
estimator = BQCostEstimator()
reporter  = ReportGenerator()


# ── Models ────────────────────────────────────────────────────────────────────

class AnalyseRequest(BaseModel):
    sql: str
    project_id: Optional[str] = None
    run_dry_run: bool = False

class AnalyseResponse(BaseModel):
    explanation: dict
    optimization: dict
    cost: dict


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    try:
        return templates.TemplateResponse("index.html", {"request": request})
    except Exception as e:
        # Fallback: serve the file directly if Jinja2 fails
        html_path = TEMPLATES_DIR / "index.html"
        if html_path.exists():
            return FileResponse(str(html_path), media_type="text/html")
        raise HTTPException(status_code=500, detail=f"Template error: {e}")


@app.post("/api/analyse", response_model=AnalyseResponse)
async def analyse(req: AnalyseRequest):
    sql = req.sql.strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")

    explanation  = explainer.explain(sql)
    optimization = optimizer.optimize(sql)
    cost         = estimator.estimate(
        sql,
        project_id=req.project_id if req.run_dry_run else None,
    )
    return AnalyseResponse(explanation=explanation, optimization=optimization, cost=cost)


@app.post("/api/report")
async def download_report(req: AnalyseRequest):
    sql = req.sql.strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")

    analysis = {
        "explanation":  explainer.explain(sql),
        "optimization": optimizer.optimize(sql),
        "cost":         estimator.estimate(sql, project_id=req.project_id if req.run_dry_run else None),
    }
    xlsx_bytes = reporter.generate(analysis)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="sql_analysis_report.xlsx"'},
    )


# ── AI Chat Models ────────────────────────────────────────────────────────────

class AIExplainRequest(BaseModel):
    session_id: str
    sql: str

class AIChatRequest(BaseModel):
    session_id: str
    message: str
    sql_context: Optional[str] = None

class AIResetRequest(BaseModel):
    session_id: str


# ── AI Chat Endpoints ─────────────────────────────────────────────────────────

@app.post("/api/ai/explain")
async def ai_explain(req: AIExplainRequest):
    if not config.GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY not configured. Get a free key at https://aistudio.google.com and add it in Render → Environment.")
    if not req.sql.strip():
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")
    try:
        result = ai_explain_query(req.sql, req.session_id)
        return {"response": result, "session_id": req.session_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/ai/chat")
async def ai_chat(req: AIChatRequest):
    if not config.GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY not configured. Get a free key at https://aistudio.google.com and add it in Render → Environment.")
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    try:
        result = ai_chat_fn(req.session_id, req.message, req.sql_context)
        info   = session_info(req.session_id)
        return {"response": result, "session_id": req.session_id, "message_count": info["message_count"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/ai/reset")
async def ai_reset(req: AIResetRequest):
    reset_session(req.session_id)
    return {"status": "ok", "session_id": req.session_id}


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "version": "1.0.0",
        "ai_enabled": bool(config.GEMINI_API_KEY),
        "templates_exists": TEMPLATES_DIR.is_dir(),
    }


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=config.APP_HOST,
        port=config.APP_PORT,
        reload=config.DEBUG,
        workers=1,
    )
