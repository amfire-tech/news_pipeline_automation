
import sys
import io
import threading
import time

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def run_scheduler():
    """Background thread: runs the pipeline every 30 minutes."""
    from phase1_discovery.config.settings import get_settings
    from phase1_discovery.storage.database import get_session_factory, init_db
    from phase1_discovery.pipeline import DiscoveryPipeline
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    from dashboard.app import _pipeline_state
    from datetime import datetime, timezone

    settings = get_settings()
    init_db(settings.database_url)
    SessionFactory = get_session_factory(settings.database_url)

    def _run():
        if _pipeline_state["running"]:
            return
        _pipeline_state["running"] = True
        try:
            with SessionFactory() as session:
                pipeline = DiscoveryPipeline(session)
                summary = pipeline.run()
                _pipeline_state["last_saved"] = summary.get("saved", 0)
            _pipeline_state["last_run"] = datetime.now(timezone.utc)
            print(f"  [Scheduler] Run complete — {summary['saved']} new stories saved. DB total: {summary['db_total']}")
        except Exception as exc:
            print(f"  [Scheduler] Run failed: {exc}")
        finally:
            _pipeline_state["running"] = False

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        _run,
        trigger=IntervalTrigger(minutes=settings.scheduler_interval_minutes),
        id="discovery_pipeline",
        max_instances=1,
        replace_existing=True,
    )
    # Run immediately on startup
    threading.Thread(target=_run, daemon=True).start()

    scheduler.start()
    # Keep thread alive
    while True:
        time.sleep(60)


def run_dashboard():
    """Main thread: serves the FastAPI dashboard."""
    import uvicorn
    uvicorn.run(
        "dashboard.app:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="warning",
    )


if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("  Discovery Agent")
    print("  AI-Powered News Intelligence Pipeline")
    print("=" * 55)
    print("  Dashboard  ->  http://localhost:8000")
    print("  Scheduler  ->  runs every 30 minutes")
    print("  Press Ctrl+C to stop")
    print("=" * 55 + "\n")

    # Start scheduler in a daemon thread
    sched_thread = threading.Thread(target=run_scheduler, daemon=True, name="scheduler")
    sched_thread.start()

    # Dashboard blocks (main thread)
    try:
        run_dashboard()
    except KeyboardInterrupt:
        print("\n  Discovery Agent stopped.")
