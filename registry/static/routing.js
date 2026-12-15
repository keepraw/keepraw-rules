"use strict";

(() => {
  const endpoint = "/api/routing";
  const selection = new Set();
  const size = 25;
  let state, plan, dirty = false, page = 1, pending = false;

  function showPage() {
    const links = [...document.querySelectorAll(".kr-nav a")];
    const current = links.find(link => link.hash === location.hash) || links[0];
    const id = current.hash.slice(1);
    for (const link of links) {
      if (link === current) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.querySelectorAll("[data-page]").forEach(section => {
      section.hidden = section.dataset.page !== id;
    });
    $("draft-bar").hidden = !["personal", "groups", "publish"].includes(id);
    document.title = current.textContent + " · Keepraw Rules";
    if (id === "clients" && state) refreshCounts();
  }
  window.addEventListener("hashchange", showPage);
  window.addEventListener("beforeunload", e => {
    if (dirty) { e.preventDefault(); e.returnValue = true; }
  });
  showPage();

  function status() {
    if (!state) return;
    $("draft-state").textContent = dirty ? "尚未保存" : state.published ? "与发布版本一致" : "草稿未发布";
    $("draft-state").dataset.tone = dirty || !state.published ? "pending" : "success";
    $("release-state").textContent = state.history.length ? "当前版本 v" + state.history[0].version : "首次发布前不会生成链接";
    $("release").disabled = dirty || state.published;
    $("review-note").textContent = dirty ? "更改尚未保存，请先保存并预览。" :
      "预览中隐藏了服务地址和令牌，个人规则中的域名仍可见。规则变更需在客户端刷新或重新导入。";
    $("preview-file").hidden = $("preview-body").hidden = $("review-warnings").hidden = dirty;
  }
  function modify() {
    dirty = true;
    $("match-result").hidden = true;
    status();
  }
  async function run(operation) {
    if (pending) return;
    pending = true;
    const main = document.querySelector(".workspace");
    main.inert = true;
    try {
      await operation();
    } catch (e) {
      if (!state) {
        $("load-issue").hidden = false;
        $("load-issue").textContent = "规则读取失败，请重新载入。" + e.message;
        document.querySelectorAll("[data-page=personal], [data-page=groups], [data-page=publish], #preview")
          .forEach(el => el.inert = true);
      }
      toast(e.message, true);
    } finally {
      pending = false;
      main.inert = false;
      status();
    }
  }
  function field(label, input) {
    const wrapper = txt("label", "", "kr-field");
    wrapper.append(txt("span", label, "kr-label"), input);
    return wrapper;
  }
  function input(value = "", placeholder = "") {
    const el = txt("input", "", "kr-input");
    el.value = value;
    el.placeholder = placeholder;
    return el;
  }
  function targets() {
    return [...plan.groups.map(g => [g.key, g.name]), ["direct", "直连"], ["reject", "拦截"]];
  }
  function fill(select, choices, value) {
    select.replaceChildren(...choices.map(([k, label]) => new Option(label, k)));
    if (choices.some(([v]) => v === value)) select.value = value;
    return select;
  }
  function picker(choices, value) {
    return fill(txt("select", "", "kr-select"), choices, value);
  }
  function edit(title, controls, submit) {
    $("edit-title").textContent = title;
    $("edit-fields").replaceChildren(...controls);
    $("edit-error").hidden = false;
    $("edit-error").textContent = "";
    $("edit-ok").disabled = false;
    $("edit-form").onsubmit = e => {
      e.preventDefault();
      try {
        submit();
        modify();
        renderForm();
        $("editor").close();
      } catch (err) {
        $("edit-error").textContent = err.message;
      }
    };
    $("editor").showModal();
  }
  $("cancel-edit").onclick = () => $("editor").close();
  $("editor").onclose = () => {
    $("edit-fields").replaceChildren();
    $("edit-form").onsubmit = null;
  };

  function editDomains(items) {
    const bulk = items.length > 1;
    const item = items[0];
    const original = item || {pattern: "", target: "overseas", desktop: "", category: ""};
    const pattern = input(original.pattern, "*.example.com");
    pattern.required = true;
    pattern.maxLength = 256;
    const category = input(bulk ? "" : original.category, bulk ? "留空保留原分类" : "可选");
    category.maxLength = 40;
    const choices = bulk ? [["keep", "保持不变"], ...targets()] : targets();
    const target = picker(choices, bulk ? "keep" : original.target);
    const pc = picker([["", "跟随 Loon"], ...choices], bulk ? "keep" : original.desktop);
    const position = input(String(item ? plan.rules.indexOf(item) + 1 : plan.rules.length + 1));
    position.type = "number";
    position.min = 1;
    position.max = plan.rules.length + (item ? 0 : 1);
    position.required = true;
    const fields = [field("分类", category), field("Loon 策略", target), field("电脑策略", pc)];
    if (!bulk) fields.unshift(field("完整域名或 *. 域名", pattern), field("匹配顺序", position));
    edit(bulk ? "批量修改 " + items.length + " 条规则" : item ? "编辑规则" : "新增规则", fields, () => {
      if (!bulk) {
        const value = validPattern(pattern.value);
        if (plan.rules.some(r => r !== item && r.pattern === value)) throw Error("域名已存在，请编辑对应规则");
        const rule = {pattern: value, target: target.value, desktop: pc.value,
          category: category.value.trim(), enabled: item?.enabled ?? true};
        if (item) plan.rules.splice(plan.rules.indexOf(item), 1);
        plan.rules.splice(Number(position.value) - 1, 0, rule);
        page = Math.ceil(Number(position.value) / size);
        $("domain-search").value = $("domain-filter").value = "";
      } else {
        for (const rule of items) {
          if (target.value !== "keep") rule.target = target.value;
          if (pc.value !== "keep") rule.desktop = pc.value;
          if (category.value.trim()) rule.category = category.value.trim();
        }
      }
      selection.clear();
    });
  }
  function validPattern(raw) {
    const value = raw.trim().toLowerCase().replace(/\.$/, "");
    const host = value.replace(/^\*\./, "");
    if (!host.includes(".") || /[^\p{L}\p{N}.-]/u.test(host) || /\.\d+$/.test(host) ||
        host.split(".").some(label => !label || /^-|-$/.test(label) || label.length > 63)) {
      throw Error("请输入完整域名或 *.example.com 格式的域名");
    }
    return value;
  }

  // Read exported settings locally. Never upload proxy addresses, passwords,
  // sync configuration, arbitrary source URLs or the original document.
  function omegaImport() {
    const file = input();
    file.type = "file";
    file.accept = ".bak,.json,application/json";
    file.required = true;
    const profile = picker([], "");
    const proxy = picker([], "");
    const info = txt("p", "请选择 ZeroOmega 导出的明文 .bak 或 .json 备份。文件仅在本机读取，无需提供同步密码。", "kr-caption");
    let config, candidates, listSource;
    function scan() {
      candidates = [];
      const source = config[profile.value];
      const existing = new Map(plan.rules.map(r => [r.pattern, r.target]));
      let direct = 0, repeated = 0, conflicting = 0, skipped = 0;
      for (const entry of source.rules) {
        if (entry?.condition?.conditionType !== "HostWildcardCondition" ||
            ![proxy.value, "direct"].includes(entry.profileName)) { skipped++; continue; }
        let pattern;
        try { pattern = validPattern(entry.condition.pattern); } catch { skipped++; continue; }
        const target = entry.profileName === "direct" ? "direct" : "overseas";
        if (existing.has(pattern)) {
          if (existing.get(pattern) === target) repeated++; else conflicting++;
          continue;
        }
        existing.set(pattern, target);
        if (target === "direct") direct++;
        candidates.push({pattern, target, desktop: "", category: "ZeroOmega", enabled: true});
      }
      listSource = config["+" + source.defaultProfileName]?.sourceUrl;
      const gfw = listSource === "https://raw.githubusercontent.com/gfwlist/gfwlist/master/gfwlist.txt";
      info.textContent = "新增 " + candidates.length + " 条，其中直连 " + direct + " 条，代理 " +
        (candidates.length - direct) + " 条。跳过重复 " + repeated + " 条、冲突 " + conflicting +
        " 条及不支持的条件 " + skipped + " 条。保留已有规则和默认出口。" +
        (gfw ? "检测到 GFWList，请在「策略组与规则库」中更新并启用。" : "外部列表需单独配置。");
      $("edit-ok").disabled = !candidates.length;
    }
    function selectProfile() {
      const source = config[profile.value];
      const names = [...new Set(source.rules.map(r => r?.profileName).filter(n =>
        typeof n === "string" && config["+" + n]?.profileType === "FixedProfile"))];
      fill(proxy, names.map(name => [name, name]), names[0]);
      scan();
    }
    profile.onchange = selectProfile;
    proxy.onchange = scan;
    file.onchange = async () => {
      $("edit-ok").disabled = true;
      const chosen = file.files[0];
      if (!chosen) return;
      try {
        if (chosen.size > 4_000_000) throw Error();
        const data = JSON.parse((await chosen.text()).trim());
        if (chosen !== file.files[0] || !file.isConnected) return;
        const keys = Object.keys(data).filter(k => data[k]?.profileType === "SwitchProfile" && Array.isArray(data[k].rules));
        if (!keys.length) throw Error();
        config = data;
        fill(profile, keys.map(key => [key, key.slice(1)]), keys[0]);
        selectProfile();
      } catch {
        profile.replaceChildren();
        proxy.replaceChildren();
        info.textContent = "未找到自动切换规则。请确认文件已解密、包含自动切换情景且不超过 4 MB。";
      }
    };
    edit("导入 ZeroOmega", [field("本地配置文件", file), field("自动切换情景", profile),
      field("映射到海外服务的代理", proxy), info], () => {
      if (!candidates?.length || plan.rules.length + candidates.length > 5000) throw Error("导入后最多 5000 条个人规则");
      plan.rules.push(...candidates);
      $("domain-search").value = $("domain-filter").value = "";
      page = 1;
      toast("已添加至本地草稿，请保存并预览");
    });
    $("edit-ok").disabled = true;
  }

  function showRules() {
    const term = $("domain-search").value.trim().toLowerCase();
    const filter = $("domain-filter").value;
    const filtered = plan.rules.map((r, i) => [r, i]).filter(([r]) =>
      (!filter || r.target === filter || r.desktop === filter || (filter === "off" && !r.enabled)) &&
      (r.pattern.includes(term) || r.category.toLowerCase().includes(term)));
    const last = Math.max(1, Math.ceil(filtered.length / size));
    page = Math.min(page, last);
    const rows = filtered.slice((page - 1) * size, page * size);
    const names = new Map(targets());
    const selectPage = $("all-page");
    const checkSelected = () => {
      $("bulk-edit").disabled = !selection.size;
      selectPage.checked = !!rows.length && rows.every(([rule]) => selection.has(rule));
      selectPage.indeterminate = !selectPage.checked && rows.some(([rule]) => selection.has(rule));
      $("domain-info").textContent = filtered.length + " 条 · 第 " + page + " / " + last + " 页 · 已选 " + selection.size;
    };
    selectPage.onchange = () => {
      rows.forEach(([r]) => selectPage.checked ? selection.add(r) : selection.delete(r));
      showRules();
    };
    $("domain-rows").replaceChildren();
    for (const [r, i] of rows) {
      const tr = document.createElement("tr");
      const cell = (...children) => {
        const td = document.createElement("td");
        td.append(...children);
        tr.append(td);
      };
      const choose = input();
      choose.type = "checkbox";
      choose.className = "";
      choose.checked = selection.has(r);
      choose.setAttribute("aria-label", "选择 " + r.pattern);
      choose.onchange = () => {
        if (choose.checked) selection.add(r); else selection.delete(r);
        checkSelected();
      };
      cell(choose);
      cell(String(i + 1));
      cell(txt("div", r.pattern, "kr-mono"), txt("div", r.category, "kr-caption"));
      cell(names.get(r.target));
      cell(r.desktop ? names.get(r.desktop) : "跟随");
      const enable = mkButton(r.enabled ? "已启用" : "已停用", () => {
        r.enabled = !r.enabled;
        modify();
        showRules();
      }, "tertiary");
      enable.setAttribute("aria-pressed", String(r.enabled));
      cell(enable);
      cell(mkButton("编辑", () => editDomains([r])), mkButton("删除", () => {
        if (!confirm("从草稿删除 " + r.pattern + "？")) return;
        selection.delete(r);
        plan.rules.splice(i, 1);
        modify();
        showRules();
      }, "tertiary"));
      $("domain-rows").append(tr);
    }
    $("domain-wrap").hidden = !rows.length;
    $("first-rule").hidden = !!rows.length;
    $("first-rule").firstElementChild.textContent = plan.rules.length ? "没有匹配的规则" : "从现有的自动切换规则开始";
    $("first-rule").lastElementChild.hidden = !!plan.rules.length;
    $("rule-count").textContent = plan.rules.length;
    $("domain-prev").disabled = page <= 1;
    $("domain-next").disabled = page >= last;
    checkSelected();
  }

  function editGroup(group) {
    const name = input(group?.name || "", "例如 流媒体");
    name.required = true;
    name.maxLength = 32;
    const alias = input(group?.pc_alias || "", "使用当前代理");
    alias.maxLength = 160;
    const checks = [];
    const regions = txt("div", "", "kr-actions");
    for (const [code, label] of [["HK","香港"], ["US","美国"], ["JP","日本"], ["OTHER","其他"]]) {
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = code;
      checkbox.checked = !!group?.regions.includes(code);
      const wrap = document.createElement("label");
      wrap.append(checkbox, label);
      regions.append(wrap);
      checks.push(checkbox);
    }
    edit(group ? "编辑策略组" : "新增策略组", [field("策略组名称", name), regions,
      field("v2rayN 中的唯一别名（可选）", alias)], () => {
      const chosen = checks.filter(c => c.checked).map(c => c.value);
      const title = name.value.trim();
      if (!chosen.length) throw Error("请选择至少一个地区");
      if (!/^[\p{L}\p{N}_ -]+$/u.test(title) || /^(direct$|reject$|proxy$|vps($|-))/i.test(title) ||
          plan.groups.some(g => g !== group && g.name.toLowerCase() === title.toLowerCase())) {
        throw Error("名称须唯一，请使用中英文、数字、空格、下划线或短横线，并避开内置名称");
      }
      if (!group && plan.groups.length >= 20) throw Error("最多 20 个策略组");
      const changes = {name: title, regions: chosen, pc_alias: alias.value.trim()};
      if (group) Object.assign(group, changes);
      else plan.groups.push({...changes, key: "group-" + crypto.randomUUID().slice(0, 8)});
    });
  }

  function showGroups() {
    $("group-list").replaceChildren();
    for (const group of plan.groups) {
      const row = txt("div", "", "item");
      const details = txt("div", "");
      const regions = group.regions.map(code => ({HK:"香港",US:"美国",JP:"日本",OTHER:"其他"})[code]);
      details.append(txt("h3", group.name, "kr-card-title"),
        txt("div", "Loon · " + regions.join("、") + "　/　v2rayN · " + (group.pc_alias || "当前代理"), "kr-caption"));
      const actions = txt("div", "", "kr-actions");
      actions.append(mkButton("编辑", () => editGroup(group)));
      if (group.key !== "overseas") actions.append(mkButton("删除", () => {
        const refs = plan.rules.filter(r => [r.target, r.desktop].includes(group.key));
        if (refs.length || [plan.loon_default, plan.desktop_default, plan.gfw_target].includes(group.key)) {
          toast("仍有规则、默认出口或规则库引用该组，请先重选策略。关联规则 " + refs.length + " 条", true);
          return;
        }
        if (!confirm("从草稿删除 " + group.name + "？")) return;
        plan.groups.splice(plan.groups.indexOf(group), 1);
        modify();
        renderForm();
      }, "tertiary"));
      row.append(details, actions);
      $("group-list").append(row);
    }
    const choices = targets();
    fill($("loon-default"), choices, plan.loon_default);
    fill($("pc-default"), choices.filter(([k]) => k !== "reject"), plan.desktop_default);
    fill($("library-group"), choices.slice(0, plan.groups.length), plan.gfw_target);
    $("dns").value = plan.dns.join(", ");
    $("china").checked = plan.china_direct;
    $("gfw").checked = plan.gfw;
    $("library-status").textContent = (state.failed ? "上次下载失败，沿用旧版。 " : "") +
      (state.checked ? "最近下载 " + when(state.checked) : "尚未下载。启用前请先更新。");
  }
  function renderForm() {
    const filter = $("domain-filter");
    fill(filter, [["","全部策略"], ...targets(), ["off","已停用"]], filter.value);
    showRules();
    showGroups();
    status();
  }

  function showPreview() {
    const files = Object.entries(state.preview).flatMap(([client, entries]) =>
      Object.keys(entries).map(path => [client + "/" + path, client + " · " + path]));
    const select = $("preview-file");
    fill(select, files, select.value || "loon/profile.lcf");
    select.onchange = () => {
      const [client, name] = select.value.split("/");
      $("preview-body").textContent = state.preview[client][name];
      $("preview-body").scrollTop = 0;
    };
    select.onchange();
    const warnings = $("review-warnings");
    warnings.replaceChildren();
    if (state.library_count) {
      warnings.append(txt("p", "GFWList 共 " + state.library_count + " 条。其中 " + state.skipped +
        " 条仅用于 ZeroOmega，Loon 和 v2rayN 只应用可转换的域名规则。", "kr-caption"));
    }
    if (state.warnings.length) {
      const box = txt("details", "", "kr-alert");
      box.dataset.tone = "warning";
      box.open = state.warnings.length < 5;
      box.append(txt("summary", state.warnings.length + " 项发布提醒"));
      state.warnings.forEach(w => box.append(txt("p", w)));
      warnings.append(box);
    }
    $("history").replaceChildren();
    if (!state.history.length) $("history").append(txt("p", "还没有发布记录", "kr-caption"));
    for (const version of state.history) {
      const row = txt("div", "", "item");
      row.append(txt("div", "v" + version.version + " · " + when(version.created) + " · " +
        version.count + " 条个人规则" + (version.automatic ? " · 规则库更新" : "")),
        mkButton("恢复到草稿", () => {
          if (confirm("用 v" + version.version + " 覆盖草稿？当前订阅保持不变。")) {
            run(async () => {
              await json("POST", endpoint + "/restore/" + version.version, {revision:state.revision});
              await load();
              toast("已恢复到草稿");
            });
          }
        }));
      $("history").append(row);
    }
  }

  function showClients() {
    const area = $("client-list");
    area.replaceChildren();
    if (!state.history.length) {
      area.append(txt("p", "首次发布后可复制各客户端链接。仅发布 v2rayN 路由和 ZeroOmega 规则时，无需添加机场。", "kr-caption"),
        mkButton("前往预览", () => location.hash = "publish"));
      return;
    }
    const names = {"profile.lcf":"复制完整配置", "nodes":"复制节点订阅",
      "browser.json":"复制 ZeroOmega 配套路由", "routes.json":"复制独立分流路由", "switchy.txt":"复制规则列表"};
    const hints = {
      loon: ["Loon", "点击「导入 Loon」添加完整配置，已包含节点和远程规则链接。主配置变化时重新导入，只有远程规则变化时刷新订阅即可。"],
      v2rayn: ["v2rayN", "保留现有节点时只需导入路由。使用 ZeroOmega 自动切换选配套路由，使用系统代理选独立分流路由。在「设置 → 路由设置 → 添加规则集」填写地址，点击「从订阅 Url 中导入规则」，保存后设为活动规则。"],
      zeroomega: ["ZeroOmega", "在新的自动切换情景中选择 Switchy 格式，匹配走本地代理，默认直连。确认正常后再停用原情景。"]
    };
    for (const [client, links] of Object.entries(state.links)) {
      const wrap = txt("div", "", "client");
      const head = txt("div", "", "heading");
      head.append(txt("h3", hints[client][0], "kr-card-title"), mkButton("重置链接", () => {
        if (dirty) return toast("请先保存草稿", true);
        if (!confirm("此客户端的所有旧链接将立即失效，需重新导入。确认重置？")) return;
        run(async () => {
          await json("POST", endpoint + "/rotate/" + client, {revision:state.revision});
          await load();
          toast("已重置，请重新导入该客户端");
        });
      }, "tertiary"));
      const actions = txt("div", "", "kr-actions");
      for (const [path, url] of Object.entries(links)) {
        actions.append(mkButton(names[path], async () => {
          try { await navigator.clipboard.writeText(url); toast("已复制私密链接"); }
          catch { toast("无法访问剪贴板，请检查浏览器权限和 HTTPS", true); }
        }));
      }
      if (client === "loon") {
        actions.append(mkButton("导入 Loon", () => {
          location.href = "loon://import?sub=" + encodeURIComponent(links["profile.lcf"]);
        }, "primary"));
      }
      wrap.append(head, txt("p", hints[client][1], "kr-caption"));
      if (client === "v2rayn") {
        const count = txt("p", "", "kr-caption");
        count.id = "pc-count";
        wrap.append(count, actions);
        actions.append(mkButton("从快照重新生成节点", () => run(async () => {
          await request("/api/publish", {method:"POST"});
          await reloadFeeds();
          await refreshCounts();
        })));
      } else wrap.append(actions);
      area.append(wrap);
    }
    drawCounts(state);
  }
  function drawCounts(data) {
    if ($("pc-count")) $("pc-count").textContent = "可用节点 " + data.pc_count + " 个，未转换 " +
      data.pc_skipped + " 个。" + (data.pc_count ? "需要这些节点时，将节点订阅地址填入「订阅分组设置」。" :
        "路由仍可正常使用。如需节点订阅，请添加机场或从已有快照重新生成。");
  }
  async function refreshCounts() {
    try { drawCounts(await request("/api/status")); } catch (err) { toast(err.message, true); }
  }

  async function load(expectedRevision) {
    const data = await request(endpoint);
    if (expectedRevision !== undefined && expectedRevision !== data.revision) {
      throw Error("另一端已修改草稿，请重新载入后再操作");
    }
    state = data;
    document.querySelectorAll("[data-page=personal], [data-page=groups], [data-page=publish], #preview")
      .forEach(el => el.inert = false);
    plan = structuredClone(state.plan);
    dirty = false;
    selection.clear();
    $("match-result").hidden = $("load-issue").hidden = true;
    renderForm();
    showPreview();
    showClients();
  }

  $("new-domain").onclick = () => editDomains([]);
  $("bulk-edit").onclick = () => editDomains([...selection]);
  $("new-group").onclick = () => editGroup();
  $("import-omega").onclick = omegaImport;
  $("domain-next").onclick = () => { page++; showRules(); };
  $("domain-prev").onclick = () => { page--; showRules(); };
  $("domain-filter").onchange = $("domain-search").oninput = () => {
    page = 1;
    selection.clear();
    showRules();
  };
  for (const [id, key] of [["loon-default","loon_default"], ["pc-default","desktop_default"],
                            ["library-group","gfw_target"], ["china","china_direct"], ["gfw","gfw"]]) {
    $(id).onchange = e => {
      plan[key] = e.target.type === "checkbox" ? e.target.checked : e.target.value;
      modify();
    };
  }
  $("dns").oninput = e => {
    plan.dns = e.target.value.split(/[,，\s]+/).filter(Boolean);
    modify();
  };
  $("lookup").onsubmit = e => {
    e.preventDefault();
    run(async () => {
      $("match-result").hidden = true;
      const result = await json("POST", endpoint + "/lookup", {plan,domain:$("lookup-domain").value});
      const labels = new Map(targets());
      const pc = plan.groups.find(g => g.key === result.desktop);
      $("match-result").textContent = result.source + "　/　Loon · " + labels.get(result.loon) +
        "　/　电脑 · " + (pc ? pc.pc_alias || "当前代理" : labels.get(result.desktop));
      $("match-result").hidden = false;
    });
  };
  $("refresh-list").onclick = () => run(async () => {
    const draft = plan;
    const current = dirty;
    const result = await json("POST", endpoint + "/library", {revision:state.revision});
    await load(result.revision);
    if (current) { plan = draft; modify(); renderForm(); }
    toast("已更新规则库，保存并预览后再发布");
  });
  $("discard").onclick = () => {
    if (!dirty || confirm("放弃本地修改，重新读取服务器草稿？")) run(load);
  };
  $("preview").onclick = () => run(async () => {
    if (dirty) await json("PUT", endpoint, {plan,revision:state.revision});
    await load();
    location.hash = "publish";
  });
  $("release").onclick = () => run(async () => {
    if (dirty || state.published || !confirm("确认将预览中的配置发布给客户端？")) return;
    await json("POST", endpoint + "/publish", {revision:state.revision});
    await load();
    location.hash = "clients";
    toast("已发布，请在客户端刷新相应资源");
  });
  run(load);
})();
