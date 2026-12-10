"""Runtime configuration and per-tenant (per-company) policy.

Everything here is demo configuration. In production each adopting company
would manage its own policy through an admin API, not a Python dict.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=value lines). Real environment variables always win.

    Set SA02_SKIP_DOTENV=1 to ignore .env (tests and the evaluation script do this).
    """
    if os.environ.get("SA02_SKIP_DOTENV") == "1" or not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(REPO_DIR / ".env")
DB_PATH = os.environ.get("SA02_DB", str(BASE_DIR / "sa02.db"))
KNOWLEDGE_DIR = BASE_DIR / "knowledge"

# How often the background reconciler runs (seconds). 0 disables it.
DETECTION_INTERVAL_SECONDS = float(os.environ.get("SA02_DETECTION_INTERVAL", "5"))

# Optional LLM settings live in backend/app/llm.py (Ollama, OpenAI-compatible, Anthropic).
# Without a key the app uses its deterministic rules engine.

APP_ENV = os.environ.get("APP_ENV", "development")
STOREFRONT_DEMO_ENABLED = (
    APP_ENV in {"development", "test", "demo"}
    and os.environ.get("SA02_STOREFRONT_DEMO_ENABLED") == "true"
)
STOREFRONT_ADMIN_KEY = os.environ.get("SA02_STOREFRONT_ADMIN_KEY")

TENANTS: dict[str, dict] = {
    "demo_shop": {
        "name": "Demo Shop",
        # Test-only key. Never commit real keys.
        "api_key": os.environ.get("SA02_DEMO_KEY", "demo-key-123"),
        # Wait this long after payment before deciding an order is missing.
        # Demo default is short; a real shop might use 2-10 minutes.
        "grace_period_seconds": int(os.environ.get("SA02_GRACE_SECONDS", "15")),
        # Actions this company allows the platform to perform (all MOCKED in the MVP).
        "allowed_actions": ["mock_refund"],
        # Actions that always need a human click before they run.
        "approval_required_for": ["mock_refund"],
        # Above this amount, never act: escalate to a human team.
        "escalate_above_amount": 5000,
        # Below this confidence, escalate instead of proposing an action.
        "min_confidence": 0.7,
        "notify_customer": True,
    }
}


def tenant_for_key(api_key: str | None) -> str | None:
    if not api_key:
        return None
    for tenant_id, cfg in TENANTS.items():
        if cfg["api_key"] == api_key:
            return tenant_id
    return None
