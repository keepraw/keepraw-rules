import asyncio
import base64
import json
import sys
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_app import client, node
import publications
from publications import compile_plan, encode_pc_nodes
from routing import Plan, decode_library, inspect_rules, lookup, parse_library


LIST = """[AutoProxy 0.2.9]
! synthetic list
||example.org
@@||cdn.example.org
|https://news.example.com/page
/abc[0-9]/
||mail.example.net
"""
RULES = [
    {"pattern": "A.CDN.EXAMPLE.ORG.", "target": "us", "desktop": "direct"},
    {"pattern": "*.cdn.example.org", "target": "jp"},
    {"pattern": "*.example.test", "target": "direct"},
    {"pattern": "hidden.example.test", "target": "us"},
    {"pattern": "example.biz", "target": "reject", "enabled": False},
]


def get_state(c):
    response = c.get("/api/routing")
    assert response.status_code == 200
    return response.json()


def edit(c, plan):
    result = c.put("/api/routing", json={"plan": plan, "revision": get_state(c)["revision"]})
    assert result.status_code == 200


def publish(c):
    result = c.post("/api/routing/publish", json={"revision": get_state(c)["revision"]})
    assert result.status_code == 200
    return get_state(c)["links"]


def test_domain_order_normalization_and_projection():
    plan = Plan(rules=RULES, gfw=True)
    plan.groups[1].name = "美区"
    plan.groups[2].pc_alias = "My Japan"
    files, warnings, lib = compile_plan(plan, LIST)
    assert len(warnings) == 1 and "第 3 条" in warnings[0]
    assert len(lib.browser) == 5 and lib.skipped == 2
    assert lookup(plan, lib, "A.cdn.example.org")["desktop"] == "direct"
    assert lookup(plan, lib, "cdn.example.org")["desktop"] == "jp"
    assert lookup(plan, lib, "a.b.cdn.example.org")["loon"] == "jp"
    assert lookup(plan, lib, "unrelatedexample.org")["desktop"] == "direct"
    assert lookup(plan, lib, "example.org")["desktop"] == "overseas"
    assert lookup(plan, lib, "example.biz")["loon"] == "overseas"
    assert lookup(Plan(), lib, "cdn.example.org")["loon"] == "direct"
    omega = files["zeroomega"]["switchy.txt"]
    assert omega.startswith("[SwitchyOmega Conditions]\n!HostWildcardCondition: a.cdn.example.org\n")
    assert omega.index("HostWildcardCondition: *.cdn.example.org") < omega.index("!HostWildcardCondition: *.cdn.example.org")
    assert "UrlWildcardCondition: https://news.example.com/page*" in omega
    assert "UrlRegexCondition: abc[0-9]" in omega
    assert "hidden.example.test" not in omega
    assert "example.biz" not in omega
    profile = files["loon"]["profile.lcf"]
    assert "DOMAIN,a.cdn.example.org,美区" in profile
    assert "DOMAIN-SUFFIX,cdn.example.org\n" in files["loon"]["personal-jp"]
    assert profile.index("personal-jp,") < profile.index("exceptions,") < profile.index("/gfw,")
    assert "news.example.com" not in profile
    rows = json.loads(files["v2rayn"]["routes.json"])
    assert rows[0]["domain"] == ["full:a.cdn.example.org"] and rows[0]["outboundTag"] == "direct"
    assert rows[1]["domain"] == ["domain:cdn.example.org"] and rows[1]["outboundTag"] == "My Japan"
    assert rows[-1]["outboundTag"] == "direct"
    browser = json.loads(files["v2rayn"]["browser.json"])
    assert browser[1] == rows[1] and browser[-1]["outboundTag"] == "proxy"
    assert not any(r["remarks"].startswith("GFWList") for r in browser)


def test_browser_routes_keep_proxy_selected_by_extension():
    plan = Plan(gfw=True, gfw_target="jp", rules=[{"pattern": "example.biz", "target": "reject"}])
    plan.groups[2].pc_alias = "Test JP"
    files, _, _ = compile_plan(plan, LIST)
    browser = json.loads(files["v2rayn"]["browser.json"])
    assert [r["outboundTag"] for r in browser] == ["block", "Test JP"]
    plan.desktop_default = "overseas"
    files, _, _ = compile_plan(plan, LIST)
    browser = json.loads(files["v2rayn"]["browser.json"])
    assert [r["outboundTag"] for r in browser] == ["block", "Test JP", "proxy"]
    assert "domain:example.org" in browser[1]["domain"]


def test_wildcard_and_exact_are_distinct():
    plan = Plan(rules=[{"pattern": "example.org", "target": "direct"},
                       {"pattern": "*.example.org", "target": "us"}], desktop_default="overseas")
    rules, warnings = inspect_rules(plan)
    assert len(rules) == 2 and not warnings
    files, _, lib = compile_plan(plan, "")
    assert "DOMAIN,example.org,DIRECT" in files["loon"]["profile.lcf"]
    assert lookup(plan, lib, "example.org")["loon"] == "direct"
    assert lookup(plan, lib, "sub.example.org")["loon"] == "us"
    assert files["zeroomega"]["switchy.txt"].endswith("\n*\n")


@pytest.mark.parametrize("pattern", ["bad", "bad.com/path", "*.foo.com\n[Rule]", "a..org",
                                      "https://a.example", "s*.example", "127.0.0.1", "x.org:90"])
def test_invalid_domains(pattern):
    with pytest.raises(ValidationError):
        Plan(rules=[dict(pattern=pattern, target="us")])


def test_library_validation_and_extra_rules():
    encoded = base64.b64encode(LIST.encode())
    assert decode_library(encoded) == LIST
    for text in [b"html", base64.b64encode(b"bad"), base64.b64encode(b"[AutoProxy]\n! none")]:
        with pytest.raises(ValueError):
            decode_library(text)
    assert parse_library(LIST).exceptions == ["cdn.example.org"]


def test_route_only_publication_without_airport_or_nodes(client):
    c, _, fake = client
    assert c.get("/api/sources").json() == []
    links = publish(c)
    pc = links["v2rayn"]
    assert c.get(pc["nodes"]).status_code == 503
    assert c.get(links["loon"]["nodes"]).status_code == 503
    assert [r["outboundTag"] for r in c.get(pc["browser.json"]).json()] == ["proxy"]
    assert [r["outboundTag"] for r in c.get(pc["routes.json"]).json()] == ["direct"]
    edit(c, {"rules": [{"pattern": "*.example.org", "target": "overseas"}]})
    assert publish(c) == links
    for path in ("browser.json", "routes.json"):
        response = c.get(pc[path])
        assert response.status_code == 200
        rule = response.json()[0]
        assert rule["domain"] == ["domain:example.org"] and rule["outboundTag"] == "proxy"
    assert "HostWildcardCondition: *.example.org" in c.get(links["zeroomega"]["switchy.txt"]).text
    assert not fake.subs and c.get(pc["nodes"]).status_code == 503


def test_publication_is_explicit_tokens_are_scoped_and_reversible(client):
    c, module, _ = client
    original = get_state(c)
    assert not original["links"] and not original["history"]
    edit(c, {"rules": RULES})
    assert not get_state(c)["links"]
    links = publish(c)
    profile = links["loon"]["profile.lcf"]
    body = c.get(profile)
    assert links["loon"]["nodes"] in body.text
    assert "TOKEN" not in body.text and module.FEED_TOKENS["overseas"] not in body.text
    assert body.headers["cache-control"] == "private, no-store"
    assert c.get(links["loon"]["nodes"]).status_code == 503
    routes = links["v2rayn"]["routes.json"]
    browser = links["zeroomega"]["switchy.txt"]
    assert c.head(routes).status_code == 200
    assert c.get(browser.replace("switchy.txt", "nodes")).status_code == 404
    assert c.get(routes.replace(routes.split("/")[-2], browser.split("/")[-2])).status_code == 404
    assert c.get(routes.replace(routes.split("/")[-2], "x")).status_code == 404
    assert c.get("/s/bad/key/routes.json").status_code == 404
    assert c.post("/api/routing/rotate/zeroomega", json={"revision": get_state(c)["revision"]}).status_code == 200
    assert c.get(browser).status_code == 404
    assert c.get(routes).status_code == 200
    first = c.get(routes).json()
    edit(c, {"rules": []})
    assert c.get(routes).json() == first
    assert publish(c)["v2rayn"]["routes.json"] == routes
    assert c.get(routes).json() != first
    res = c.post("/api/routing/restore/1", json={"revision": get_state(c)["revision"]})
    assert res.status_code == 200 and c.get(routes).json() != first
    publish(c)
    assert c.get(routes).json() == first
    module.init_db()
    assert c.get(routes).json() == first
    for dbfile in Path(module.DB_PATH).parent.glob("registry.db*"):
        data = dbfile.read_bytes()
        assert routes.split("/")[-2].encode() not in data and b"cdn.example.org" not in data


def test_history_keeps_latest_twenty_settings_and_removes_old_versions(client):
    c, _, _ = client
    for index in range(21):
        edit(c, {"rules": [{"pattern": f"{index}.example.org", "target": "direct"}]})
        publish(c)
    state = get_state(c)
    assert [entry["version"] for entry in state["history"]] == list(range(21, 1, -1))
    data = {"revision": state["revision"]}
    assert c.post("/api/routing/restore/1", json=data).status_code == 404
    assert c.post("/api/routing/restore/2", json=data).status_code == 200
    assert get_state(c)["plan"]["rules"][0]["pattern"] == "1.example.org"


def test_revision_validation_and_origin_checks(client):
    c, module, _ = client
    edit(c, {"rules": RULES})
    old = get_state(c)
    assert c.put("/api/routing", json={"plan": {}, "revision": 0}).status_code == 409
    assert c.post("/api/routing/publish", json={"revision": 0}).status_code == 409
    assert c.post("/api/routing/publish", json={"revision": 1},
                  headers={"Origin": "https://another.example"}).status_code == 403
    for plan in [{"rules": [{"target":"missing","pattern":"example.org"}]},
                 {"groups": [{"key":"overseas","name":"BAD\nDIRECT","regions":["US"]}]},
                 {"dns":["1.2.3.4\n[Rule]"]}, {"dns":["::1%eth0\n[Rule]"]}, {"unexpected":"test"}]:
        assert c.put("/api/routing", json={"plan":plan, "revision":1}).status_code == 422
    assert get_state(c) == old
    assert c.post("/api/routing/lookup",json={"domain":"a.cdn.example.org","plan":old["plan"]}).json()["loon"] == "us"
    assert c.post("/api/routing/lookup",json={"domain":"bad","plan":{}}).status_code == 422


def test_automatic_library_change_does_not_release_a_draft(client, monkeypatch):
    c, module, _ = client
    content = LIST

    async def fetch():
        if not content:
            raise httpx.ConnectError("network failure")
        return content

    monkeypatch.setattr(publications, "fetch_library", fetch)
    assert c.put("/api/routing",json={"plan":{"gfw":True}, "revision":0}).status_code == 409
    assert c.post("/api/routing/library", json={"revision": 0}).status_code == 200
    edit(c, {"gfw": True})
    link = publish(c)["zeroomega"]["switchy.txt"]
    edit(c, {"rules":RULES})
    assert module.publications.scheduled()
    content += "||new.example.net\n"
    asyncio.run(module.publications.refresh(automatic=True))
    assert "new.example.net" in c.get(link).text
    assert "a.cdn.example.org" not in c.get(link).text
    assert get_state(c)["plan"]["rules"]
    content = ""
    assert c.post("/api/routing/library", json={"revision": get_state(c)["revision"]}).status_code == 502
    assert "new.example.net" in c.get(link).text
    assert get_state(c)["failed"]
    assert get_state(c)["history"][0]["automatic"]


def test_library_refuses_stale_draft_even_during_download(client, monkeypatch):
    c, module, _ = client
    calls = []

    async def fetch():
        calls.append(True)
        with module.connect() as db:
            db.execute("UPDATE routing_state SET revision=revision+1")
        return LIST

    monkeypatch.setattr(publications, "fetch_library", fetch)
    for _ in range(2):
        assert c.post("/api/routing/library", json={"revision": 0}).status_code == 409
    assert len(calls) == 1
    state = get_state(c)
    assert state["revision"] == 1 and not state["checked"]


def test_node_links_use_same_clean_snapshot(client, monkeypatch):
    c, module, fake = client
    original = fake.request
    fail = False

    async def substore(method, path, payload=None, params=None):
        if path == "/download/clean_overseas/URI":
            if fail:
                raise httpx.ConnectError("test")
            nodes = [json.loads(line) for line in fake.subs["clean_overseas"]["content"].splitlines()]
            return httpx.Response(200, text="\n".join("ss://opaque@" + n["server"] for n in nodes))
        return await original(method, path, payload, params)

    monkeypatch.setattr(module, "substore", substore)
    src = c.post("/api/sources",json={"name":"Demo","url":"https://demo.example.org/sub"}).json()["id"]
    fake.data["source_"+src] = [node("HK A","a.example.net"),node("US B","b.example.net")]
    assert c.post("/api/sync").status_code == 200
    links = publish(c)
    loon = links["loon"]["nodes"]
    pc = links["v2rayn"]["nodes"]
    assert len(base64.b64decode(c.get(pc).text).splitlines()) == 2
    assert get_state(c)["pc_count"] == 2
    edit(c, {"loon_default": "hk"})
    assert "Loon 的「香港服务」当前没有可选节点" not in get_state(c)["warnings"]
    fp = c.get("/api/nodes").json()["nodes"][0]["fingerprint"]
    assert c.put(f"/api/nodes/{src}/{fp}", json={"status":"exclude"}).status_code == 200
    assert b"a.example.net" not in base64.b64decode(c.get(pc).text)
    assert "a.example.net" not in c.get(loon).text
    assert "Loon 的「香港服务」当前没有可选节点" in get_state(c)["warnings"]
    assert c.get(loon).text == c.get(c.get("/api/feeds").json()["all"]["url"]).text
    fail = True
    assert c.post("/api/publish").status_code == 200
    assert c.get(pc).status_code == 503
    assert "b.example.net" in c.get(loon).text


def test_pc_output_whitelist():
    raw, count = encode_pc_nodes("ss://node\nhttps://untrusted.example/sub", 2)
    assert base64.b64decode(raw) == b"ss://node" and count == 1
    with pytest.raises(ValueError):
        encode_pc_nodes("<html>", 1)
