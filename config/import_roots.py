"""Server-local import access is opt-in and rechecked during job execution."""
import json
import os
from pathlib import Path


def require_import_root(source):
    # JSON avoids platform-dependent separators in Windows drive letters.
    from szurubooru import config
    raw = os.environ.get('GALLERY_IMPORT_ROOTS')
    try:
        roots = json.loads(raw) if raw is not None else config.config.get('gallery_import_roots', [])
        if not isinstance(roots, list) or any(not isinstance(p, str) or not Path(p).is_absolute() for p in roots):
            raise ValueError()
        source = Path(source)
        resolved = source.resolve(strict=True)
        # Reject symlink/junction ancestors, including an allowed root changed
        # after scan. The same check runs for queued jobs before each batch.
        if any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())
               for p in (source, *source.parents)):
            raise ValueError()
        for root in roots:
            try:
                base = Path(root).resolve(strict=True)
            except OSError:
                continue
            if resolved.is_relative_to(base):
                return resolved
    except (ValueError, TypeError, OSError):
        pass
    raise ValueError('来源目录不在允许的导入范围内，请管理员配置 gallery_import_roots。')
