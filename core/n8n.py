"""n8n building blocks: node constructors, a tiny graph with left-to-right lanes, and import/publish via the n8n CLI."""
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = ROOT / "core" / "js"
CONTAINER = "inbox-to-erp-n8n-1"
CONTINUE = {"onError": "continueRegularOutput"}
RETRY = {"retryOnFail": True, "maxTries": 5, "waitBetweenTries": 5000}
PG_CRED = {"postgres": {"id": "pgLogLocal000001", "name": "Postgres log"}}
CRED_BY_TYPE = {  # node type (or http:credentialType) -> credential type the user creates in the n8n UI
    "n8n-nodes-base.gmailTrigger": "gmailOAuth2",
    "n8n-nodes-base.gmail": "gmailOAuth2",
    "n8n-nodes-base.httpRequest:gmailOAuth2": "gmailOAuth2",
    "@n8n/n8n-nodes-langchain.lmChatGoogleGemini": "googlePalmApi",
    "@n8n/n8n-nodes-langchain.lmChatXAiGrok": "xAiApi",
}


def node(name, ntype, version, params, **extra):
    return {"name": name, "type": ntype, "typeVersion": version, "position": [0, 0], "parameters": params, **extra}


def code(name, *files, cfg=None, js="", **extra):
    """Code node from core/js files; cfg is injected as `const CFG = {...}`."""
    src = (f"const CFG = {json.dumps(cfg, ensure_ascii=False)};\n" if cfg is not None else "")
    src += "\n".join((JS / f).read_text(encoding="utf-8") for f in files) + js
    return node(name, "n8n-nodes-base.code", 2, {"jsCode": src.strip()}, **extra)


def http(name, method, url, body=None, cred=None, credentials=None, **extra):
    p = {"method": method, "url": url, "options": {"timeout": 20000}}
    if cred:
        p |= {"authentication": "predefinedCredentialType", "nodeCredentialType": cred}
    if credentials:
        extra["credentials"] = credentials
    if body:
        p |= {"sendBody": True, "specifyBody": "json", "jsonBody": body}
    if method in ("GET", "PUT"):  # idempotent: safe to retry a dropped connection; a retried POST duplicates drafts
        extra = RETRY | extra
    return node(name, "n8n-nodes-base.httpRequest", 4.2, p, **extra)


def pg(name, query, params, **extra):
    return node(name, "n8n-nodes-base.postgres", 2.6,
                {"operation": "executeQuery", "query": query, "options": {"queryReplacement": params}}, credentials=PG_CRED, **extra)


def if_true(name, expr):
    return node(name, "n8n-nodes-base.if", 2.2, {
        "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                       "conditions": [{"id": "c1", "leftValue": expr, "rightValue": "",
                                       "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                       "combinator": "and"}, "options": {}})


def manual(name):
    return node(name, "n8n-nodes-base.manualTrigger", 1, {})


class Graph:
    """Nodes + edges. put() places a node on a lane, left to right; link() wires (src, dst, output, kind)."""

    def __init__(self):
        self.nodes, self.edges = [], []

    def put(self, n, x, y):
        n["position"] = [x, y]
        self.nodes.append(n)
        return n["name"]

    def lane(self, y, x=0, step=220):
        return Lane(self, x, y, step)

    def link(self, src, dst, out=0, kind="main"):
        self.edges.append((src, dst, out, kind))

    def chain(self, *names):
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    def sticky(self, text, x, y, w, h, color):
        self.put(node(text.split("\n")[0].strip("# "), "n8n-nodes-base.stickyNote", 1,
                      {"content": text, "width": w, "height": h, "color": color}), x, y)

    def workflow(self, wf_id, name, first=None):
        nodes = sorted(self.nodes, key=lambda n: n["name"] != first) if first else self.nodes  # n8n CLI starts at the first manual trigger
        names = [n["name"] for n in nodes]
        dup = {n for n in names if names.count(n) > 1}
        assert not dup, f"duplicate node names: {dup}"
        conns = {}
        for src, dst, out, kind in self.edges:
            assert src in names and dst in names, f"edge {src!r} -> {dst!r} uses an unknown node"
            outs = conns.setdefault(src, {}).setdefault(kind, [])
            outs.extend([] for _ in range(out + 1 - len(outs)))
            outs[out].append({"node": dst, "type": kind, "index": 0})
        for i, n in enumerate(nodes):
            n["id"] = f"{hashlib.md5(wf_id.encode()).hexdigest()[:8]}-0000-4000-8000-{i:012d}"
        return {"id": wf_id, "name": name, "active": False, "settings": {"executionOrder": "v1"}, "nodes": nodes, "connections": conns}


class Lane:
    def __init__(self, g, x, y, step):
        self.g, self.x, self.y, self.step = g, x, y, step

    def put(self, n, dy=0):
        name = self.g.put(n, self.x, self.y + dy)
        self.x += self.step
        return name


# ---------- n8n CLI ----------
def sh(cmd, stdin=None):
    r = subprocess.run(["docker", "exec", "-i", CONTAINER, "sh", "-c", cmd], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return r.stdout


def psql(sql, *flags):
    """Run SQL in the log database (stdin, stops at the first error). Returns stdout."""
    return subprocess.run(["docker", "exec", "-i", "inbox-to-erp-postgres-1", "psql", "-q", "-v", "ON_ERROR_STOP=1", *flags, "-U", "inbox", "-d", "inbox_log"],
                          input=sql, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def credentials():
    exported = json.loads(sh("n8n export:credentials --all --output=/tmp/c.json >/dev/null 2>&1; cat /tmp/c.json; rm -f /tmp/c.json") or "[]")
    return {c["type"]: {"id": c["id"], "name": c["name"]} for c in exported}


def import_credentials(new):
    sh("cat > /tmp/nc.json && n8n import:credentials --input=/tmp/nc.json >/dev/null; rm -f /tmp/nc.json", json.dumps(new))
    print("created credentials:", ", ".join(c["name"] for c in new))


def import_workflow(wf, creds, needed):
    for ctype in needed:
        if ctype not in creds:
            print(f"warning: no {ctype} credential in n8n yet; add it in the UI and re-run")
    wf = json.loads(json.dumps(wf))
    for n in wf["nodes"]:
        ctype = CRED_BY_TYPE.get(n["type"]) or CRED_BY_TYPE.get(f'{n["type"]}:{n["parameters"].get("nodeCredentialType")}')
        if ctype in creds:
            n["credentials"] = {ctype: creds[ctype]}
    print(sh("cat > /tmp/w.json && n8n import:workflow --input=/tmp/w.json 2>&1 | tail -1; rm -f /tmp/w.json", json.dumps(wf, ensure_ascii=False)).strip())
    sh(f"n8n publish:workflow --id={wf['id']} 2>&1 | tail -1")
    print("published", wf["name"])
