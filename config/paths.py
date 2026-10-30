"""One place for versioned source and private instance resource locations."""
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER_ROOT = PROJECT_ROOT / "server"


def absolute(value, base):
    path = Path(value).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def instance_root():
    return absolute(os.environ.get("GALLERY_INSTANCE_ROOT", PROJECT_ROOT / ".runtime"), PROJECT_ROOT)


def instance_config():
    return instance_root() / "config" / "gallery.yaml"


def legacy_instance():
    return not os.environ.get("GALLERY_INSTANCE_ROOT") and not instance_config().is_file() and (SERVER_ROOT / "config.yaml").is_file()


def media_root():
    from szurubooru import config
    return absolute(config.config["data_dir"], SERVER_ROOT if legacy_instance() else instance_root())


def model_dir(revision):
    override = os.environ.get("GALLERY_WD_MODEL_DIR")
    if override:
        return absolute(override, instance_root())
    if legacy_instance():
        return PROJECT_ROOT / ".runtime" / "wd-vit-tagger-v3" / revision
    return instance_root() / "models" / "wd-vit-tagger-v3" / revision


def static_dir():
    return absolute(os.environ.get("GALLERY_STATIC_DIR", PROJECT_ROOT / "frontend" / "dist"), PROJECT_ROOT)


def resource_dirs():
    root = instance_root()
    return {name: root / name for name in
            ("config", "storage", "models", "tmp", "cache", "logs", "backups", "pgdata", "venv")}


def temp_dir():
    path = resource_dirs()["tmp"]
    path.mkdir(parents=True, exist_ok=True)
    return path
