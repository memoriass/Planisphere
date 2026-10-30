"""Create a NEW instance configuration; never rotate an existing secret or run DDL."""
import argparse
import json
import os
from pathlib import Path
import secrets

from sqlalchemy.engine import make_url
from config.validation import validate_secret


def configure_instance(root, database_url):
    root = Path(root).expanduser()
    if not root.is_absolute() or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        raise ValueError('Use a new or empty absolute instance directory. Existing instances are never overwritten.')
    url = make_url(database_url)
    if url.get_backend_name() != 'postgresql' or not url.host or not url.database or not url.username:
        raise ValueError('An explicit PostgreSQL URL is required in GALLERY_DATABASE_URL.')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    for name in ('config', 'storage', 'models', 'tmp', 'cache', 'logs', 'backups', 'imports'):
        (root / name).mkdir(mode=0o700)
    secret = secrets.token_urlsafe(48)
    validate_secret(secret)
    settings = {'gallery_managed_database': True,
                'database': url.render_as_string(hide_password=False),
                'secret': secret, 'data_dir': str(root / 'storage'),
                'gallery_import_roots': [str(root / 'imports')]}
    path = root / 'config' / 'gallery.yaml'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as target:
        json.dump(settings, target, indent=2)
        target.write('\n')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--instance', required=True)
    parser.add_argument('--confirm-new-instance', action='store_true')
    args = parser.parse_args()
    if not args.confirm_new_instance:
        parser.error('Review the target and supply --confirm-new-instance; no files were written.')
    try:
        path = configure_instance(args.instance, os.environ['GALLERY_DATABASE_URL'])
    except (KeyError, ValueError, OSError):
        raise SystemExit('Cannot configure instance. Check the NEW absolute path and GALLERY_DATABASE_URL; existing data was not overwritten.') from None
    print(f'New configuration created: {path}. Database initialization is a separate explicit step.')


if __name__ == '__main__':
    main()
