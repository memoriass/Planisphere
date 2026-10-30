"""Gallery background worker lifecycle and queue scheduling."""
import logging
import time
from szurubooru import config
from app.media.thumbnail_worker import run_one
from config.paths import resource_dirs

log = logging.getLogger(__name__)
GENERAL_QUEUES = ("thumbnail", "alpha", "email", "rebuild", "storage", "import")
ANALYSIS_QUEUES = ("metadata", "local_tags")
ALL_QUEUES = GENERAL_QUEUES + ANALYSIS_QUEUES
QUEUE_GROUPS = {"all": ALL_QUEUES, "general": GENERAL_QUEUES, "analysis": ANALYSIS_QUEUES,
                "metadata": ("metadata",), "local-tags": ("local_tags",), "import": ("import",),
                "thumbnail": ("thumbnail",), "background-removal": ("background_removal",)}


def run_one_queue(root, name):
    if name == "thumbnail":
        return run_one(root)
    if name == "metadata":
        from app.metadata.metadata_worker import run_one as worker
        return worker()
    if name == "local_tags":
        from app.metadata.local_tag_worker import run_one as worker
        return worker()
    if name == "alpha":
        from app.media.alpha_backfill import run_one as worker
        return worker(root)
    if name == "email":
        from app.accounts.email_auth import run_one as worker
        return worker()
    if name == "rebuild":
        from app.maintenance.maintenance import run_rebuild as worker
        return worker(root)
    if name == "storage":
        from app.storage.storage_migration import run_one as worker
        return worker(root)
    if name == "import":
        from app.maintenance.directory_import_worker import run_one as worker
        return worker()
    if name == "background_removal":
        from app.media.background_worker import run_one as worker
        return worker()
    raise ValueError(f"Unknown worker queue: {name}")


def poll_once(root, queue, cursor, failures=None):
    names = QUEUE_GROUPS[queue]
    failures = failures if failures is not None else {}
    for offset in range(len(names)):
        index = (cursor + offset) % len(names)
        name = names[index]
        if failures.get(name, 0) > time.monotonic():
            continue
        try:
            worked = run_one_queue(root, name)
        except Exception:
            failures[name] = time.monotonic() + 5
            log.exception("Gallery %s queue unavailable; retrying after five seconds", name)
            continue
        failures.pop(name, None)
        if worked:
            return True, (index + 1) % len(names)
    return False, (cursor + 1) % len(names)


def run(queue="all", stop_event=None):
    if queue not in QUEUE_GROUPS:
        raise ValueError(f"Unknown worker group: {queue}")
    logging.basicConfig(level=logging.INFO)
    heartbeat = resource_dirs()["cache"] / "worker-heartbeat"
    heartbeat.parent.mkdir(parents=True, exist_ok=True)
    last_heartbeat = 0.0
    cursor = 0
    failures = {}
    while stop_event is None or not stop_event.is_set():
        try:
            if time.monotonic() - last_heartbeat >= 15:
                heartbeat.touch()
                (heartbeat.parent / f"worker-heartbeat-{queue}").touch()
                last_heartbeat = time.monotonic()
            worked, cursor = poll_once(config.config["data_dir"], queue, cursor, failures)
            if not worked:
                if stop_event is None:
                    time.sleep(1)
                else:
                    stop_event.wait(1)
        except Exception:
            log.exception("Gallery worker queue unavailable; retrying in five seconds")
            if stop_event is None:
                time.sleep(5)
            else:
                stop_event.wait(5)
