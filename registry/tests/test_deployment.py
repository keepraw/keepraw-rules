import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read_yaml(relative: str):
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def test_compose_uses_one_loopback_only_deployment():
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    config = read_yaml("compose.yaml")
    assert compose.splitlines()[0] == "name: keepraw-rules"
    assert not any(
        variable in compose
        for variable in (
            "COMPOSE_PROJECT_NAME", "DEPLOYMENT_MODE", "PROXY_TYPE",
            "PROXY_DOCKER_NETWORK", "REGISTRY_HOST_PORT", "SUBSTORE_IMAGE",
        )
    )
    assert config["name"] == "keepraw-rules"
    assert set(config["services"]) == {"sub-store", "registry"}
    registry = config["services"]["registry"]
    substore = config["services"]["sub-store"]
    assert registry["ports"] == ["127.0.0.1:8110:8000"]
    assert "ports" not in substore
    assert substore["image"] == "xream/sub-store:2.44.39"
    assert "networks" not in config
    for service in config["services"].values():
        assert "networks" not in service
        assert "container_name" not in service


def test_compose_keeps_data_environment_and_service_policies():
    services = read_yaml("compose.yaml")["services"]
    registry = services["registry"]
    substore = services["sub-store"]
    assert registry["user"] == "10001:10001"
    assert substore["user"] == "10811:10811"
    assert registry["env_file"] == [".env"]
    assert registry["volumes"] == ["./data/registry:/data", "./registry/entry.py:/app/entry.py:ro"]
    assert "entry:app" in registry["command"]
    assert substore["volumes"] == ["./data/sub-store:/opt/app/data"]
    assert registry["environment"]["SUBSTORE_API"] == (
        "http://sub-store:3000${SUBSTORE_SECRET_PATH}"
    )
    for service in services.values():
        assert service["restart"] == "unless-stopped"
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert service["logging"]["options"] == {"max-size": "10m", "max-file": "3"}


def test_old_deployment_files_and_example_variables_are_removed():
    for relative in (
        "deploy", "Caddyfile", "caddy-sites", "proxy-snippets",
        "install.sh", "update.sh", "upgrade.sh",
    ):
        assert not (ROOT / relative).exists(), relative
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for obsolete in ("caddy-sites/", "proxy-snippets/", "compose.override.yaml"):
        assert obsolete not in ignore
    for local_data in (".env", "data/", "backups/"):
        assert local_data in ignore.splitlines()
    example_lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    variables = {
        line.partition("=")[0]
        for line in example_lines
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }
    assert variables == {
        "DOMAIN", "PUBLIC_BASE_URL", "ADMIN_USER", "ADMIN_HASH", "ADMIN_PROXY_TOKEN",
        "SUBSTORE_SECRET_PATH", "SNAPSHOT_KEY", "FINGERPRINT_KEY",
        "FEED_TOKEN_HK", "FEED_TOKEN_US", "FEED_TOKEN_JP", "FEED_TOKEN_OVERSEAS", "TZ",
    }


def test_setup_keeps_existing_docker_and_requires_host_caddy():
    setup = (ROOT / "setup.sh").read_text(encoding="utf-8")
    assert "docker compose version" in setup
    assert "docker info" in setup
    for prohibited in ("apt-get", "download.docker.com", "systemctl start docker", "systemctl enable"):
        assert prohibited not in setup
    assert "caddy.service" in setup
    assert "is-active" in setup
    assert "host/bootstrap.sh" in setup
    assert "caddy hash-password" in setup
    assert "docker run" not in setup
    assert "find_free_port" not in setup


def test_setup_checks_registry_and_validates_host_config_before_reloading():
    setup = (ROOT / "setup.sh").read_text(encoding="utf-8")
    start = setup.index("docker compose up -d --build")
    assert "http://127.0.0.1:8110/api/status" in setup
    validate = setup.index("caddy validate --config /etc/caddy/Caddyfile")
    reload = setup.index("systemctl reload caddy")
    assert start < validate < reload
    assert "/etc/caddy/sites/keepraw-rules.caddy" in setup
    assert "reverse_proxy 127.0.0.1:8110" in setup
    assert "basic_auth" in setup
    assert "path /manager/session" in setup
    assert "X-Keepraw-Admin login-" in setup
    assert "X-Keepraw-Admin web-" in setup


def test_first_install_and_site_migration_in_temporary_directory(tmp_path):
    sites = tmp_path / "sites"
    sites.mkdir()
    project = tmp_path / "keepraw-rules"
    project.mkdir()
    script = project / "setup.sh"
    setup = (ROOT / "setup.sh").read_text().replace("/etc/caddy/", f"{tmp_path}/")
    setup = setup.replace("/opt/keepraw-rules", str(project))
    owner = project.stat()
    setup = setup.replace("-uid 0 -gid 0", f"-uid {owner.st_uid} -gid {owner.st_gid}")
    (tmp_path / "Caddyfile").write_text("import sites/*.caddy\n")
    # Exercise real environment generation and file moves without touching
    # the host's users, services, network or Caddy configuration.
    script.write_text("""
id() { if [[ $1 == -u ]]; then echo 0; else command id "$@"; fi; }
docker() {
  if [[ $mode == unavailable && $1 == info ]]; then return 1; fi
  case "$*" in
    "compose ps -aq "*) echo "$4" ;;
    "inspect "*sub-store) echo 10811:10811 ;;
    "inspect "*registry) echo 10001:10001 ;;
  esac
  return 0
}
stat() {
  case "$*" in
    "-c %u:%g data/sub-store") if [[ $mode == legacy ]]; then echo 0:0; else echo 10811:10811; fi ;;
    "-c %u:%g data/registry") echo 10001:10001 ;;
    *) command stat "$@" ;;
  esac
}
chown() { return 0; }
chgrp() { return 0; }
curl() { if [[ $1 == -qs ]]; then echo 401; else cat >/dev/null; fi; }
systemctl() { [[ $1 != reload || $mode != fail ]]; }
caddy() {
  case $1 in
    version) echo v2.10.0 ;;
    hash-password) IFS= read -r password && echo 'test-hash' ;;
    validate)
      if [[ $mode == interrupt ]]; then kill -TERM "$$"; fi
      [[ $mode != invalid ]] ;;
  esac
}
mode=$1
""" + setup)
    script.chmod(0o700)

    def install(mode, answers=""):
        return subprocess.run(["bash", str(script), mode], input=answers, text=True,
                              capture_output=True, timeout=10).returncode

    site = sites / "keepraw-rules.caddy"
    old = sites / "loon-vps-cleaner.caddy"
    env = project / ".env"
    assert install("unavailable", "rules.example.org\n\nexample-password\nexample-password\n") != 0
    assert not env.exists()
    assert install("ok", "https://wrong.example\n") != 0
    assert not env.exists()

    # Simulate extracting the GitHub tarball as root with preserved modes.
    registry = project / "registry"
    registry.mkdir()
    files = [script, project / "backup.sh", project / "compose.yaml", registry / "app.py"]
    for directory in (project, registry):
        directory.chmod(0o775)
    for file in files:
        file.touch()
        file.chmod(0o664)
    answers = "rules.example.org\n\nexample-password\nexample-password\n"
    for name in (".git", "data", "backups"):
        marker = project / name
        marker.mkdir()
        marker.chmod(0o755)
        assert install("ok", answers) != 0
        assert project.stat().st_mode & 0o777 == 0o775
        marker.rmdir()

    link = registry / "link"
    link.symlink_to(tmp_path / "Caddyfile")
    assert install("ok", answers) != 0 and project.stat().st_mode & 0o777 == 0o775
    link.unlink()
    link.hardlink_to(script)
    assert install("ok", answers) != 0 and script.stat().st_mode & 0o777 == 0o664
    link.unlink()
    script.chmod(0o666)
    assert install("ok", answers) != 0 and script.stat().st_mode & 0o777 == 0o666
    script.chmod(0o664)
    assert install("ok", answers) == 0
    assert all(d.stat().st_mode & 0o777 == 0o755 for d in (project, registry))
    assert all(f.stat().st_mode & 0o777 == 0o644 for f in files)
    original = env.read_text()
    token = next(line for line in original.splitlines() if line.startswith("ADMIN_PROXY_TOKEN="))
    for invalid in (original.replace(token, ""), original + token + "\n"):
        env.write_text(invalid)
        assert install("ok") != 0 and env.read_text() == invalid
    env.write_text(original)
    project.chmod(0o775)
    assert install("ok") != 0 and project.stat().st_mode & 0o777 == 0o775
    project.chmod(0o755)
    assert install("legacy") != 0
    assert env.read_text() == original
    assert "PUBLIC_BASE_URL=https://rules.example.org" in original
    assert "example-password" not in original and env.stat().st_mode & 0o777 == 0o600
    current = site.read_text()
    assert "@feed path /loon/* /s/*" in current
    assert "@admin path /manager /manager/* /api/* /static/*" in current
    assert "basic_auth {" in current
    import re
    assert "header_up X-Keepraw-Admin " in current
    previous = re.sub(r"    reverse_proxy [^\n]+ \{.*?\n    }", "    reverse_proxy 127.0.0.1:8110", current, flags=re.S)
    site.write_text(previous)
    assert install("ok") != 0 and site.read_text() == previous
    legacy = previous.replace("/loon/* /s/*", "/loon/*")
    site.unlink()
    old.write_text(legacy + "# custom\n")
    assert install("ok") != 0 and not site.exists()
    assert old.read_text().endswith("# custom\n")
    old.write_text(legacy)
    assert install("ok") != 0 and old.read_text() == legacy and not site.exists()
    old.unlink()
    for mode in ("fail", "invalid", "interrupt"):
        assert install(mode) != 0 and not list(sites.iterdir())
        site.write_text(current)
        assert install(mode) != 0 and site.read_text() == current
        site.unlink()
    assert install("ok") == 0 and install("ok") == 0
    assert list(sites.iterdir()) == [site] and site.read_text() == current
    assert env.read_text() == original
    site.write_text("# previous site\n")
    assert install("fail") != 0 and site.read_text() == "# previous site\n"


def test_backup_stops_services_and_archives_only_environment_and_data():
    backup = (ROOT / "backup.sh").read_text(encoding="utf-8")
    tar_lines = [line for line in backup.splitlines() if line.lstrip().startswith('tar ') and '-czf' in line]
    assert len(tar_lines) == 1
    assert tar_lines[0].endswith(' .env data/registry data/sub-store')
    assert 'docker compose stop registry sub-store' in backup
    assert 'docker compose ps --status running --services' in backup
    assert 'docker compose start "${services[@]}"' in backup
    assert 'trap restore EXIT' in backup
    assert 'chmod 600 "$archive"' in backup
    for obsolete in ("compose.override.yaml", "proxy-snippets", "caddy-sites"):
        assert obsolete not in backup


def test_deployment_docs_describe_host_caddy_and_legacy_migration():
    docs = (ROOT / "DEPLOY.md").read_text(encoding="utf-8")
    for phrase in (
        "/opt/keepraw-rules",
        "127.0.0.1:8110",
        "/etc/caddy/sites/keepraw-rules.caddy",
        "DEPLOYMENT_MODE=standalone",
        "COMPOSE_PROJECT_NAME",
        "host.docker.internal",
        "data/registry",
        "data/sub-store",
    ):
        assert phrase in docs
    sections = [
        line.removeprefix("## ").strip()
        for line in docs.splitlines()
        if line.startswith("## ")
    ]
    assert sections == ["基本信息", "首次部署", "升级", "备份", "恢复", "下线"]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "DEPLOY.md" in readme


def test_admin_password_minimum_is_ten_characters_without_complexity_rules():
    setup = (ROOT / "setup.sh").read_text(encoding="utf-8")
    assert "管理员密码（至少 10 位）" in setup
    assert '[ "${#admin_password}" -ge 10 ]' in setup
    assert "at least 16 characters" not in setup
    assert "must include uppercase" not in setup.lower()


def test_dashboard_loads_sections_in_parallel_and_limits_page_size():
    js = (ROOT / "registry/static/app.js").read_text(encoding="utf-8")
    assert "Promise.allSettled([" in js
    assert 'page_size:"40"' in js
    app = (ROOT / "registry/app.py").read_text(encoding="utf-8")
    assert '@app.get("/api/status")\ndef status():' in app
    assert '@app.get("/api/nodes")\ndef list_nodes(' in app


def test_node_list_uses_batched_dom_and_skips_offscreen_paint():
    js = (ROOT / "registry/static/app.js").read_text(encoding="utf-8")
    css = (ROOT / "registry/static/style.css").read_text(encoding="utf-8")
    assert "document.createDocumentFragment()" in js
    assert "$(\"nodes\").append(fragment)" in js
    assert "let nodesLoading = false" in js
    assert '$(\"page-next\").disabled = true' in js
    assert ".node-item{content-visibility:auto" in css
    html = (ROOT / "registry/static/index.html").read_text(encoding="utf-8")
    assert 'id="select-node-page"' in html
    assert 'id="batch-exclude"' in html
    assert "selected = new Set()" in js

def test_proxy_boundary(monkeypatch):
    import runpy
    import secrets
    import sys
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()

    @app.get("/{path:path}")
    def endpoint(path):
        return path

    token = secrets.token_hex(32)
    monkeypatch.setenv("ADMIN_PROXY_TOKEN", token)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://rules.example.test")
    monkeypatch.setitem(sys.modules, "app", SimpleNamespace(app=app))
    namespace = runpy.run_path(str(ROOT / "registry/entry.py"))
    with TestClient(app) as client:
        assert client.get("/api/feeds").status_code == 401
        assert client.post("/api/sync", headers={"X-Keepraw-Admin": "wrong"}).status_code == 401
        login = client.get("/manager/", headers={"X-Keepraw-Admin": "web-" + token})
        assert login.status_code == 200 and 'autocomplete="username"' in login.text
        assert client.get("/static/login.js", headers={"X-Keepraw-Admin": "web-" + token}).status_code == 200
        assert client.get("/manager/", headers={"X-Keepraw-Admin": "web-" + token}).status_code == 200
        assert client.post("/manager/session", headers={"X-Keepraw-Admin": "login-" + token, "Origin": "https://rules.example.test"}).status_code == 204
        session = client.cookies.get("__Host-keepraw-session")
        assert session
        assert client.get("/api/status", headers={"X-Keepraw-Admin": "web-" + token}).status_code == 401
        cookies = {"__Host-keepraw-session": session}
        assert client.get("/api/status", headers={"X-Keepraw-Admin": "web-" + token}, cookies=cookies).status_code == 200
        assert client.post("/manager/logout", headers={"X-Keepraw-Admin": "web-" + token, "Origin": "https://rules.example.test"}, cookies=cookies, follow_redirects=False).status_code == 303
        assert client.get("/api/status", headers={"X-Keepraw-Admin": "web-" + token}).status_code == 401
        assert client.get("/loon/a/b").status_code == 200
        assert client.get("/s/a/b/c").status_code == 200
