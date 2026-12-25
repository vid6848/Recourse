import os

from recourse import mortgage as adapter  # noqa: F401  the only place the core names an industry

DATABASE_URL = os.environ.get(
    "RECOURSE_DATABASE_URL", "postgresql://recourse:recourse@127.0.0.1:5432/recourse"
)
