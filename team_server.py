"""Start an isolated team database using the host's existing server configuration."""
import os
from pathlib import Path
import config

if not config.GEMINI_API_KEY:
    raise SystemExit("Set GEMINI_API_KEY in the server .env before starting team mode.")
os.environ["PAWLIFE_DB"] = str(Path(__file__).resolve().with_name("pawlife-team.db"))
from app import app
app.run(host="127.0.0.1", port=5050, debug=False)
