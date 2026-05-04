"""Run dashboard with: python -m dashboard"""
import uvicorn
import sys
import io

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

if __name__ == "__main__":
    print("\n  Discovery Agent — Dashboard")
    print("  Open http://localhost:8000 in your browser\n")
    uvicorn.run(
        "dashboard.app:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="warning",
    )
