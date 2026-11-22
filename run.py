"""Start the Academic Query Assistant:  python run.py"""
import uvicorn

from app import config

if __name__ == "__main__":
    print(f"\n  Academic Query Assistant  ->  http://{config.HOST}:{config.PORT}")
    print(f"  API documentation         ->  http://{config.HOST}:{config.PORT}/docs\n")
    if config.RELOAD:
        print("  Auto-reload is on: the app restarts by itself when a .py file changes.\n")
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT,
                reload=config.RELOAD, reload_dirs=["app"] if config.RELOAD else None)
