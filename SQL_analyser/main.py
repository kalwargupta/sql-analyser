"""
SQL Analyser – FastAPI backend
Endpoints:
  GET  /              → Serve the web UI
  POST /api/analyse   → Full analysis (explain + optimize + cost)
  POST /api/report    → Download Excel report
"""
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
import io
import uvicorn
import config

from sql_analyzer import SQLExplainer, SQLOptimizer, BQCostEstimator, ReportGenerator

app = FastAPI(
    title="SQL Analyser",
    description="BigQuery SQL Explainer, Optimizer & Cost Estimator",
    version="1.0.0",
)

templates = Jinja2Templates(directory="templates")

try:
    app.mount("/static", StaticFiles(directory="static"), name="static")
except Exception:
    pass

explainer  = SQLExplainer()
optimizer  = SQLOptimizer()
estimator  = BQCostEstimator()
reporter   = ReportGenerator()


# ── Request / Response Models ─────────────────────────────────────────────────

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
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/analyse", response_model=AnalyseResponse)
async def analyse(req: AnalyseRequest):
    sql = req.sql.strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")

    explanation  = explainer.explain(sql)
    optimization = optimizer.optimize(sql)
    cost         = estimator.estimate(
        sql,
        project_id=req.project_id if req.run_dry_run else None
    )

    return AnalyseResponse(
        explanation=explanation,
        optimization=optimization,
        cost=cost,
    )


@app.post("/api/report")
async def download_report(req: AnalyseRequest):
    sql = req.sql.strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")

    explanation  = explainer.explain(sql)
    optimization = optimizer.optimize(sql)
    cost         = estimator.estimate(
        sql,
        project_id=req.project_id if req.run_dry_run else None
    )

    analysis = {
        "explanation":  explanation,
        "optimization": optimization,
        "cost":         cost,
    }

    xlsx_bytes = reporter.generate(analysis)
    filename   = "sql_analysis_report.xlsx"

    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=config.APP_HOST,
        port=config.APP_PORT,
        reload=config.DEBUG,
        workers=1,
    )
