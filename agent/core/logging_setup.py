import logging
from logging.handlers import RotatingFileHandler

from core.paths import app_home


def configure_logging(headless: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(app_home() / "agent.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    if headless:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        root.addHandler(stream)
