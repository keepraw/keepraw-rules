"""Private routing drafts, versioned releases and revocable client links."""
import asyncio
import base64
import re
import secrets
import time

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import Field, ValidationError

from routing import (GFW_URL, Library, Model, Plan, decode_library, desktop_files,
                     inspect_rules, lookup, loon_files, parse_library)

CLIENTS = {"loon": ["profile.lcf", "nodes"], "v2rayn": ["nodes", "browser.json", "routes.json"],
           "zeroomega": ["switchy.txt"]}
LOON_BASE = "https://example.invalid/s/loon/TOKEN"


def init_publications(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS routing_state (
            id INTEGER PRIMARY KEY CHECK(id=1),
            revision INTEGER NOT NULL DEFAULT 0,
            draft BLOB,
            library BLOB,
            checked INTEGER,
            failed INTEGER,
            pc_nodes BLOB,
            pc_count INTEGER NOT NULL DEFAULT 0,
            pc_skipped INTEGER NOT NULL DEFAULT 0
        );
        INSERT OR IGNORE INTO routing_state(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS routing_history (
            version INTEGER PRIMARY KEY AUTOINCREMENT,
            created INTEGER NOT NULL,
            settings BLOB NOT NULL,
            count INTEGER NOT NULL,
            automatic INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS routing_files (
            client TEXT NOT NULL,
            path TEXT NOT NULL,
            content BLOB NOT NULL,
            PRIMARY KEY(client, path)
        );
        CREATE TABLE IF NOT EXISTS client_keys (
            client TEXT PRIMARY KEY,
            secret BLOB NOT NULL
        );
    """)


def encode_pc_nodes(raw: str, total: int):
    # Accept only native share links produced by Sub-Store. In particular
    # never publish subscription URLs, error bodies or nested profiles.
    entries = [line.strip() for line in raw.splitlines() if line.strip()]
    if not entries or len(entries) > total:
        raise ValueError("Invalid URI output")
    supported = []
    for entry in entries:
        if not re.fullmatch(r"[a-z0-9+.-]+://[^\s\x00-\x1f]+", entry, re.I):
            raise ValueError("Invalid URI entry")
        if entry.partition(":")[0].lower() in {
                "ss", "trojan", "vmess", "vless", "hysteria2", "hy2", "tuic",
                "wireguard", "socks", "anytls"}:
            supported.append(entry)
    if not supported:
        raise ValueError("No compatible nodes")
    return base64.b64encode("\n".join(supported).encode()).decode(), len(supported)


async def fetch_library():
    data = bytearray()
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        async with client.stream("GET", GFW_URL) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 2_000_000:
                    raise ValueError("规则库过大")
    return decode_library(bytes(data))


def compile_plan(plan, library):
    rules, warnings = inspect_rules(plan)
    if plan.gfw and not library:
        raise HTTPException(409, "请先更新 GFWList，或取消启用")
    lib = parse_library(library) if plan.gfw else Library([], [], [])
    pc = desktop_files(plan, lib, rules)
    files = {"loon": loon_files(plan, lib, rules, LOON_BASE),
             "v2rayn": {name: pc[name] for name in ("browser.json", "routes.json")},
             "zeroomega": {"switchy.txt": pc["switchy.txt"]}}
    used = {r.desktop or r.target for r in rules} | {plan.desktop_default}
    if plan.gfw:
        used.add(plan.gfw_target)
    for group in plan.groups:
        if group.key in used and group.key != "overseas" and not group.pc_alias:
            warnings.append(f"{group.name} 未指定 v2rayN 别名，电脑将使用当前代理")
    if any((r.desktop or r.target) == "reject" for r in rules):
        warnings.append("ZeroOmega 将拦截请求转交本机代理，需启用相应的 v2rayN 路由规则")
    return files, warnings, lib


class Edit(Model):
    revision: int
    plan: dict


class Revision(Model):
    revision: int


class Query(Model):
    plan: dict
    domain: str = Field(max_length=256)


def validate(plan):
    try:
        return Plan.model_validate(plan)
    except ValidationError as e:
        problem = e.errors(include_input=False)[0]
        path = ".".join(str(key) for key in problem["loc"])
        message = problem["msg"].removeprefix("Value error, ")
        raise HTTPException(422, f"{path} {message}".strip()) from None


def check_revision(actual, expected):
    if actual != expected:
        raise HTTPException(409, "另一端已修改草稿，请重新载入后再操作")


def lock_revision(db, revision):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT * FROM routing_state").fetchone()
    check_revision(row["revision"], revision)
    return row


class Publications:
    def __init__(self, connect, seal, read, decrypt_feed, base):
        self.decrypt_feed = decrypt_feed
        self.connect, self.seal, self.read, self.base = connect, seal, read, base
        self.fetch_lock = asyncio.Lock()

    def key(self, db, client):
        row = db.execute("SELECT secret FROM client_keys WHERE client=?", (client,)).fetchone()
        return self.read(row[0]) if row else None

    def rotate(self, db, client):
        db.execute("INSERT OR REPLACE INTO client_keys VALUES(?,?)",
                   (client, self.seal(secrets.token_urlsafe(36))))

    def save_release(self, db, plan, files, automatic=False):
        # No token is embedded in persisted files. Resolve the current domain
        # and scoped key on download, including after a restore or rotation.
        for client in CLIENTS:
            if not self.key(db, client):
                self.rotate(db, client)
        db.execute("DELETE FROM routing_files")
        for client, paths in files.items():
            db.executemany("INSERT INTO routing_files VALUES(?,?,?)",
                           [(client, name, self.seal(body)) for name, body in paths.items()])
        db.execute("INSERT INTO routing_history(created, settings, count, automatic) VALUES(?,?,?,?)",
                   (int(time.time()), self.seal(plan.model_dump()), len(plan.rules), automatic))
        db.execute("DELETE FROM routing_history WHERE version NOT IN "
                   "(SELECT version FROM routing_history ORDER BY version DESC LIMIT 20)")

    def library(self, row):
        return self.read(row["library"]) if row["library"] else ""

    def scheduled(self):
        with self.connect() as db:
            row = db.execute("SELECT settings FROM routing_history ORDER BY version DESC LIMIT 1").fetchone()
            return bool(row and self.read(row[0])["gfw"])

    async def refresh(self, *, revision=None, automatic=False):
        if self.fetch_lock.locked():
            raise HTTPException(409, "规则库正在更新")
        async with self.fetch_lock:
            if not automatic:
                with self.connect() as db:
                    check_revision(db.execute("SELECT revision FROM routing_state").fetchone()[0], revision)
            try:
                async with asyncio.timeout(35):
                    content = await fetch_library()
            except (httpx.HTTPError, ValueError, TimeoutError):
                with self.connect() as db:
                    db.execute("UPDATE routing_state SET failed=?", (int(time.time()),))
                raise HTTPException(502, "更新失败，已保留原规则库和发布版本") from None
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM routing_state").fetchone()
                if not automatic:
                    check_revision(row["revision"], revision)
                previous = self.library(row)
                if previous and content != previous:
                    old = parse_library(previous)
                    if len(parse_library(content).domains) < len(old.domains) // 2:
                        raise HTTPException(502, "规则库条目异常减少，保留旧版")
                # Never publish a draft during the scheduled refresh.
                if automatic:
                    active = db.execute("SELECT settings FROM routing_history ORDER BY version DESC LIMIT 1").fetchone()
                    if active:
                        plan = Plan.model_validate(self.read(active[0]))
                        if plan.gfw:
                            files, _, _ = compile_plan(plan, content)
                            existing = db.execute("SELECT content FROM routing_files WHERE client='zeroomega'").fetchone()
                            if not existing or self.read(existing[0]) != files["zeroomega"]["switchy.txt"]:
                                self.save_release(db, plan, files, automatic=True)
                updated = row["revision"] + int(previous != content)
                db.execute("UPDATE routing_state SET library=?, checked=?, failed=NULL, revision=?",
                           (self.seal(content), int(time.time()), updated))
        return {"ok": True, "revision": updated}

    def state(self):
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM routing_state").fetchone()
            history = [dict(r) for r in db.execute(
                "SELECT version,created,count,automatic FROM routing_history ORDER BY version DESC")]
            links = {}
            for client, names in CLIENTS.items():
                key = self.key(db, client)
                if key:
                    links[client] = {name: f"{self.base}/s/{client}/{key}/{name}" for name in names}
            plan = Plan.model_validate(self.read(row["draft"])) if row["draft"] else Plan()
            library = self.library(row)
            active = db.execute("SELECT settings FROM routing_history ORDER BY version DESC LIMIT 1").fetchone()
            live = db.execute("SELECT content FROM routing_files WHERE path='profile.lcf'").fetchone()
            omega = db.execute("SELECT content FROM routing_files WHERE client='zeroomega'").fetchone()
            published = bool(active and self.read(active[0]) == plan.model_dump())
            if plan.gfw and not library:
                raise HTTPException(409, "规则库尚未就绪")
            files, warnings, lib = compile_plan(plan, library)
            if published and self.read(omega[0]) != files["zeroomega"]["switchy.txt"]:
                published = False
            if live and self.read(live[0]) != files["loon"]["profile.lcf"]:
                warnings.append("主配置已变化，发布后请在 Loon 重新导入完整配置")
            counts = dict(db.execute("SELECT upper(region), count FROM feeds"))
            total = counts.pop("OVERSEAS", 0)
            counts["OTHER"] = max(0, total - sum(counts.values()))
            if not total:
                warnings.append("Loon 完整配置暂无可用节点。仍可发布 v2rayN 路由和 ZeroOmega 规则。")
            else:
                used = {r.target for r in plan.rules if r.enabled} | {plan.loon_default}
                if plan.gfw:
                    used.add(plan.gfw_target)
                for group in plan.groups:
                    if group.key in used and not any(counts.get(tag) for tag in group.regions):
                        warnings.append(f"Loon 的「{group.name}」当前没有可选节点")
        return {"plan": plan, "revision": row["revision"], "history": history, "published": published,
                "links": links, "pc_count": row["pc_count"], "pc_skipped": row["pc_skipped"],
                "checked": row["checked"], "failed": row["failed"], "skipped": lib.skipped,
                "library_count": len(lib.browser), "warnings": warnings, "preview": files}

    def router(self):
        router = APIRouter()

        @router.get("/api/routing")
        def state():
            return self.state()

        @router.put("/api/routing")
        def edit(data: Edit):
            plan = validate(data.plan)
            with self.connect() as db:
                row = lock_revision(db, data.revision)
                compile_plan(plan, self.library(row))
                db.execute("UPDATE routing_state SET draft=?, revision=revision+1",
                           (self.seal(plan.model_dump()),))
            return {"ok": True}

        @router.post("/api/routing/lookup")
        def match(data: Query):
            plan = validate(data.plan)
            with self.connect() as db:
                row = db.execute("SELECT library FROM routing_state").fetchone()
            lib = self.library(row)
            if plan.gfw and not lib:
                raise HTTPException(409, "请先更新 GFWList")
            try:
                return lookup(plan, parse_library(lib) if plan.gfw else Library([], [], []), data.domain)
            except ValueError:
                raise HTTPException(422, "请输入完整域名，不含协议、路径和通配符") from None

        @router.post("/api/routing/library")
        async def refresh(data: Revision):
            return await self.refresh(revision=data.revision)

        @router.post("/api/routing/publish")
        def publish(data: Revision):
            with self.connect() as db:
                row = lock_revision(db, data.revision)
                plan = Plan.model_validate(self.read(row["draft"])) if row["draft"] else Plan()
                files, _, _ = compile_plan(plan, self.library(row))
                self.save_release(db, plan, files)
                db.execute("UPDATE routing_state SET revision=revision+1")
            return {"ok": True}

        @router.post("/api/routing/restore/{version}")
        def restore(version: int, data: Revision):
            with self.connect() as db:
                lock_revision(db, data.revision)
                prev = db.execute("SELECT settings FROM routing_history WHERE version=?", (version,)).fetchone()
                if not prev:
                    raise HTTPException(404, "版本不存在")
                db.execute("UPDATE routing_state SET draft=?, revision=revision+1", (prev[0],))
            return {"ok": True}

        @router.post("/api/routing/rotate/{client}")
        def rotate(client: str, data: Revision):
            with self.connect() as db:
                lock_revision(db, data.revision)
                if client not in CLIENTS or not self.key(db, client):
                    raise HTTPException(404, "请先发布配置")
                self.rotate(db, client)
                db.execute("UPDATE routing_state SET revision=revision+1")
            return {"ok": True}

        @router.api_route("/s/{client}/{token}/{path}", methods=["GET", "HEAD"])
        def download(client: str, token: str, path: str):
            with self.connect() as db:
                db.execute("BEGIN")
                secret = self.key(db, client)
                if not secret or not token.isascii() or not secrets.compare_digest(secret, token):
                    raise HTTPException(404, "Not found")
                if path == "nodes" and client == "loon":
                    row = db.execute("SELECT content FROM feeds WHERE region='overseas' AND count>0").fetchone()
                    if not row:
                        raise HTTPException(503, "No published nodes")
                    # Legacy node feed uses Fernet directly, without compression.
                    body = self.decrypt_feed(row[0])
                elif path == "nodes" and client == "v2rayn":
                    content = db.execute("SELECT pc_nodes FROM routing_state").fetchone()[0]
                    if not content:
                        raise HTTPException(503, "No published nodes")
                    body = self.read(content)
                else:
                    row = db.execute("SELECT content FROM routing_files WHERE client=? AND path=?",
                                     (client, path)).fetchone()
                    if not row:
                        raise HTTPException(404, "Not found")
                    body = self.read(row[0])
                    if client == "loon" and path == "profile.lcf":
                        body = body.replace(LOON_BASE, f"{self.base}/s/loon/{secret}")
            return PlainTextResponse(body, media_type="application/json" if path.endswith(".json") else "text/plain",
                                     headers={"Cache-Control": "private, no-store",
                                              "X-Content-Type-Options": "nosniff"})

        return router
