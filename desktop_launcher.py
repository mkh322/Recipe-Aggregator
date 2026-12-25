"""Windows desktop entry point for Recipe Aggregator."""
from __future__ import annotations

import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
import urllib.request


def prepare_user_settings() -> None:
    """Keep the database, uploads, logs and auth key in the user's profile."""
    app_data = Path(os.getenv("APPDATA", Path.home())) / "RecipeAggregator"
    app_data.mkdir(parents=True, exist_ok=True)
    secret_file = app_data / "auth_secret.txt"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    os.environ.setdefault("RECIPE_SECRET", secret_file.read_text(encoding="utf-8").strip())
    os.environ.setdefault("RECIPE_ENV", "development")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    prepare_user_settings()

    # Import only after setting the persistent auth secret.
    import uvicorn
    import webview
    from backend.main import app

    port = free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="recipe-api", daemon=True)
    server_thread.start()

    health_url = f"http://127.0.0.1:{port}/api/health"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("Не удалось запустить локальный сервер приложения")
        try:
            with urllib.request.urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    else:
        server.should_exit = True
        raise RuntimeError("Локальный сервер приложения не ответил за 30 секунд")

    window = webview.create_window(
        "Агрегатор рецептов",
        f"http://127.0.0.1:{port}",
        width=1280,
        height=850,
        min_size=(900, 650),
        text_select=True,
    )

    try:
        webview.start(debug=False, gui="edgechromium")
    finally:
        server.should_exit = True
        server_thread.join(timeout=5)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Show a native Windows error dialog instead of silently closing.
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(exc), "Агрегатор рецептов", 0x10)
        else:
            raise
