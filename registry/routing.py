"""Compile ordered domain rules for Loon, v2rayN and ZeroOmega."""
import base64
import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

GFW_URL = "https://raw.githubusercontent.com/gfwlist/gfwlist/master/gfwlist.txt"
REGION_TAGS = ("HK", "US", "JP", "OTHER")
BUILTINS = {"direct": "DIRECT", "reject": "REJECT"}
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def normalize_domain(raw: str) -> str:
    raw = raw.strip().lower().removesuffix(".")
    try:
        name = raw.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("域名无效") from None
    if (len(name) > 253 or "." not in name or name.rsplit(".", 1)[-1].isdigit()
            or not all(DOMAIN_LABEL.fullmatch(label) for label in name.split("."))):
        raise ValueError("仅支持域名或以 *. 开头的域名，不能包含端口、路径和 IP")
    return name


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DomainRule(Model):
    pattern: str = Field(max_length=256)
    target: str = Field(max_length=32)
    desktop: str = Field(default="", max_length=32)
    category: str = Field(default="", max_length=40)
    enabled: bool = True

    @field_validator("pattern")
    @classmethod
    def check_pattern(cls, value):
        if value.startswith("*."):
            return "*." + normalize_domain(value[2:])
        return normalize_domain(value)


class Group(Model):
    key: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,30}$")
    name: str = Field(pattern=r"^[\w -]{1,32}$")
    regions: list[Literal["HK", "US", "JP", "OTHER"]] = Field(min_length=1, max_length=4)
    pc_alias: str = Field(default="", max_length=160, pattern=r"^[^\x00-\x1f\x7f]*$")


def default_groups():
    return [
        Group(key="hk", name="香港服务", regions=["HK"]),
        Group(key="us", name="美国服务", regions=["US"]),
        Group(key="jp", name="日本服务", regions=["JP"]),
        Group(key="overseas", name="海外服务", regions=list(REGION_TAGS)),
    ]


class Plan(Model):
    groups: list[Group] = Field(default_factory=default_groups, min_length=1, max_length=20)
    rules: list[DomainRule] = Field(default_factory=list, max_length=5000)
    loon_default: str = "overseas"
    desktop_default: str = "direct"
    china_direct: bool = True
    gfw: bool = False
    gfw_target: str = "overseas"
    dns: list[str] = Field(default_factory=list, max_length=4)

    @field_validator("dns")
    @classmethod
    def check_dns(cls, values):
        if any("%" in v for v in values):
            raise ValueError("DNS 仅支持 IPv4 或 IPv6 地址，不支持接口标识")
        return [str(ipaddress.ip_address(v)) for v in values]

    @model_validator(mode="after")
    def check_references(self):
        keys = set(BUILTINS)
        names = {"vps", "direct", "reject", "proxy"}
        for g in self.groups:
            if (g.key in keys or g.key in {"keep", "off"} or g.name.casefold() in names
                    or g.name.lower().startswith("vps-")
                    or len(set(g.regions)) != len(g.regions)):
                raise ValueError("策略组名称、标识或地区重复，或名称与内置策略冲突")
            keys.add(g.key)
            names.add(g.name.casefold())
        if "overseas" not in keys:
            raise ValueError("请保留海外服务组")
        for dest in [self.loon_default, self.desktop_default, self.gfw_target]:
            if dest not in keys:
                raise ValueError("默认出口或规则库引用了不存在的策略组")
        if self.gfw_target in BUILTINS or self.desktop_default == "reject":
            raise ValueError("规则库需要代理组，电脑默认出口应为直连或代理组")
        for i, rule in enumerate(self.rules, 1):
            if rule.target not in keys or (rule.desktop and rule.desktop not in keys):
                raise ValueError(f"第 {i} 条规则引用了不存在的策略组")
        return self


@dataclass
class Library:
    # Only domain conditions can be ported to both native clients.
    exceptions: list[str]
    domains: list[str]
    browser: list[str]

    @property
    def skipped(self):
        return len(self.browser) - len(self.exceptions) - len(self.domains)


def parse_library(content: str) -> Library:
    if not content.startswith("[AutoProxy"):
        raise ValueError("规则库格式错误")
    domains, exceptions, positive, negative = [], [], [], []
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith(("!", "[")):
            continue
        if len(line) > 2048 or len(positive) + len(negative) >= 50000 or "\x00" in line:
            raise ValueError("规则库内容超限")
        exclude = line.startswith("@@")
        rule = line.removeprefix("@@")
        if rule.startswith("||"):
            condition = "HostWildcardCondition: *." + rule[2:]
            try:
                domain = normalize_domain(rule[2:])
            except ValueError:
                pass  # Preserve non-portable wildcards only in the browser list.
            else:
                (exceptions if exclude else domains).append(domain)
        elif rule.startswith("/"):
            condition = "UrlRegexCondition: " + rule[1:-1]
        elif rule.startswith("|"):
            condition = "UrlWildcardCondition: " + rule[1:] + "*"
        elif "*" in rule:
            condition = "UrlWildcardCondition: http://*" + rule + "*"
        else:
            condition = "KeywordCondition: " + rule
        (negative if exclude else positive).append(("!" if exclude else "") + condition)
    if not domains:
        raise ValueError("规则库缺少可用域名")
    return Library(exceptions, domains, negative + positive)


def decode_library(data: bytes) -> str:
    result = base64.b64decode(b"".join(data.split()), validate=True).decode("utf-8")
    parse_library(result)
    return result


def suffixes(domain: str):
    labels = domain.split(".")
    for i in range(len(labels) - 1):
        yield ".".join(labels[i:])


def inspect_rules(plan: Plan):
    """Keep first-match semantics. An earlier wildcard can mask a later rule."""
    seen = {}
    warnings = []
    rules = []
    for i, rule in enumerate(plan.rules, 1):
        if not rule.enabled:
            continue
        host = rule.pattern.removeprefix("*.")
        previous = seen.get(rule.pattern) or next(
            (seen["*." + s] for s in suffixes(host) if "*." + s in seen), None)
        if previous:
            warnings.append(f"第 {i} 条 {rule.pattern} 已被第 {previous} 条覆盖")
        else:
            seen[rule.pattern] = i
            rules.append(rule)
    return rules, warnings


def lookup(plan: Plan, library: Library, query: str):
    domain = normalize_domain(query)
    matches = {"*." + s for s in suffixes(domain)}
    for i, rule in enumerate(plan.rules, 1):
        if rule.enabled and (rule.pattern == domain or rule.pattern in matches):
            return {"source": f"个人规则 #{i} · {rule.pattern}",
                    "loon": rule.target, "desktop": rule.desktop or rule.target}
    for entries, action, label in [(library.exceptions, "direct", "GFWList 例外"),
                                   (library.domains, plan.gfw_target, "GFWList")]:
        for item in entries:
            if "*." + item in matches:
                return {"source": f"{label} · {item}", "loon": action, "desktop": action}
    return {"source": "默认出口", "loon": plan.loon_default, "desktop": plan.desktop_default}


def loon_files(plan: Plan, library: Library, rules: list[DomainRule], base: str):
    names = {**BUILTINS, **{g.key: g.name for g in plan.groups}}
    lines = ["[General]", "allow-wifi-access = false"]
    if plan.dns:
        lines.append("dns-server = " + ",".join(plan.dns))
    lines.extend(["", "[Remote Proxy]", f"VPS = {base}/nodes,enabled=true,parser-enabled=false",
                  "", "[Remote Filter]"])
    groups = []
    for g in plan.groups:
        ref = "VPS"
        if len(g.regions) < len(REGION_TAGS):
            ref = "VPS-" + g.key.upper()
            tags = "|".join(g.regions)
            lines.append(f'{ref} = NameRegex,VPS,FilterKey = "^({tags}) - "')
        groups.append(f"{g.name} = select,{ref}")
    lines.extend(["", "[Proxy Group]", *groups, "", "[Rule]"])

    # Remote Rule associates one policy with a whole file. Keep exceptions to
    # broader personal rules local so that grouping cannot invert their order.
    by_suffix = {r.pattern[2:]: r.target for r in rules if r.pattern.startswith("*.")}
    files = {"personal-" + key: [] for key in names}
    for rule in rules:
        host = rule.pattern.removeprefix("*.")
        kind = "DOMAIN-SUFFIX" if rule.pattern.startswith("*.") else "DOMAIN"
        if any(s in by_suffix and by_suffix[s] != rule.target for s in suffixes(host)):
            lines.append(f"{kind},{host},{names[rule.target]}")
        else:
            files["personal-" + rule.target].append(f"{kind},{host}")
    if plan.china_direct:
        lines.append("GEOIP,CN,DIRECT")
    lines.extend([f"FINAL,{names[plan.loon_default]}", "", "[Remote Rule]"])
    bindings = {"personal-" + key: name for key, name in names.items()}
    if plan.gfw:
        for key, target, entries in [("exceptions", "DIRECT", library.exceptions),
                                     ("gfw", names[plan.gfw_target], library.domains)]:
            files[key] = ["DOMAIN-SUFFIX," + domain for domain in entries]
            bindings[key] = target
    for key, name in bindings.items():
        lines.append(f"{base}/{key},policy={name},tag=KR-{key},enabled=true")
    result = {k: "\n".join(v or ["# Empty"]) + "\n" for k, v in files.items()}
    result["profile.lcf"] = "\n".join(lines) + "\n"
    return result


def desktop_files(plan: Plan, library: Library, rules: list[DomainRule]):
    out = {"direct": "direct", "reject": "block",
           **{g.key: g.pc_alias or "proxy" for g in plan.groups}}
    rows = []
    # Switchy format preserves the relative order of include and exclude
    # conditions. Plain AutoProxy would move GFWList exceptions to the front.
    browser = ["[SwitchyOmega Conditions]"]

    def append(target, domains, label):
        if domains:
            rows.append({"enabled": True, "remarks": label, "outboundTag": out[target],
                         "domain": domains})

    for rule in rules:
        action = rule.desktop or rule.target
        domain = ("domain:" + rule.pattern[2:] if rule.pattern.startswith("*.")
                  else "full:" + rule.pattern)
        append(action, [domain], rule.category or rule.pattern)
        # REJECT must reach v2rayN for blocking. The extension only decides
        # whether a request is sent to its configured proxy.
        prefix = "!" if action == "direct" else ""
        browser.append(prefix + "HostWildcardCondition: " + rule.pattern)
    def routes(entries, target):
        fallback = {"enabled": True, "remarks": "默认出口", "network": "tcp,udp",
                    "outboundTag": out[target]}
        return json.dumps([*entries, fallback], ensure_ascii=False, indent=2) + "\n"

    # In Auto Switch mode only the requests selected by the browser reach
    # v2rayN. Rechecking a domain-only list with a DIRECT fallback would
    # silently bypass proxies for URL, keyword and regex matches.
    proxy_default = plan.desktop_default
    if proxy_default == "direct":
        proxy_default = plan.gfw_target if plan.gfw else "overseas"
    browser_rows = rows.copy()
    append("direct", ["domain:" + d for d in library.exceptions], "GFWList 例外")
    append(plan.gfw_target, ["domain:" + d for d in library.domains], "GFWList")
    if library.domains and proxy_default != plan.gfw_target:
        browser_rows.append(rows[-1])
    browser.extend(library.browser)
    if plan.desktop_default != "direct":
        browser.append("*")
    return {"routes.json": routes(rows, plan.desktop_default), "browser.json": routes(browser_rows, proxy_default),
            "switchy.txt": "\n".join(browser) + "\n"}
