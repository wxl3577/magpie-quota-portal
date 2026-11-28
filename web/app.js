"use strict";
const $ = id => document.getElementById(id);
const nf = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const units = { credits: "积分", tokens: "Token", requests: "次", USD: "美元", CNY: "元" };
let controller, revision = 0;
const text = (tag, cls, value) => { const n = document.createElement(tag); n.className = cls || ""; n.textContent = value; return n; };
const fmt = value => Number.isFinite(value) ? nf.format(value) : "—";
const date = value => { const d = new Date(value); return Number.isNaN(d.getTime()) ? "未提供" : d.toLocaleString("zh-CN", { hour12: false }); };
const primary = account => account.windows.find(w => w.name === "总积分") || account.windows[0];
const unit = window => units[window?.unit] || window?.unit || "";
function status(message, error = false) { $("status").textContent = message; $("status").className = error ? "error" : ""; $("status").hidden = !message; }
function hideResults() { $("results").hidden = true; $("empty").hidden = false; $("accounts").replaceChildren(); $("summary").replaceChildren(); $("key-name").textContent = ""; $("budget-content").replaceChildren(); }
function stat(label, value, suffix, note) { const el = text("article", "stat", ""); el.append(text("p", "stat-label", label)); const number = text("p", "stat-value", value); number.append(text("span", "stat-unit", suffix)); el.append(number); if (note) el.append(text("p", "stat-sub", note)); return el; }
function renderCard(account, index) {
  const el = text("article", "card", ""), head = text("div", "card-head", ""), who = text("div", "", "");
  who.append(text("p", "provider", account.name || account.provider || "供应商"), text("h3", "", account.alias || "账号 " + (index + 1)));
  head.append(who, text("span", "plan", account.plan || "账号额度")); el.append(head);
  const window = primary(account);
  if (!window) { el.append(text("p", "notice", "该账号暂未提供额度数据。")); return el; }
  const balance = text("div", "balance", ""), number = text("span", "balance-main", fmt(window.leftAmount)); number.append(text("small", "", window.leftAmount === undefined ? "" : unit(window) + "剩余"));
  balance.append(number, text("span", "percent", Number.isFinite(window.remaining) ? "剩余 " + fmt(window.remaining) + "%" : "比例未提供")); el.append(balance);
  if (Number.isFinite(window.remaining)) { const track = text("div", "track", ""), bar = text("div", "bar" + (window.remaining <= 0 ? " empty" : window.remaining < 20 ? " low" : ""), ""); bar.style.width = Math.max(0, Math.min(100, window.remaining)) + "%"; track.append(bar); el.append(track); }
  const used = text("div", "used-note", ""); used.append(text("span", "", Number.isFinite(window.limit) ? "已用 " + fmt(window.amount || 0) + " / " + fmt(window.limit) + " " + unit(window) : (window.display || "总量未提供")), text("span", "", window.name || "")); el.append(used);
  const sub = account.windows.filter(w => w !== window);
  if (sub.length) { const list = text("div", "subwindows", ""); for (const w of sub) { const row = text("div", "window-row", ""); row.append(text("span", "", w.name || "额度窗口"), text("strong", "", w.leftAmount !== undefined ? fmt(w.leftAmount) + " " + unit(w) + " 剩余" : Number.isFinite(w.remaining) ? fmt(w.remaining) + "% 剩余" : w.display || "未提供")); list.append(row); } el.append(list); }
  if (window.runsOut > 0 && window.runsOutAt) el.append(text("p", "expires", "其中 " + fmt(window.runsOut) + " " + unit(window) + " 将于 " + date(window.runsOutAt) + " 到期"));
  if (window.resetsAt) el.append(text("p", "reset", "窗口重置 / 到期：" + date(window.resetsAt)));
  if (account.readAt) el.append(text("p", "reset", "数据读取：" + date(account.readAt)));
  return el;
}
function render(data) {
  $("key-name").textContent = data.keyName;
  $("query-time").textContent = "查询于 " + date(data.queriedAt);
  const accounts = data.accounts || [], totals = new Map();
  for (const a of accounts) { const w = primary(a); if (w?.unit && Number.isFinite(w.leftAmount)) { const t = totals.get(w.unit) || { amount: 0, count: 0 }; t.amount += w.leftAmount; t.count++; totals.set(w.unit, t); } }
  $("summary").append(stat("可查看账号", String(accounts.length), "个", "仅包含此密钥获准查看的账号"));
  for (const [u, t] of totals) $("summary").append(stat("可用" + (units[u] || u) + "合计", fmt(t.amount), units[u] || u, "按 " + t.count + " 个账号的主额度汇总，不重复相加子积分包"));
  $("account-count").textContent = accounts.length + " 个账号";
  $("accounts").replaceChildren(...accounts.map(renderCard));
  if (!accounts.length && !data.quotaNotice) $("accounts").append(text("p", "notice", "查询成功，但网关未返回可查看的账号额度。请确认密钥权限与供应商额度状态。"));
  $("quota-notice").hidden = !data.quotaNotice; $("quota-notice").textContent = data.quotaNotice || "";
  $("budget-summary").textContent = "密钥自身预算 · " + (data.limited ? "已设置独立上限" : "未设置独立上限");
  const budget = $("budget-content");
  if (!data.limited) budget.append(text("p", "", "这把密钥未设置单独的预算上限。供应商账号仍受各自额度限制，请以账号额度数据为准。"));
  for (const limit of data.limits || []) { const row = text("div", "budget-item", ""); const per = ({ day: "每日", week: "每周", month: "每月", hours: "每 " + limit.hours + " 小时", days: "每 " + limit.days + " 天", account: "账号窗口" })[limit.period] || limit.period || "预算窗口"; row.append(text("strong", "", per)); if (limit.tokenLimit > 0) row.append(text("p", "", "Token 剩余 " + fmt(limit.tokensLeft) + " / " + fmt(limit.tokenLimit))); if (limit.costLimit > 0) row.append(text("p", "", "金额预算剩余 $" + fmt(limit.costLeft) + " / $" + fmt(limit.costLimit))); if (limit.reset && !limit.resetUnknown) row.append(text("p", "", "重置：" + date(limit.reset))); budget.append(row); }
  $("results").hidden = false; $("empty").hidden = true;
}
$("toggle-key").addEventListener("click", () => { const visible = $("api-key").type === "password"; $("api-key").type = visible ? "text" : "password"; $("toggle-key").textContent = visible ? "隐藏" : "显示"; $("toggle-key").setAttribute("aria-label", visible ? "隐藏密钥" : "显示密钥"); $("toggle-key").setAttribute("aria-pressed", String(visible)); });
$("clear-button").addEventListener("click", () => { revision++; controller?.abort(); $("api-key").value = ""; $("api-key").type = "password"; $("toggle-key").textContent = "显示"; $("toggle-key").setAttribute("aria-label", "显示密钥"); $("toggle-key").setAttribute("aria-pressed", "false"); $("query-button").disabled = false; $("query-button").textContent = "查询额度"; hideResults(); status(""); $("api-key").focus(); });
$("api-key").addEventListener("input", () => { revision++; controller?.abort(); hideResults(); status(""); $("query-button").disabled = false; $("query-button").textContent = "查询额度"; });
async function queryQuota(event) {
  event?.preventDefault(); controller?.abort(); const current = ++revision; controller = new AbortController(); const requestController = controller;
  const key = $("api-key").value.trim().replace(/^Bearer\s+/i, ""); hideResults();
  if (!key || /\s/.test(key)) { status("请输入完整的网关密钥，密钥中不能含空格或换行。", true); return; }
  $("query-button").disabled = true; $("query-button").textContent = "正在查询…"; status("正在验证密钥并读取额度，通常需要几秒钟。密钥不会被保存。");
  const timeout = setTimeout(() => requestController.abort(), 42000);
  try {
    const response = await fetch(new URL("api/query", location.href), { headers: { Authorization: "Bearer " + key, Accept: "application/json" }, credentials: "omit", cache: "no-store", signal: requestController.signal });
    let data; try { data = await response.json(); } catch { throw new Error("查询入口暂时未就绪，请稍后重试。"); }
    if (!response.ok) throw new Error(data.error || "查询失败，请稍后重试。");
    if (current !== revision) return;
    render(data); status("");
  } catch (error) { if (current === revision) status(error.name === "AbortError" ? "查询超时，请稍后重试。" : error.message, true); }
  finally { clearTimeout(timeout); if (current === revision) { $("query-button").disabled = false; $("query-button").textContent = "查询额度"; } }
}
// Magpie sandboxes disallow form submission, including the submit event.
$("query-button").addEventListener("click", queryQuota);
$("query-form").addEventListener("submit", queryQuota);
$("api-key").addEventListener("keydown", event => { if (event.key === "Enter") queryQuota(event); });
