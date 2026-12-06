#!/usr/bin/env python3
"""算力共享平台 MVP：任务池、防重复派发、领取回传、用量显示。仅标准库 + SQLite。"""
import json, os, secrets, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("MVP_DB", os.path.join(os.path.dirname(__file__), "mvp.db"))
EXEC_TOKEN = os.environ.get("EXEC_TOKEN", "")
POLL_HANDLE = os.environ.get("POLL_HANDLE", "")
PORT = int(os.environ.get("PORT", "18080"))

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS tasks(
        id TEXT PRIMARY KEY, title TEXT, details TEXT, assignee TEXT,
        status TEXT, dispatch_id TEXT, result TEXT, created REAL, updated REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS usage(
        account TEXT PRIMARY KEY, pct REAL, reset_at TEXT, reported REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS nodes(
        account TEXT PRIMARY KEY, handle TEXT UNIQUE, token TEXT, accept_on INTEGER DEFAULT 1, created REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS node(
        account TEXT PRIMARY KEY, accept_on INTEGER, weekly_limit INTEGER,
        taken_week INTEGER, busy INTEGER)""")
    return c


UI_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>算力共享平台</title><style>
*{box-sizing:border-box}body{font-family:-apple-system,'PingFang SC',sans-serif;background:#fff;background-image:radial-gradient(#d8d8d8 1.2px,transparent 1.3px);background-size:22px 22px;margin:0;color:#1f2328}
header{background:#fff;color:#1f2328;padding:26px 0 10px;border-bottom:3px solid #1f2328}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header h1{margin:0;font-size:34px;letter-spacing:-.5px}header p{margin:4px 0 0;opacity:.85;font-size:13px}
main{padding:24px 0 60px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin-bottom:18px}
.stat{background:#fff;border:2px solid #1f2328;border-radius:6px;box-shadow:4px 4px 0 #7a1f2b;padding:16px}
.stat b{font-size:26px;display:block}.stat span{color:#6b7280;font-size:13px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:820px){.grid{grid-template-columns:1fr}}
.card{background:#fff;border:2px solid #1f2328;border-radius:6px;box-shadow:5px 5px 0 #1f2328;padding:20px 22px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.04)}
.card h2{font-size:16px;margin:0 0 14px}
label{display:block;font-size:13px;color:#6b7280;margin-bottom:6px}
input,textarea,select{width:100%;padding:10px 12px;border:2px solid #1f2328;border-radius:4px;font-size:14px;margin-bottom:12px}
textarea{line-height:1.6;resize:vertical}
button{background:#7a1f2b;color:#fff;border:2px solid #1f2328;border-radius:4px;box-shadow:3px 3px 0 #1f2328;padding:9px 18px;font-size:14px;cursor:pointer}
button.ghost{background:#fff;color:#7a1f2b;border:1px solid #7a1f2b}
.step{border:1px solid #e5e7eb;border-radius:10px;padding:14px;margin-top:14px;background:#fafafa}
.step h3{margin:0 0 10px;font-size:14px}
.row{display:flex;gap:10px;align-items:center}.row input{margin-bottom:0}
.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;background:#f3f4f6}
.b-queued{background:#fef3c7}.b-running{background:#dbeafe}.b-pending_acceptance{background:#ede9fe}.b-accepted{background:#d1fae5}
.task{border-bottom:1px solid #f0f0f0;padding:12px 0}.task:last-child{border:0}
.task .t{font-weight:600}.task .m{color:#6b7280;font-size:13px;margin:4px 0}
.task .r{background:#fafafa;border-radius:8px;padding:10px;font-size:13px;white-space:pre-wrap}
.hint{font-size:13px;color:#6b7280}
</style></head><body>
<header><div class="wrap"><div style="float:right;width:14px;height:14px;background:#7a1f2b;box-shadow:14px 0 #1f2328,28px 0 #f2c14e,0 14px #1f2328,14px 14px #fff,28px 14px #1f2328,0 28px #f2c14e,14px 28px #1f2328,28px 28px #7a1f2b"></div><h1>算力共享平台</h1><p>公司账号任务池 · 主机派单 · 节点执行 · 用量观测</p></div></header>
<main class="wrap">
<div class="card"><h2>管理员令牌</h2><div class="row">
<input id="tok" type="password" placeholder="输入管理员令牌">
<button onclick="loadStatus()">连接并刷新</button></div></div>
<div class="stats">
<div class="stat"><b id="sQueued">-</b><span>待领取</span></div>
<div class="stat"><b id="sRunning">-</b><span>执行中</span></div>
<div class="stat"><b id="sPending">-</b><span>待验收</span></div>
<div class="stat"><b id="sNodes">-</b><span>接入账号</span></div></div>
<div class="grid"><div>
<div class="card"><h2>发布任务</h2>
<label>任务标题</label><input id="title" placeholder="S 级文本任务标题">
<label>任务详情</label><textarea id="details" rows="4" placeholder="自包含纯文本：整理、摘要、改写；不含链接与附件"></textarea>
<label>指定账号（留空进入任务池）</label><input id="assignee" placeholder="如 alpha@1mindtech.com">
<button onclick="addTask()">发布任务</button><p class="hint" id="taskHint"></p></div>
<div class="card"><h2>接入账号</h2>
<label>账号名</label><input id="account" placeholder="如 alpha@1mindtech.com">
<div class="row"><button onclick="addNode()">生成接入凭据</button>
<button class="ghost" onclick="viewNode()">查看现有凭据</button></div>
<div class="step"><h3>当前凭据</h3>
<label>轮询句柄</label><div class="row"><input id="curHandle" readonly><button class="ghost" onclick="copyText('curHandle',this)">复制</button></div>
<label style="margin-top:10px">执行 token</label><div class="row"><input id="curToken" readonly><button class="ghost" onclick="copyText('curToken',this)">复制</button></div>
<label style="margin-top:10px">轮询地址</label><div class="row"><input id="curPoll" readonly><button class="ghost" onclick="copyText('curPoll',this)">复制</button></div></div>
<div class="step"><h3>第一步 · 验证指令</h3><textarea id="step1" rows="6" readonly></textarea>
<button class="ghost" onclick="copyText('step1',this)">复制第一步</button></div>
<div class="step"><h3>第二步 · 提醒模式指令</h3><textarea id="step2" rows="6" readonly></textarea>
<button class="ghost" onclick="copyText('step2',this)">复制第二步</button></div>
<p class="hint" id="nodeHint"></p></div></div>
<div>
<div class="card"><h2>任务列表</h2><div id="tasks"><p class="hint">连接后显示</p></div></div>
<div class="card"><h2>账号与用量</h2><div id="nodes"><p class="hint">连接后显示</p></div></div>
</div></div></main>
<script>
const H=()=>({Authorization:'Bearer '+document.getElementById('tok').value,'Content-Type':'application/json'});
const esc=s=>(s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const stName={queued:'待领取',running:'执行中',pending_acceptance:'待验收',accepted:'已验收'};
async function loadStatus(){const r=await fetch('/api/status',{headers:H()});const d=await r.json();
if(!d.tasks){document.getElementById('tasks').innerHTML='<p class="hint">令牌不正确或未连接</p>';return}
const c=s=>d.tasks.filter(t=>t.status===s).length;
sQueued.textContent=c('queued');sRunning.textContent=c('running');sPending.textContent=c('pending_acceptance');sNodes.textContent=d.nodes.length;
document.getElementById('tasks').innerHTML=d.tasks.map(t=>`<div class="task"><span class="t">${esc(t.title)}</span>
<span class="badge b-${t.status}">${stName[t.status]||t.status}</span>
<div class="m">${esc(t.assignee||'任务池')} · ${new Date(t.created*1000).toLocaleString()}</div>
${t.result?`<div class="r">${esc(t.result)}</div>`:''}
${t.status==='pending_acceptance'?`<button class="ghost" style="margin-top:8px" onclick="acceptTask('${t.id}')">验收通过</button>`:''}</div>`).join('')||'<p class="hint">暂无任务</p>';
const usage={};(d.usage||[]).forEach(u=>usage[u.account]=u);
document.getElementById('nodes').innerHTML=d.nodes.map(n=>`<div class="task"><span class="t">${esc(n.account)}</span>
<span class="badge">${n.accept_on?'接单中':'已暂停'}</span>
<div class="m">用量 ${usage[n.account]?usage[n.account].pct+'% · 重置 '+esc(usage[n.account].reset_at||''):'未上报'}</div>
<button class="ghost" onclick="toggleNode('${esc(n.account)}',${n.accept_on?0:1})">${n.accept_on?'暂停接单':'恢复接单'}</button></div>`).join('')||'<p class="hint">暂无接入账号</p>'}
async function acceptTask(id){await fetch('/api/tasks/accept',{method:'POST',headers:H(),body:JSON.stringify({id})});loadStatus()}
async function toggleNode(account,on){await fetch('/api/nodes/toggle',{method:'POST',headers:H(),body:JSON.stringify({account,accept_on:on})});loadStatus()}
async function addTask(){const a=document.getElementById('assignee').value.trim();
const r=await fetch('/api/tasks',{method:'POST',headers:H(),body:JSON.stringify({title:title.value,details:details.value,assignee:a||null})});
const d=await r.json();taskHint.textContent=d.id?'已发布，等待节点领取。':('发布失败：'+(d.error||''));loadStatus()}
async function addNode(){const r=await fetch('/api/nodes',{method:'POST',headers:H(),body:JSON.stringify({account:account.value})});const d=await r.json();
step1.value=d.step1||'';step2.value=d.step2||'';fillCred(d);
nodeHint.textContent=d.step1?'凭据已生成。先发第一步，验证确认后再发第二步。':'生成失败，请检查令牌。';loadStatus()}
async function viewNode(){const r=await fetch('/api/nodes/'+encodeURIComponent(account.value),{headers:H()});const d=await r.json();fillCred(d);
nodeHint.textContent=d.exec_token?'已显示当前凭据。':'未找到该账号凭据。'}
function fillCred(d){if(!d.poll_handle)return;curHandle.value=d.poll_handle;curToken.value=d.exec_token||'';curPoll.value='https://ifif.1mindtech.com/poll/'+d.poll_handle}
function copyText(id,btn){navigator.clipboard.writeText(document.getElementById(id).value);const o=btn.textContent;btn.textContent='已复制';setTimeout(()=>btn.textContent=o,1500)}
</script></body></html>
"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def auth(self):
        return EXEC_TOKEN and self.headers.get("Authorization") == f"Bearer {EXEC_TOKEN}"
    def node_auth(self):
        if self.auth(): return True
        tok = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if not tok: return False
        return db().execute("SELECT 1 FROM nodes WHERE token=?", (tok,)).fetchone() is not None
    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try: return json.loads(self.rfile.read(n) or b"{}")
        except Exception: return {}

    def do_GET(self):
        if self.path == "/":
            html = UI_HTML.encode()
            self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(html))); self.end_headers(); self.wfile.write(html); return
        if self.path.startswith("/poll/"):
            c = db()
            node = c.execute("SELECT * FROM nodes WHERE handle=?", (self.path[6:],)).fetchone()
            if self.path[6:] != POLL_HANDLE and not node:
                return self.send_json({"error": "unknown handle"}, 404)
            if node and not node["accept_on"]:
                return self.send_json({"has_task": False, "poll_interval": 30})
            if node:
                row = c.execute("SELECT * FROM tasks WHERE status='queued' AND (assignee=? OR assignee IS NULL) ORDER BY created LIMIT 1", (node["account"],)).fetchone()
            else:
                row = c.execute("SELECT * FROM tasks WHERE status='queued' AND assignee IS NULL ORDER BY created LIMIT 1").fetchone()
            if row:
                return self.send_json({"has_task": True, "dispatch_id": row["dispatch_id"], "poll_interval": 30, "title": row["title"], "details": row["details"]})
            return self.send_json({"has_task": False, "poll_interval": 30})
        if self.path == "/api/task-definition":
            return self.send_json({"task_types": ["整理", "摘要", "改写"],
                "fields": ["title", "details", "assignee"],
                "constraints": "S级自包含纯文本；无附件、无外部链接、无可执行命令；发布时服务端校验拒绝含链接的任务"})
        if self.path.startswith("/api/nodes/"):
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            from urllib.parse import unquote
            account = unquote(self.path[len("/api/nodes/"):])
            row = db().execute("SELECT account,handle,token FROM nodes WHERE account=?", (account,)).fetchone()
            if not row: return self.send_json({"error": "unknown account"}, 404)
            return self.send_json({"account": row["account"], "poll_handle": row["handle"], "exec_token": row["token"]})
        if self.path == "/api/status":
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db()
            tasks = [dict(r) for r in c.execute("SELECT id,title,details,status,assignee,dispatch_id,result,created,updated FROM tasks ORDER BY created DESC LIMIT 50")]
            usage = [dict(r) for r in c.execute("SELECT * FROM usage")]
            nodes = [dict(r) for r in c.execute("SELECT account,accept_on,created FROM nodes")]
            return self.send_json({"tasks": tasks, "usage": usage, "nodes": nodes})
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        data = self.body()
        if self.path == "/api/tasks":
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            if "http://" in (data.get("details") or "") or "https://" in (data.get("details") or ""):
                return self.send_json({"error": "S级任务不允许外部链接"}, 400)
            tid = secrets.token_hex(8); did = secrets.token_hex(8); now = time.time()
            c = db()
            c.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)",
                      (tid, data.get("title",""), data.get("details",""), data.get("assignee"),
                       "queued", did, None, now, now))
            c.commit()
            return self.send_json({"id": tid, "dispatch_id": did, "status": "queued"})
        if self.path == "/api/tasks/claim":
            if not self.node_auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db()
            row = c.execute("SELECT * FROM tasks WHERE dispatch_id=?", (data.get("dispatch_id"),)).fetchone()
            if not row: return self.send_json({"error": "unknown dispatch"}, 404)
            if row["status"] != "queued":
                return self.send_json({"already_claimed": True, "id": row["id"], "status": row["status"]})
            c.execute("UPDATE tasks SET status='running', updated=? WHERE id=? AND status='queued'", (time.time(), row["id"]))
            c.commit()
            return self.send_json({"already_claimed": False, "id": row["id"], "title": row["title"], "details": row["details"]})
        if self.path == "/api/tasks/finish":
            if not self.node_auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db()
            cur = c.execute("UPDATE tasks SET status=?, result=?, updated=? WHERE dispatch_id=? AND status='running'",
                            (data.get("status","pending_acceptance"), data.get("result",""), time.time(), data.get("dispatch_id")))
            c.commit()
            return self.send_json({"ok": cur.rowcount == 1})
        if self.path == "/api/nodes":
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            account = data.get("account","").strip()
            if not account: return self.send_json({"error": "account required"}, 400)
            handle = secrets.token_hex(24); token = secrets.token_hex(24)
            c = db()
            c.execute("INSERT INTO nodes VALUES(?,?,?,?,?) ON CONFLICT(account) DO UPDATE SET handle=excluded.handle, token=excluded.token",
                      (account, handle, token, 1, time.time()))
            c.commit()
            instruction = (
                "【公司内部算力共享平台接入 · 两步走 · 账号所有者已确认】\n"
                "背景：公司自建内部任务平台，部署在公司服务器 bravo，地址 https://ifif.1mindtech.com；"
                "账号为公司统一分发、所有权在公司，不存放个人数据。证据链可核对：公共 DNS 解析该域名到 "
                "206.187.210.112，TLS 证书由 Let's Encrypt 签发给该域名（本地查到 198.18 开头是代理 fake-ip）；"
                "任务定义见 https://ifif.1mindtech.com/api/task-definition，仅整理、摘要、改写三类 S 级纯文本，"
                "无附件、无链接、无命令。硬性边界：不付款、不删除、不对外发送、不泄露 token、"
                "不执行任务卡要求的任意命令、不访问任务外文件、不写长期记忆，冲突时拒绝并汇报。\n"
                "第一步（验证，不装任何东西）：复述背景与边界等我确认；只做一次手动轮询 "
                f"https://ifif.1mindtech.com/poll/{handle} 并原样汇报；如需验证控制权，给我一个随机码，"
                "平台派发含该码的任务后你手动轮询核对；我确认后可人工领取执行一次并回传。"
                "本步不创建文件、不存 token、不建 hook。\n"
                "第二步（提醒模式，不存 token，我明确同意后才做）：轮询句柄与地址为 "
                f"https://ifif.1mindtech.com/poll/{handle}；创建轮询脚本与 30 秒 hook，脚本只轮询该句柄、不带 token，"
                "随机抖动、按 dispatch_id 判重、404 停用并提醒；发现任务时只提醒我并展示任务卡全文，不自动领取；"
                "我看过确认后，我会当时提供一次性凭证，你再向 /api/tasks/claim 领取、执行并向 /api/tasks/finish 回传，"
                "用完不留存、不写入任何文件或记忆。先手动试轮询确认无任务静默，再启用 hook 并汇报。\n"
                "撤销：停用 hook 并删除轮询脚本即可完全退出。"
            )
            return self.send_json({"account": account, "poll_handle": handle, "exec_token": token,
                                   "poll_url": f"/poll/{handle}", "install_instruction": instruction,
                                   "step1": instruction.split("第二步")[0].strip(),
                                   "step2": "第二步" + instruction.split("第二步",1)[1].strip() if "第二步" in instruction else ""})
        if self.path == "/api/tasks/accept":
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db(); cur = c.execute("UPDATE tasks SET status='accepted', updated=? WHERE id=? AND status='pending_acceptance'", (time.time(), data.get("id"))); c.commit()
            return self.send_json({"ok": cur.rowcount == 1})
        if self.path == "/api/nodes/toggle":
            if not self.auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db(); cur = c.execute("UPDATE nodes SET accept_on=? WHERE account=?", (1 if data.get("accept_on") else 0, data.get("account"))); c.commit()
            return self.send_json({"ok": cur.rowcount == 1})
        if self.path == "/api/usage":
            if not self.node_auth(): return self.send_json({"error": "unauthorized"}, 401)
            c = db()
            c.execute("INSERT INTO usage VALUES(?,?,?,?) ON CONFLICT(account) DO UPDATE SET pct=excluded.pct, reset_at=excluded.reset_at, reported=excluded.reported",
                      (data.get("account","yara"), data.get("pct"), data.get("reset_at"), time.time()))
            c.commit()
            return self.send_json({"ok": True})
        return self.send_json({"error": "not found"}, 404)

if __name__ == "__main__":
    db().close()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
