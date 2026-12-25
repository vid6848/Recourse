import os
from pathlib import Path

from recourse import mortgage as adapter  # noqa: F401  the only place the core names an industry

DATABASE_URL = os.environ.get(
    "RECOURSE_DATABASE_URL", "postgresql://recourse:recourse@127.0.0.1:5432/recourse"
)
REMEDY_URL = os.environ.get("RECOURSE_REMEDY_URL", "http://127.0.0.1:8001")  # the business applies remedies
VAULT_URL = os.environ.get("RECOURSE_VAULT_URL", "http://127.0.0.1:8200")


def secret(name: str) -> str:
    """From the environment, or else from the .env file that compose.yaml also reads."""
    if name not in os.environ:
        lines = Path(__file__).parent.with_name(".env").read_text().splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)[name]
    return os.environ[name]
