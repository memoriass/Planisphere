"""Explicit model installation, never invoked by Web or worker startup."""
import hashlib
import os
from pathlib import Path
import requests
import config.runtime
from app.media.background_model import MODEL_SHA256, MODEL_SIZE, MODEL_URL, model_path

target = model_path()
target.parent.mkdir(parents=True, exist_ok=True)
if target.exists():
    raise SystemExit('Model exists; verify it instead of overwriting.')
partial = target.with_suffix('.download')
digest = hashlib.sha256()
size = 0
created = False
try:
    with requests.get(MODEL_URL, stream=True, timeout=(20, 120)) as response:
        response.raise_for_status()
        with partial.open('xb') as output:
            created = True
            for block in response.iter_content(1024 * 1024):
                if block:
                    output.write(block)
                    digest.update(block)
                    size += len(block)
    if size != MODEL_SIZE or digest.hexdigest() != MODEL_SHA256:
        raise RuntimeError('Downloaded model failed SHA-256 or size verification.')
    os.replace(partial, target)
    print('Verified background removal model installed.')
finally:
    if created:
        partial.unlink(missing_ok=True)
