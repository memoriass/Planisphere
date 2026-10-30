"""One CLI implementation shared by module, root script, and console entry points."""
import argparse
import json
import os


def main(argv=None):
    import config.runtime  # Apply Gallery overrides before the shared DB engine is imported.
    from szurubooru import db, config
    from database.migrations import require_current, upgrade

    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "upgrade", "serve", "worker", "doctor", "bootstrap-token",
                                            "migrate-resources"])
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--queue", choices=["all", "general", "analysis", "metadata", "local-tags", "import", "thumbnail", "background-removal"], default="all")
    parser.add_argument("--target")
    parser.add_argument("--backup-dir")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-stopped", action="store_true")
    args = parser.parse_args(argv)
    if args.command in ("init", "upgrade"):
        if not (config.config.get("gallery_poc") or config.config.get("gallery_managed_database") or
                os.environ.get("GALLERY_MANAGED_DATABASE") == "true"):
            raise SystemExit("Schema changes require an explicitly managed Gallery database.")
        version = upgrade(db._engine, initialize=args.command == "init")
        print(f"Gallery schema version {version} is ready.")
    elif args.command == "doctor":
        from config.diagnostics import doctor
        report = doctor(db._engine)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["database"]["status"] != "ready" or report["storage"]["status"] != "ready":
            raise SystemExit(1)
    elif args.command == "bootstrap-token":
        from app.accounts.bootstrap import issue
        require_current(db._engine)
        try:
            token = issue(db._engine)
        except RuntimeError as error:
            raise SystemExit(str(error)) from None
        print("Local first-administrator token (valid for one hour; shown once):")
        print(token)
    elif args.command == "migrate-resources":
        if not args.target or not args.backup_dir:
            parser.error("migrate-resources requires --target and --backup-dir")
        require_current(db._engine)
        from app.maintenance.resource_migration import migrate
        report = migrate(args.target, args.backup_dir, execute=args.execute,
                         confirm_stopped=args.confirm_stopped)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == "worker":
        from config.logging import configure
        configure()
        require_current(db._engine)
        from workers.runner import run
        if args.queue == 'background-removal':
            import sqlalchemy as sa
            with db._engine.connect() as guard:
                if not guard.scalar(sa.text('SELECT pg_try_advisory_lock(78126, 2)')):
                    raise SystemExit('Background removal worker is already running.')
                try:
                    run(args.queue)
                finally:
                    guard.execute(sa.text('SELECT pg_advisory_unlock(78126, 2)'))
        else:
            run(args.queue)
    else:
        from config.logging import configure
        configure()
        from waitress import serve
        from routes.web import create_app
        serve(create_app(), host=args.host, port=args.port, threads=8,
              # Maximum configured 200 MiB batch plus multipart envelope; Flask enforces per-route limits.
              max_request_body_size=202 * 1024**2, clear_untrusted_proxy_headers=False)


if __name__ == "__main__":
    main()
