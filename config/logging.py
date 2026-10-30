"""Bounded application logs in the private instance root."""
import logging
import os
from logging.handlers import RotatingFileHandler

from .paths import resource_dirs


def configure():
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    handlers = [stream]
    # systemd captures stderr. Local processes use separate files so rotation
    # never renames another process's active log.
    if os.environ.get("GALLERY_LOG_TARGET", "file") != "stderr":
        path = resource_dirs()["logs"]
        path.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(path / f"gallery-{os.getpid()}.log", maxBytes=10 * 1024 * 1024,
                                          backupCount=5, encoding="utf-8")
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
