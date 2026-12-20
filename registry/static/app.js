"use strict";
const $ = (id) => document.getElementById(id);
const T = {
  stats: "\u603b\u89c8", refresh: "\u5237\u65b0\u5168\u90e8\u673a\u573a", feeds: "Loon \u8ba2\u9605\u51fa\u53e3",
  sources: "\u673a\u573a\u8ba2\u9605\u6e90", nodes: "\u8282\u70b9\u7ba1\u7406", rules: "\u6301\u4e45\u6392\u9664\u6b63\u5219",
  add: "\u6dfb\u52a0\u5e76\u5237\u65b0", reload: "\u91cd\u65b0\u52a0\u8f7d", filter: "\u7b5b\u9009",
  exclude: "\u6392\u9664", keep: "\u4fdd\u7559", restore: "\u6062\u590d\u81ea\u52a8", edit: "\u4fee\u6539", copy: "\u590d\u5236\u8ba2\u9605",
  prev: "\u4e0a\u4e00\u9875", next: "\u4e0b\u4e00\u9875", save: "\u4fdd\u5b58", disable: "\u6682\u505c", enable: "\u542f\u7528",
  batchExclude: "\u6279\u91cf\u6392\u9664", batchKeep: "\u6279\u91cf\u6062\u590d", addRule: "\u65b0\u589e\u89c4\u5219",
  all: "\u5168\u90e8", reviewing: "\u5f85\u590d\u6838", accepted: "\u53ef\u7528", excluded: "\u5df2\u6392\u9664",
  display: "\u4fee\u6539\u663e\u793a\u540d\u79f0", saved: "\u64cd\u4f5c\u5df2\u4fdd\u5b58", failed: "\u64cd\u4f5c\u5931\u8d25",
  current: "\u5f53\u524d", source: "\u673a\u573a", state: "\u72b6\u6001", count: "\u8282\u70b9", manual: "\u624b\u52a8",
  region: "\u5730\u533a", empty: "\u6682\u65e0\u6570\u636e", refreshOne: "\u5355\u72ec\u5237\u65b0", warning: "\u8b66\u544a",
  hk:"\u9999\u6e2f", us:"\u7f8e\u56fd", jp:"\u65e5\u672c", overseas:"\u6d77\u5916\u5168\u90e8",
  allFeed:"\u7edf\u4e00\u8ba2\u9605\uff08\u5168\u90e8\u8282\u70b9\uff09",
  updated:"\u66f4\u65b0\u65f6\u95f4", status_auto:"\u81ea\u52a8", status_keep:"\u624b\u52a8\u4fdd\u7559",
  status_exclude:"\u624b\u52a8\u6392\u9664", status_review:"\u5f85\u786e\u8ba4",
  errorHint:"\u8bf7\u67e5\u770b\u670d\u52a1\u7aef\u65e5\u5fd7\u6216\u7a0d\u540e\u91cd\u8bd5"
};
const messages = {
  "matched_existing_name_and_endpoint": "名称和服务器地址与已有节点一致",
  "possibly_replaced_excluded_node": "可能替换了已排除的节点",
  "A refresh/publish task is already running": "已有刷新或发布任务正在运行",
  "Publishing failed; last published feeds were preserved": "发布失败，已保留上次发布的订阅",
  "A public HTTPS subscription URL is required": "请输入公开的 HTTPS 订阅链接",
  "Local/private subscription hosts are not allowed": "订阅地址不能使用本地或内网主机",
  "Private, loopback and reserved IPs are not allowed": "订阅地址不能使用内网、回环或保留的 IP 地址",
  "Subscription URL is too long": "订阅链接过长",
  "URL fragments are not supported; use a plain HTTPS link": "请使用不含片段标识的 HTTPS 链接",
  "Cannot register subscription in Sub-Store": "无法在 Sub-Store 注册订阅",
  "Source not found": "找不到机场",
  "Cannot update Sub-Store subscription": "无法更新 Sub-Store 订阅",
  "Source updated, but publishing failed; previous feeds remain": "机场已更新，发布失败，已保留上次订阅",
  "Invalid node status": "节点状态无效",
  "Invalid region": "地区无效",
  "Node not found": "找不到节点",
  "Decision saved, publishing failed; old feeds remain": "节点标记已保存，发布失败，已保留上次订阅",
  "Invalid regular expression": "正则表达式无效",
  "Invalid source": "机场无效",
  "Rule saved, publishing failed": "规则已保存，发布失败",
  "Rule deleted, publishing failed": "规则已删除，发布失败",
  "Invalid status": "状态无效",
  "Invalid source/node identifier": "机场或节点标识无效",
  "Node selection is stale": "有节点已失效，本次未更改。请重新选择节点。",
  "Batch changes saved, publishing failed": "批量标记已保存，但订阅发布失败。请从快照重新生成节点。"
};
let currentPage = 1;
let pageCount = 0;
let allSources = [];
let busy = false;
let nodesLoading = false;
const selected = new Set();
let totalNodes = 0;
let nodeFilters = {};

function txt(tag, text, cls = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function mkButton(label, handler, variant="") {
  const b = txt("button", label, "kr-button");
  b.dataset.size = "compact";
  if (variant) b.dataset.variant = variant;
  b.type = "button";
  b.addEventListener("click", handler);
  return b;
}
function when(ts) { return ts ? new Date(ts*1000).toLocaleString("sv-SE", {hour12:false}) : "--"; }
function toast(message, error=false) {
  const b = $("toast"); b.textContent = message; b.dataset.tone = error ? "error" : "success"; b.hidden = false;
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => b.hidden = true, 4800);
}
async function request(path, options={}) {
  const response = await fetch(path, {credentials:"same-origin", cache:"no-store", ...options});
  if (response.status === 401) {
    location.reload();
    throw new Error("登录已过期，请重新登录。");
  }
  let body;
  try { body = await response.json(); } catch { body = null; }
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : (body?.detail?.message || `HTTP ${response.status}`);
    throw Object.assign(new Error(messages[detail] || detail), {detail});
  }
  return body;
}
function json(method, path, payload) { return request(path, {method, headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)}); }
async function task(fn) {
  if (busy) return;
  busy = true;
  document.querySelectorAll("[data-page=providers] button, [data-page=exclusions] button").forEach(b => b.disabled = true);
  updateSelection();
  try { await fn(); } catch(e) { toast(`${T.failed}: ${e.message}`, true); }
  finally {
    busy = false;
    document.querySelectorAll("[data-page=providers] button, [data-page=exclusions] button").forEach(b => b.disabled = false);
    updateSelection();
  }
}
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("theme-toggle").textContent = theme === "dark" ? "切换浅色主题" : "切换深色主题";
}
applyTheme(localStorage.getItem("theme") || (systemTheme.matches ? "dark" : "light"));
systemTheme.addEventListener("change", event => {
  if (!localStorage.getItem("theme")) applyTheme(event.matches ? "dark" : "light");
});
$("theme-toggle").addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("theme", theme);
  applyTheme(theme);
});
async function reloadStatus() {
  const stat = await request("/api/status");
  $("stats").replaceChildren();
  const entries = [[T.source,stat.sources],[T.count,stat.nodes],[T.excluded,stat.excluded],[T.reviewing,stat.review]];
  for(const [label,value] of entries) {
    const div=document.createElement("div"); div.className="metric";
    div.append(txt("strong",String(value)),txt("span",label,"kr-caption")); $("stats").append(div);
  }
}
async function reloadFeeds() {
  const feeds = await request("/api/feeds");
  $("feeds").replaceChildren();
  const info=feeds.all, wrap=txt("div","","feed"), data=document.createElement("div");
  data.append(txt("h3",`${T.allFeed}：${info.count} ${T.count}`,"kr-card-title"),
    txt("div",`${T.updated}: ${when(info.published_at)}`,"kr-caption"));
  if (info.warning) {
    const warning = info.warning === "Not published yet" ? "尚未发布订阅" :
      info.warning.replace(/^Sub-Store omitted (\d+) unsupported\/invalid nodes$/, "Sub-Store 已跳过 $1 个不支持或无效的节点");
    data.append(txt("div", `${T.warning}：${warning}`, "kr-caption"));
  }
  const copy=mkButton(T.copy,async()=>{try{await navigator.clipboard.writeText(info.url);toast(T.saved);}catch(e){toast(e.message,true);}});
  wrap.append(data,copy); $("feeds").append(wrap);
}
async function reloadSources() {
  allSources = await request("/api/sources");
  $("sources").replaceChildren();
  for(const s of allSources) {
    const item=txt("div","","item"), data=document.createElement("div");
    data.append(txt("h3",s.name,"kr-card-title"));
    data.append(txt("div",`${s.node_count} ${T.count} | ${T.updated}: ${when(s.last_success)} | ${s.enabled?T.enable:T.disable}`,"kr-caption"));
    if(s.last_error) data.append(txt("div",s.last_error.replace(/^Subscription fetch\/parse failed \(([_\p{ID_Start}]\p{ID_Continue}*)\)$/u, (_,type)=>`订阅获取或解析失败（${type.includes("Timeout") ? "连接超时" : type.includes("Connect") ? "无法连接" : type==="HTTPStatusError" ? "Sub-Store 返回错误状态" : ["ValueError","JSONDecodeError"].includes(type) ? "订阅内容为空或无法识别" : type}）`),"kr-caption"));
    const actions=txt("div","","kr-actions");
    actions.append(mkButton(T.refreshOne,()=>task(async()=>{const r=await request(`/api/sources/${s.id}/sync`,{method:"POST"});toast(`已更新：${r.updated.length}, 失败：${r.failed.length}`, r.failed.length > 0);await reloadAll();})));
    actions.append(mkButton(s.enabled?T.disable:T.enable,()=>task(async()=>{await json("PATCH",`/api/sources/${s.id}`,{enabled:!s.enabled});await reloadAll();})));
    actions.append(mkButton(T.edit,()=>task(async()=>{
      const newName=prompt("机场名称",s.name); if(newName===null||!newName.trim()) return;
      const newUrl=prompt("新的 HTTPS 订阅链接（留空则不修改）",""); if(newUrl===null)return;
      const payload={name:newName.trim()}; if(newUrl.trim())payload.url=newUrl.trim();
      await json("PATCH",`/api/sources/${s.id}`,payload);await reloadAll();
    })));
    item.append(data,actions);$("sources").append(item);
  }
  if(!allSources.length) $("sources").append(txt("p",T.empty,"kr-empty"));
  for(const id of ["node-source","rule-source"]) {
    const sel=$(id), old=sel.value; sel.replaceChildren();
    sel.append(new Option(T.all,"")); for(const s of allSources)sel.append(new Option(s.name,s.id));
    if([...sel.options].some(o=>o.value===old))sel.value=old;
  }
}
function pageChecks() {
  return [...$("nodes").querySelectorAll('input[type="checkbox"]')];
}
function updateSelection() {
  const locked = busy || nodesLoading;
  const checks = pageChecks();
  let count = 0;
  for (const check of checks) {
    check.checked = selected.has(check.value);
    check.disabled = locked;
    if (check.checked) count++;
  }
  const all = $("select-node-page");
  all.checked = count > 0 && count === checks.length;
  all.indeterminate = count > 0 && count < checks.length;
  all.disabled = locked || !checks.length;
  $("nodes-info").textContent = `共 ${totalNodes} 个节点 · 已选 ${selected.size} 个`;
  for (const id of ["batch-exclude", "batch-keep", "clear-nodes"]) {
    $(id).disabled = locked || !selected.size;
  }
  $("filter-apply").disabled = $("nodes-reload").disabled = locked;
  $("page-prev").disabled = locked || currentPage <= 1;
  $("page-next").disabled = locked || currentPage >= pageCount;
}
function selectNodes(checks, checked) {
  const additions = checks.filter(c => !selected.has(c.value)).length;
  if (checked && selected.size + additions > 1000) {
    toast("每次最多选择 1000 个节点，请先处理已选节点。", true);
  } else {
    for (const c of checks) {
      if (checked) selected.add(c.value);
      else selected.delete(c.value);
    }
  }
  updateSelection();
}
async function reloadNodes(page = currentPage, filters = nodeFilters) {
  nodesLoading = true;
  $("page-next").disabled = true;
  updateSelection();
  try {
  const query = new URLSearchParams({page:String(page),page_size:"40",...filters});
  const res = await request("/api/nodes?" + query);
  pageCount = Math.ceil(res.total / res.page_size);
  if (page > Math.max(1, pageCount)) {
    return await reloadNodes(Math.max(1, pageCount), filters);
  }
  if (filters !== nodeFilters) selected.clear();
  nodeFilters = filters;
  currentPage = page;
  totalNodes = res.total;
  $("nodes").replaceChildren();
  const fragment = document.createDocumentFragment();
  $("page-info").textContent=`${currentPage} / ${Math.max(1,pageCount)}`;
  if(!res.nodes.length) $("nodes").append(txt("p",T.empty,"kr-empty"));
  for(const n of res.nodes){
    const id=n.source_id+":"+n.fingerprint;
    const item=txt("div","","item"), data=document.createElement("div"),title=txt("div","","nodehead");
    const label = txt("label", "", "node-choice kr-card-title");
    const ck = document.createElement("input");
    ck.type = "checkbox";
    ck.value = id;
    ck.setAttribute("aria-label", `选择 ${n.manual_alias || n.first_name}`);
    ck.addEventListener("change", () => selectNodes([ck], ck.checked));
    label.append(ck, n.manual_alias || n.first_name);
    title.append(label);
    const effective = n.effective_reason ? (n.effective_reason==="needs_review"?"review":"exclude") : n.status;
    const badge = txt("span", T["status_"+effective], "kr-badge");
    badge.dataset.tone = {auto:"info", keep:"success", exclude:"error", review:"pending"}[effective];
    title.append(badge);
    const detail = txt("div", "", "kr-caption");
    detail.append(n.source_name+" | "+n.protocol+" | ", txt("span", n.server+":"+n.port, "kr-mono"), " | "+T.region+": "+T[n.effective_region]);
    data.append(title, detail);
    if(n.last_name!==n.first_name) data.append(txt("div",`上游名称：${n.last_name}`,"kr-caption"));
    if(n.review_reason) data.append(txt("div",`复核原因：${messages[n.review_reason] || n.review_reason}`,"kr-caption"));
    const actions=txt("div","","kr-actions");
    if(n.status!=="exclude") actions.append(mkButton(T.exclude,()=>changeNode(n,{status:"exclude"}),"danger"));
    else actions.append(mkButton(T.restore,()=>changeNode(n,{status:"auto"})));
    if(n.status!=="keep") actions.append(mkButton(T.keep,()=>changeNode(n,{status:"keep"})));
    actions.append(mkButton(T.display,async()=>{
      const value=prompt("固定显示名称（留空则恢复默认）",n.manual_alias||n.first_name);
      if(value!==null) await changeNode(n,{manual_alias:value});
    }));
    const sel=document.createElement("select");
    sel.className = "kr-select"; sel.dataset.size = "compact"; sel.setAttribute("aria-label", T.region);
    const opts=[["auto",T.status_auto],["hk",T.hk],["us",T.us],["jp",T.jp],["overseas",T.overseas]];
    for(const [v,text] of opts)sel.add(new Option(text,v));sel.value=n.region_override||"auto";
    sel.addEventListener("change",()=>changeNode(n,{region_override:sel.value}));
    actions.append(sel);
    if(n.global_excluded) actions.append(mkButton("全局恢复",()=>changeNode(n,{global_exclude:false})));
    else actions.append(mkButton("全局排除",()=>changeNode(n,{global_exclude:true})));
    item.classList.add("node-item");
    item.append(data,actions);
    fragment.append(item);
  }
  $("nodes").append(fragment);
  } finally {
    nodesLoading = false;
    updateSelection();
  }
}
async function changeNode(n,patch){
  await task(async()=>{
    await json("PUT",`/api/nodes/${n.source_id}/${n.fingerprint}`,patch);
    await Promise.all([reloadNodes(),reloadFeeds(),reloadStatus()]);toast(T.saved);
  });
}
async function reloadRules(){
  const rules=await request("/api/rules");$("rules").replaceChildren();
  for(const r of rules){
    const item=txt("div","","item"),data=document.createElement("div"),actions=txt("div","","kr-actions");
    const source=allSources.find(s=>s.id===r.source_id)?.name||T.all;
    data.append(txt("h3",r.pattern,"kr-card-title kr-mono"),txt("div",`${T.source}: ${source}`,"kr-caption"));
    actions.append(mkButton("删除",()=>task(async()=>{await request(`/api/rules/${r.id}`,{method:"DELETE"});await reloadAll();}),"danger"));
    item.append(data,actions);$("rules").append(item);
  }
  if(!rules.length)$("rules").append(txt("p",T.empty,"kr-empty"));
}
async function reloadAll(){
  // Independent sections should render as soon as their own API finishes.
  const results=await Promise.allSettled([
    reloadStatus(),reloadFeeds(),reloadSources(),reloadNodes(),reloadRules()
  ]);
  const failed=results.find(r=>r.status==="rejected");
  if(failed)throw failed.reason;
}

$("source-add").addEventListener("submit",e=>{e.preventDefault();task(async()=>{
  const payload={name:$("source-name").value.trim(),url:$("source-url").value.trim(),ua:$("source-ua").value.trim()};
  const added=await json("POST","/api/sources",payload);$("source-url").value="";
  try {const result=await request(`/api/sources/${added.id}/sync`,{method:"POST"});
    toast(`已导入：${result.updated.length}; 失败：${result.failed.length}`, result.failed.length > 0);
  } catch(error){toast(`机场已添加，刷新失败：${error.message}`,true);}
  await reloadAll();
});});
$("sync-all").addEventListener("click",()=>task(async()=>{const r=await request("/api/sync",{method:"POST"});await reloadAll();toast(`已更新：${r.updated.length}; 失败：${r.failed.length}`, r.failed.length > 0);}));
$("nodes-reload").addEventListener("click", () => task(() => reloadNodes()));
$("node-filter").addEventListener("submit", e => {
  e.preventDefault();
  task(() => reloadNodes(1, {
    q: $("node-q").value, source_id: $("node-source").value, status_filter: $("node-status").value
  }));
});
$("page-prev").addEventListener("click", () => task(() => reloadNodes(currentPage - 1)));
$("page-next").addEventListener("click", () => task(() => reloadNodes(currentPage + 1)));
$("select-node-page").addEventListener("change", e => selectNodes(pageChecks(), e.target.checked));
$("clear-nodes").addEventListener("click", () => { selected.clear(); updateSelection(); });
async function batch(status) {
  if (!selected.size || nodesLoading) return;
  await task(async () => {
    const nodes = [...selected].map(id => {
      const [source_id, fingerprint] = id.split(":");
      return {source_id, fingerprint};
    });
    let result, warning;
    try {
      result = await json("POST", "/api/nodes/batch", {nodes, status});
    } catch (error) {
      if (!["Batch changes saved, publishing failed", "Node selection is stale"].includes(error.detail)) throw error;
      warning = error.message;
    }
    selected.clear();
    const changes = await Promise.allSettled([reloadNodes(), reloadFeeds(), reloadStatus()]);
    const message = warning || `已${status === "exclude" ? "排除" : "恢复自动标记"} ${result.updated} 个节点`;
    const failed = changes.some(change => change.status === "rejected");
    toast(message + (failed ? "。列表刷新失败，请重新加载。" : ""), !!warning || failed);
  });
}
$("batch-exclude").addEventListener("click",()=>batch("exclude"));
$("batch-keep").addEventListener("click",()=>batch("auto"));
$("rule-add").addEventListener("submit",e=>{e.preventDefault();task(async()=>{
  await json("POST","/api/rules",{pattern:$("rule-pattern").value,source_id:$("rule-source").value||null});
  $("rule-pattern").value="";await reloadAll();toast(T.saved);
});});
reloadAll().catch(e=>toast(e.message,true));
