"""Application logging configuration.

Never log passwords, API keys, confirmation tokens, or raw model prompts.
"""

import logging
import sys


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # Reduce noise from third-party libraries.
    for name in ("uvicorn", "uvicorn.error", "sqlalchemy.engine", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)


logger = logging.getLogger("nl_db_assistant")
