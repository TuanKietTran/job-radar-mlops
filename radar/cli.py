"""Command-line interface for Project Radar.

Usage: ``python -m radar <command>``

Commands: migrate, serve, worker, discover, rank, demo, status, auth, sources.

Only stdlib plus ``radar.db`` / ``radar.config`` are imported at module
load; every other module (API, runtime, connectors, workflows) is imported
lazily inside its command, so ``migrate`` / ``status`` / ``rank`` keep
working while other helpers land. Nothing here performs a real submission:
demo runs with ``LLM_PROVIDER=mock`` and the mock submission adapter.
"""
from __future__ import annotations

import argparse
import getpass
import inspect
import os
import sqlite3
import sys
import threading
import time
from typing import Any

from .config import load_settings
from .db import connect, migrate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="radar", description="Project Radar CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="Apply pending migrations to the Radar database.")
    serve = sub.add_parser("serve", help="Serve the FastAPI app with uvicorn.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    worker = sub.add_parser("worker", help="Run the agent runtime worker loop.")
    worker.add_argument("--workers", type=int, default=None)
    discover = sub.add_parser("discover", help="Fetch due sources or one source.")
    discover.add_argument("--source", default=None, help="Source id to run.")
    discover.add_argument("--due", action="store_true", help="Run all due sources.")
    rank = sub.add_parser("rank", help="List opportunities, best first.")
    rank.add_argument("--limit", type=int, default=20)
    demo = sub.add_parser("demo", help="Migrate, seed demo data, run one mock acquire workflow.")
    demo.add_argument("--db", default=None, help="Database path for the demo run.")
    demo.add_argument("--provider", default=None, help="LLM provider for the demo run (default: mock).")
    sub.add_parser("status", help="Show database and settings status.")
    sources = sub.add_parser("sources", help="Manage connector sources.")
    sources_sub = sources.add_subparsers(dest="sources_command", required=True)
    sources_sub.add_parser("seed-live", help="Seed verified-live sources (GitHub bounties only).")
    auth = sub.add_parser("auth", help="Owner authentication helpers.")
    auth_sub = auth.add_subparsers(dest="auth_command", required=True)
    auth_sub.add_parser("hash", help="Prompt for a password and print its encoded hash.")
    return parser


def _conn():
    settings = load_settings()
    return settings, connect(settings.db_path)


def _cmd_migrate(_args: argparse.Namespace) -> int:
    settings, conn = _conn()
    try:
        applied = migrate(conn)
        print(f"Migrated {settings.db_path}: {len(applied)} migration(s) applied.")
        for version in applied:
            print(f"  {version}")
        return 0
    finally:
        conn.close()


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    print(f"Serving Radar API on http://{args.host}:{args.port}")
    uvicorn.run("radar.api.app:create_app", factory=True, host=args.host, port=args.port)
    return 0


def _call_with_conn(fn, conn, settings):
    """Call a runner function, adapting to its signature (conn / db_path / none)."""
    try:
        params = list(inspect.signature(fn).parameters.values())
    except (TypeError, ValueError):
        params = []
    names = [p.name for p in params]
    positional = [p for p in params if p.default is inspect.Parameter.empty and p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
    if not positional:
        return fn()
    first = names[0]
    if first in ("conn", "connection", "db"):
        return fn(conn)
    if first in ("db_path", "path", "database"):
        return fn(settings.db_path)
    return fn(conn)


def _run_due_once(conn, settings) -> Any:
    from radar.connectors.runner import run_due

    return _call_with_conn(run_due, conn, settings)


def _run_expiry_once(conn) -> int:
    from radar.opportunities.expiry import run_expiry

    return run_expiry(conn)


def _cmd_worker(args: argparse.Namespace) -> int:
    from radar.agents.runtime import Runtime

    settings = load_settings()
    workers = args.workers if args.workers is not None else settings.workers
    print(f"Starting Radar worker (workers={workers}, db={settings.db_path}).")
    runtime = Runtime(settings.db_path, workers=workers)
    thread = threading.Thread(target=runtime.start, daemon=True)
    thread.start()
    last_auto_rank = 0.0
    last_autopilot = 0.0
    last_scheduler = 0.0
    try:
        while True:
            try:
                conn = connect(settings.db_path)
                try:
                    result = _run_due_once(conn, settings)
                finally:
                    conn.close()
                if result:
                    print(f"run_due: {result}")
            except Exception as exc:  # connectors not landed yet: keep looping
                print(f"run_due skipped: {exc}", file=sys.stderr)
            if time.monotonic() - last_auto_rank >= 600:
                last_auto_rank = time.monotonic()
                try:
                    from radar.matching.auto import rank_and_notify
                    conn = connect(settings.db_path)
                    try:
                        result = rank_and_notify(conn)
                    finally:
                        conn.close()
                    print(f'auto_rank: {result}')
                except Exception as exc:  # auto-rank must not stop the worker loop
                    print(f'auto_rank skipped: {exc}', file=sys.stderr)
            if time.monotonic() - last_autopilot >= 300:
                last_autopilot = time.monotonic()
                try:
                    from radar.workflows.autopilot import run_autopilot
                    conn = connect(settings.db_path)
                    try:
                        result = run_autopilot(conn)
                    finally:
                        conn.close()
                    print(f'autopilot: {result}')
                except Exception as exc:  # autopilot must not stop the worker loop
                    print(f'autopilot skipped: {exc}', file=sys.stderr)
            try:
                conn = connect(settings.db_path)
                try:
                    expired = _run_expiry_once(conn)
                finally:
                    conn.close()
                if expired:
                    print(f"run_expiry: expired {expired}")
            except Exception as exc:  # expiry must not stop the worker loop
                print(f"run_expiry skipped: {exc}", file=sys.stderr)
            if time.monotonic() - last_scheduler >= 60:
                last_scheduler = time.monotonic()
                try:
                    from radar.scheduler import run_due as run_scheduler_due
                    conn = connect(settings.db_path)
                    try:
                        result = run_scheduler_due(conn)
                    finally:
                        conn.close()
                    print(f'scheduler: {result}')
                except Exception as exc:  # scheduler must not stop the worker loop
                    print(f'scheduler skipped: {exc}', file=sys.stderr)
            time.sleep(60)
    except KeyboardInterrupt:
        print("Stopping Radar worker.")
    finally:
        stop = getattr(runtime, "stop", None)
        if callable(stop):
            stop()
    return 0


def _cmd_discover(args: argparse.Namespace) -> int:
    settings, conn = _conn()
    try:
        if args.source:
            from radar.connectors.runner import run_source

            try:
                result = run_source(conn, args.source)
            except TypeError:
                result = run_source(args.source)
            print(f"discover source {args.source}: {result}")
        else:
            result = _run_due_once(conn, settings)
            print(f"discover due: {result}")
        return 0
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [r[1] for r in rows]


def _cmd_rank(args: argparse.Namespace) -> int:
    _settings, conn = _conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "opportunities" not in tables:
            print("No opportunities found.")
            return 0
        cols = _table_columns(conn, "opportunities")
        order = "created_at DESC" if "created_at" in cols else "rowid DESC"
        if "score" in cols:
            order = "score DESC, " + order
        elif "fit_score" in cols:
            order = "fit_score DESC, " + order
        select_cols = [c for c in ("id", "title", "url", "score", "fit_score", "status", "created_at") if c in cols]
        if not select_cols:
            select_cols = ["id"]
        rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM opportunities ORDER BY {order} LIMIT ?", (args.limit,)).fetchall()
        if not rows:
            print("No opportunities found.")
            return 0
        for row in rows:
            parts = [str(row[c]) for c in select_cols if row[c] is not None]
            print(" | ".join(parts))
        return 0
    finally:
        conn.close()


def _cmd_demo(args: argparse.Namespace) -> int:
    if getattr(args, 'db', None):
        os.environ['RADAR_DB'] = args.db
    if getattr(args, 'provider', None):
        os.environ['LLM_PROVIDER'] = args.provider
    else:
        os.environ.setdefault('LLM_PROVIDER', 'mock')
    settings, conn = _conn()
    try:
        applied = migrate(conn)
        print(f'Demo: migrated {settings.db_path} ({len(applied)} migration(s)).')
        from radar.demo.seed import seed
        counts = seed(conn)
        profile = counts.get('profile')
        portfolio = counts.get('portfolio')
        sources = counts.get('sources')
        sources_total = counts.get('sources_total')
        print(f'Demo seeded: profile={profile} portfolio={portfolio} sources={sources} sources_total={sources_total}.')
        from radar.policy.engine import set_mode
        set_mode(conn, 'ASSISTED')
        print('Demo policy: ASSISTED (drafts allowed, submissions still need your approval).')
        from radar.connectors.runner import run_due
        results = run_due(conn)
        fetched = sum(int(r.get('fetched') or 0) for r in results)
        created = sum(int(r.get('created') or 0) for r in results)
        updated = sum(int(r.get('updated') or 0) for r in results)
        errors = sum(len(r.get('errors') or []) if isinstance(r.get('errors'), list) else int(r.get('errors') or 0) for r in results)
        print(f'Demo discovery: {len(results)} source(s), fetched {fetched}, created {created}, updated {updated}, errors {errors}.')
        from radar.matching.store import rank
        ranked = rank(conn, min_score=0, limit=50)
        print(f'Demo ranked: {len(ranked)} opportunity(s).')
        for item in ranked[:3]:
            title = item.get('title') or item.get('opportunity_title') or item.get('name') or item.get('opportunity_id')
            score = item.get('score')
            print(f'  {score} {title}')
        try:
            from radar.agents import store as agent_store
            from radar.agents.runtime import Runtime
            from radar.db import loads as _loads
            rt = Runtime(conn=conn)
            task = rt.submit(conn, 'Acquire top matches', 'acquire.fanout', {'min_score': 0, 'limit': 3})
            rt.run_until_idle(conn)
            output = agent_store.get_task(conn, task['id'])['output'] or {}
            if isinstance(output, str):
                output = _loads(output)
            proposals = output.get('proposals') or []
            failed = output.get('failed') or []
            proposals_n = len(proposals) if isinstance(proposals, list) else int(proposals)
            failed_n = len(failed) if isinstance(failed, list) else int(failed)
            agents_n = conn.execute('SELECT COUNT(*) FROM agents').fetchone()[0]
            rows = conn.execute('SELECT status, COUNT(*) FROM tasks GROUP BY status').fetchall()
            status_text = ', '.join(f'{s}: {n}' for s, n in rows)
            print(f'Demo agents: {agents_n} agent(s), tasks {status_text}; proposals drafted {proposals_n}, failed {failed_n}.')
        except Exception as exc:
            print(f'Demo agent run skipped: {exc}')
        try:
            from radar.workflows import engine
            import radar.workflows.pipeline  # noqa: F401  (registers the acquire kind)
            workflow_id = engine.start(conn, 'acquire', {'adapter': 'mock'})
            result = engine.run(conn, workflow_id)
            status = result.get('status') if isinstance(result, dict) else result
            print(f'Demo acquire workflow {workflow_id}: {status}')
        except Exception as exc:
            print(f'Demo acquire workflow skipped (simulated): {exc}')
        from radar import gateway
        provider = gateway.get_gateway().provider_name
        print(f'Gateway provider: {provider}.')
        if provider == 'mock':
            print('Mock output is placeholder text, not a real proposal. Nothing was submitted.')
        return 0
    finally:
        conn.close()


def _cmd_sources(args: argparse.Namespace) -> int:
    if args.sources_command == "seed-live":
        return _cmd_sources_seed_live(args)
    raise AssertionError(f"unknown sources command: {args.sources_command}")


def _cmd_sources_seed_live(_args: argparse.Namespace) -> int:
    from radar.connectors.live_seed import seed_live

    settings, conn = _conn()
    try:
        migrate(conn)
        sources = seed_live(conn)
        for source in sources:
            print(f"Live source: {source.get('name')} ({source.get('kind')}) id={source.get('id')}")
        print(f"Live sources: {len(sources)} source(s).")
        return 0
    finally:
        conn.close()


def _cmd_status(_args: argparse.Namespace) -> int:
    settings, conn = _conn()
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        print(f"db: {settings.db_path}")
        print(f"llm_provider: {settings.llm_provider} (allow_fallback={settings.llm_allow_fallback})")
        print(f"workers: {settings.workers} fixture_mode={settings.radar_fixture_mode} real_submissions={settings.radar_allow_real_submissions}")
        for table in tables:
            if table.startswith("sqlite_") or table == "schema_migrations":
                continue
            try:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                count = "?"
            print(f"{table}: {count}")
        try:
            applied = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
            print(f"migrations applied: {len(applied)}")
        except sqlite3.Error:
            print("migrations applied: 0 (not migrated)")
        return 0
    finally:
        conn.close()


def _cmd_auth_hash(_args: argparse.Namespace) -> int:
    from radar.auth import hash_password

    password = getpass.getpass("Password: ")
    if not password:
        print("Empty password refused.", file=sys.stderr)
        return 1
    print(hash_password(password))
    return 0


def _cmd_auth(args: argparse.Namespace) -> int:
    if args.auth_command == "hash":
        return _cmd_auth_hash(args)
    raise AssertionError(f"unknown auth command: {args.auth_command}")


_COMMANDS = {
    "auth": _cmd_auth,
    "migrate": _cmd_migrate,
    "serve": _cmd_serve,
    "worker": _cmd_worker,
    "discover": _cmd_discover,
    "rank": _cmd_rank,
    "demo": _cmd_demo,
    "status": _cmd_status,
    "sources": _cmd_sources,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return _COMMANDS[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
