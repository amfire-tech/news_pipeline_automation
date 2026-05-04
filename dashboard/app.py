"""
Discovery Agent — Dashboard
Run with: python -m dashboard
"""
import sys
import os
import threading
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

# Make sure the repo root is on the path so phase1_discovery imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, BackgroundTasks, Query
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import select, func, desc

from phase1_discovery.config.settings import get_settings
from phase1_discovery.storage.database import get_session_factory, init_db
from phase1_discovery.storage.models import DiscoveredStory

# ── App setup ──────────────────────────────────────────────────────────────

settings = get_settings()
init_db(settings.database_url)
SessionFactory = get_session_factory(settings.database_url)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Discovery Agent", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

INDEX_HTML = BASE_DIR / "templates" / "index.html"

# Track last pipeline run time and whether one is currently running
_pipeline_state = {
    "last_run": None,       # datetime or None
    "running": False,
    "last_saved": 0,
}


# ── Helpers ────────────────────────────────────────────────────────────────

def _time_ago(dt) -> str:
    if dt is None:
        return "unknown"
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except Exception:
            return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = datetime.now(timezone.utc) - dt
    secs = int(diff.total_seconds())
    if secs < 60:
        return f"{secs}s ago"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


# ── Pages ──────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def index():
    return FileResponse(str(INDEX_HTML), media_type="text/html")


# ── API: Stats ─────────────────────────────────────────────────────────────

@app.get("/api/stats")
def get_stats():
    with SessionFactory() as session:
        total = session.scalar(select(func.count(DiscoveredStory.id))) or 0
        new   = session.scalar(
            select(func.count(DiscoveredStory.id))
            .where(DiscoveredStory.status == "new")
        ) or 0
        approved = session.scalar(
            select(func.count(DiscoveredStory.id))
            .where(DiscoveredStory.status == "approved")
        ) or 0
        rejected = session.scalar(
            select(func.count(DiscoveredStory.id))
            .where(DiscoveredStory.status == "rejected")
        ) or 0

        by_category = dict(
            session.execute(
                select(DiscoveredStory.category, func.count(DiscoveredStory.id))
                .group_by(DiscoveredStory.category)
            ).all()
        )
        by_source = dict(
            session.execute(
                select(DiscoveredStory.source_name, func.count(DiscoveredStory.id))
                .group_by(DiscoveredStory.source_name)
                .order_by(desc(func.count(DiscoveredStory.id)))
                .limit(10)
            ).all()
        )
        trending_count = session.scalar(
            select(func.count(DiscoveredStory.id))
            .where(DiscoveredStory.trending_rank.isnot(None))
        ) or 0

    last_run_str = None
    if _pipeline_state["last_run"]:
        last_run_str = _time_ago(_pipeline_state["last_run"])

    return {
        "total": total,
        "new": new,
        "approved": approved,
        "rejected": rejected,
        "by_category": by_category,
        "by_source": by_source,
        "trending_count": trending_count,
        "pipeline_running": _pipeline_state["running"],
        "last_run": last_run_str,
        "last_saved": _pipeline_state["last_saved"],
    }


# ── API: Stories ───────────────────────────────────────────────────────────

@app.get("/api/stories")
def get_stories(
    category: Optional[str]   = Query(None),
    status: Optional[str]     = Query("new"),
    min_credibility: int       = Query(0),
    limit: int                 = Query(50),
    offset: int                = Query(0),
    search: Optional[str]      = Query(None),
    country: Optional[str]     = Query(None),
    geo_region: Optional[str]  = Query(None),
    trending_only: bool        = Query(False),
):
    with SessionFactory() as session:
        q = select(DiscoveredStory)

        if status and status != "all":
            q = q.where(DiscoveredStory.status == status)
        if category and category != "all":
            q = q.where(DiscoveredStory.category == category)
        if min_credibility > 0:
            q = q.where(DiscoveredStory.credibility_score >= min_credibility)
        if search:
            q = q.where(DiscoveredStory.title.ilike(f"%{search}%"))
        if country and country != "all":
            q = q.where(DiscoveredStory.country == country)
        if geo_region and geo_region != "all":
            q = q.where(DiscoveredStory.geo_region == geo_region)
        if trending_only:
            q = q.where(DiscoveredStory.trending_rank.isnot(None))

        total_q = select(func.count()).select_from(q.subquery())
        total = session.scalar(total_q) or 0

        if trending_only:
            q = q.order_by(DiscoveredStory.trending_rank.asc()).limit(limit).offset(offset)
        else:
            q = q.order_by(desc(DiscoveredStory.priority_score)).limit(limit).offset(offset)
        rows = session.scalars(q).all()

        stories = []
        for r in rows:
            extra = r.extra or {}
            stories.append({
                "id": r.id,
                "title": r.title,
                "url": r.url,
                "domain": r.domain,
                "summary": r.summary,
                "source_name": r.source_name,
                "category": r.category,
                "credibility_score": r.credibility_score,
                "priority_score": r.priority_score,
                "status": r.status,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "discovered_at": r.discovered_at.isoformat() if r.discovered_at else None,
                "image_url": r.image_url,
                "country": r.country or "",
                "geo_region": r.geo_region or "",
                "trending_rank": r.trending_rank,
                "approx_traffic": extra.get("approx_traffic", "") if r.trending_rank else "",
            })

    return {"total": total, "stories": stories}


# ── API: Geographic breakdown ──────────────────────────────────────────

@app.get("/api/geos")
def get_geos():
    with SessionFactory() as session:
        countries = dict(
            session.execute(
                select(DiscoveredStory.country, func.count(DiscoveredStory.id))
                .where(DiscoveredStory.country.isnot(None))
                .where(DiscoveredStory.country != "")
                .group_by(DiscoveredStory.country)
                .order_by(desc(func.count(DiscoveredStory.id)))
            ).all()
        )
        regions = dict(
            session.execute(
                select(DiscoveredStory.geo_region, func.count(DiscoveredStory.id))
                .where(DiscoveredStory.geo_region.isnot(None))
                .where(DiscoveredStory.geo_region != "")
                .group_by(DiscoveredStory.geo_region)
                .order_by(desc(func.count(DiscoveredStory.id)))
            ).all()
        )
    return {"countries": countries, "regions": regions}


# ── API: Update story status (approve / reject) ────────────────────────────

@app.post("/api/stories/{story_id}/status")
def update_status(story_id: int, request_data: dict):
    new_status = request_data.get("status", "").strip()
    allowed = {"new", "approved", "rejected"}
    if new_status not in allowed:
        return JSONResponse({"error": f"status must be one of {allowed}"}, status_code=400)

    with SessionFactory() as session:
        story = session.get(DiscoveredStory, story_id)
        if not story:
            return JSONResponse({"error": "story not found"}, status_code=404)
        story.status = new_status
        session.commit()

    return {"id": story_id, "status": new_status}


# ── API: Trigger pipeline run ──────────────────────────────────────────────

def _run_pipeline_bg():
    """Run pipeline in background thread — triggered by the dashboard button."""
    if _pipeline_state["running"]:
        return
    _pipeline_state["running"] = True
    try:
        with SessionFactory() as session:
            from phase1_discovery.pipeline import DiscoveryPipeline
            pipeline = DiscoveryPipeline(session)
            summary = pipeline.run()
            _pipeline_state["last_saved"] = summary.get("saved", 0)
        _pipeline_state["last_run"] = datetime.now(timezone.utc)
    except Exception as exc:
        print(f"[Dashboard] Background pipeline run failed: {exc}")
    finally:
        _pipeline_state["running"] = False


@app.post("/api/run")
def trigger_run(background_tasks: BackgroundTasks):
    if _pipeline_state["running"]:
        return {"status": "already_running"}
    background_tasks.add_task(_run_pipeline_bg)
    return {"status": "started"}
