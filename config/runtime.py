"""Gallery runtime overrides for the shared Szurubooru configuration."""
import os

from sqlalchemy.engine import URL
from szurubooru import config
import yaml

from .paths import instance_config, instance_root, media_root


config.config["gallery_instance_root"] = str(instance_root())
if (os.environ.get("GALLERY_INSTANCE_ROOT") and not instance_config().is_file() and
        not (os.environ.get("POSTGRES_HOST") and os.environ.get("GALLERY_MANAGED_DATABASE") == "true")):
    raise RuntimeError("Selected Gallery instance has no config/gallery.yaml; run the installer first.")
if instance_config().is_file():
    with instance_config().open(encoding="utf-8") as source:
        settings = yaml.safe_load(source) or {}
    if not isinstance(settings, dict):
        raise RuntimeError("Gallery instance configuration must be a YAML object.")
    config.config.update(settings)


if os.environ.get("POSTGRES_HOST"):
    config.config["database"] = URL.create(
        "postgresql", username=os.environ["POSTGRES_USER"], password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ["POSTGRES_HOST"], port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ.get("POSTGRES_DB", "gallery"))
if os.environ.get("GALLERY_SECRET"):
    config.config["secret"] = os.environ["GALLERY_SECRET"]
if os.environ.get("GALLERY_DATA_DIR"):
    config.config["data_dir"] = os.environ["GALLERY_DATA_DIR"]
config.config["data_dir"] = str(media_root())

from .validation import validate_secret
validate_secret(config.config.get("secret"))
