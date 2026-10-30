"""Build a reviewable source-tree release without private instance data."""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ('app', 'config', 'database', 'routes', 'workers', 'docs', 'tests',
               'scripts', 'deploy/linux', 'frontend/src', 'frontend/public', 'frontend/dist',
               'server/szurubooru')
FILES = ('README.md', 'ARCHITECTURE.md', 'LICENSE.md', 'NOTICE.md', 'CHANGELOG.md', 'main.py', 'pyproject.toml', 'uv.lock',
         '.gitignore', '.gitattributes', 'frontend/ARCHITECTURE.md',
         'server/config.yaml.dist', 'frontend/package.json', 'frontend/package-lock.json',
         'frontend/index.html', 'frontend/vite.config.js', 'frontend/tsconfig.json')
EXCLUDED = {'__pycache__', '.pytest_cache', '.git', '.runtime', '.venv', 'node_modules', '.env'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    target = Path(args.output).resolve()
    checksum = target.with_suffix(target.suffix + '.sha256')
    if target.exists() or checksum.exists() or any(target.is_relative_to(ROOT / name) for name in DIRECTORIES):
        parser.error('Use a new archive path outside the packaged directories.')
    if not (ROOT / 'frontend/dist/index.html').is_file():
        parser.error('Build the frontend before packaging.')
    paths = {ROOT / name for name in FILES}
    for name in DIRECTORIES:
        paths.update(p for p in (ROOT / name).rglob('*') if p.is_file())
    paths = sorted(p for p in paths if not set(p.relative_to(ROOT).parts) & EXCLUDED
                   and p.suffix not in ('.pyc', '.tsbuildinfo') and p.name != 'config.yaml')
    migrations = ast.parse((ROOT / 'database/migration_steps.py').read_text(encoding='utf-8'))
    schema = next(ast.literal_eval(node.value) for node in migrations.body if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == 'VERSION' for target in node.targets))
    manifest = {'createdAt': datetime.now(timezone.utc).isoformat(), 'files': {},
                'format': 'planisphere-source-tree-v1', 'schema': schema}
    for key, command in [('gitHead', ['git', 'rev-parse', 'HEAD']), ('gitStatus', ['git', 'status', '--porcelain'])]:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        manifest[key] = result.stdout.strip() if result.returncode == 0 else 'unavailable'
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, 'x:gz') as archive:
        for path in paths:
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f'Required release file is missing or a link: {path.relative_to(ROOT)}')
            data = path.read_bytes()
            relative = path.relative_to(ROOT).as_posix()
            manifest['files'][relative] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
            entry = tarfile.TarInfo(relative)
            entry.size = len(data)
            entry.mode = 0o755 if path.suffix == '.sh' else 0o644
            archive.addfile(entry, io.BytesIO(data))
        data = json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8')
        entry = tarfile.TarInfo('RELEASE-MANIFEST.json')
        entry.size = len(data)
        archive.addfile(entry, io.BytesIO(data))
    with target.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    with checksum.open('x', encoding='ascii') as output:
        output.write(f'{digest}  {target.name}\n')
    print(f'Release: {target}\nSHA-256: {digest}\nSource snapshot recorded; this does not commit or publish Git changes.')


if __name__ == '__main__':
    main()
