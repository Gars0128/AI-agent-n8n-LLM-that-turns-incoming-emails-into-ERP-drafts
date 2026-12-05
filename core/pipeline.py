"""The fixed pipeline every capsule runs through:

  intake -> normalize -> classify -> extract -> checks -> act -> review -> log

Stages are the same for every client. What varies comes from the capsule (types, prompts, schemas, checks, mapping,
replies) and from adapters (intake: Gmail; targets: ERPNext, Postgres table; LLM: Grok / Gemini).
"""
import hashlib
import json
import os

from core import capsule as cap
from core.adapters import erpnext, gmail, pgtable
from core.checks import IO
from core.n8n import CONTINUE, RETRY, Graph, code, if_true, manual, node, pg

TARGETS = {"erpnext": erpnext, "pgtable": pgtable}
LLMS = {  # pace = seconds between emails, for free-tier rate limits
    "grok": {"type": "@n8n/n8n-nodes-langchain.lmChatXAiGrok", "version": 1, "model": "grok-4-1-fast-non-reasoning", "key": "model", "pace": 1},
    "gemini": {"type": "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", "version": 1.2, "model": "models/gemini-3.5-flash-lite", "key": "modelName", "pace": 8},
}
R = "$('Received').first().json"  # the email currently in the loop


def workflow_id(c):
    return "cap" + hashlib.sha1(c["name"].encode()).hexdigest()[:13]


def llm(c):
    cfg = LLMS[os.environ.get("LLM_PROVIDER", c.get("llm", {}).get("provider", "grok"))]
    return cfg | {"model": os.environ.get("LLM_MODEL", c.get("llm", {}).get("model", cfg["model"]))}


def classification_schema(c):
    return json.dumps({"type": "object", "properties": {
        "type": {"type": "string", "enum": [*c["types"], "OTHER"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "language": {"type": "string", "enum": [*c["languages"], "other"]},
        "reason": {"type": "string"},
    }, "required": ["type", "confidence", "language", "reason"]}, indent=1)


def extractor(name, prompt, schema):
    return node(name, "@n8n/n8n-nodes-langchain.informationExtractor", 1.2, {
        "text": f"={{{{ {R}.llm_input }}}}", "schemaType": "manual", "inputSchema": schema,
        "options": {"systemPromptTemplate": "=" + prompt}}, **CONTINUE, **RETRY)


def build(c, first=None):
    g, model = Graph(), llm(c)
    types = list(c["types"])
    replies = cap.replies(c)

    # intake + normalize
    g.sticky(f"## {c['title']}\nCapsule `capsules/{c['name']}` on the shared core. Every target document is a DRAFT; a human approves it.",
             -60, -560, 1380, 300, 7)
    normalized = gmail.intake(g, c["intake"], 0)
    test = g.put(manual("Test: run test emails"), 0, 300)
    load = g.put(code("Load test emails", js="return " + json.dumps(cap.tests(c), ensure_ascii=False) +
                      ".map(c => ({ json: { ...c, source: 'test', received_at: null, thread_id: null, has_pdf: !!c.pdf_text } }));"), 220, 300)
    g.chain(test, load, normalized)

    # classify + log, one email at a time
    lane = g.lane(80, 1100)
    loop = lane.put(node("One email at a time", "n8n-nodes-base.splitInBatches", 3, {"batchSize": 1, "options": {}}))
    received = lane.put(code("Received", "received.js"))
    previous = lane.put(pg("Find previous run", "select erp_doc, status from email_log where message_id = $1", "={{ [$json.message_id] }}",
                           alwaysOutputData=True))
    new = lane.put(if_true("New email?", "={{ !$json.erp_doc && $json.status !== 'needs_review' }}"))
    pace = lane.put(node("Pace LLM calls", "n8n-nodes-base.wait", 1.1, {"resume": "timeInterval", "amount": model["pace"], "unit": "seconds"}))
    classify = lane.put(extractor("Classify email", cap.text(c, c["classify"]["prompt"]), classification_schema(c)))
    chat = g.put(node("Chat Model", model["type"], model["version"], {model["key"]: model["model"], "options": {"temperature": 0}}), 2200, 400)
    final = lane.put(code("Finalize classification", "finalize-classification.js", cfg={"threshold": c["classify"]["threshold"], "capsule": c["name"]}))
    log = lane.put(node("Log classification", "n8n-nodes-base.postgres", 2.6, {
        "operation": "upsert", "schema": {"__rl": True, "mode": "list", "value": "public"},
        "table": {"__rl": True, "mode": "list", "value": "email_log"},
        "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": ["message_id"], "schema": []},
        "options": {}}, credentials={"postgres": {"id": "pgLogLocal000001", "name": "Postgres log"}}))
    route = lane.put(node("Route by type", "n8n-nodes-base.switch", 3.2, {
        "mode": "expression", "numberOutputs": len(types) + 1,
        "output": f"={{{{ $json.status === 'classified' && {json.dumps(types)}.includes($json.type) ? {json.dumps(types)}.indexOf($json.type) : {len(types)} }}}}"}))
    g.chain(normalized, loop)
    g.link(loop, received, 1)
    g.chain(received, previous, new)
    g.link(new, pace, 0)
    g.link(new, loop, 1)
    g.chain(pace, classify, final, log, route)
    g.link(chat, classify, 0, "ai_languageModel")

    # extract -> checks -> act, one lane per type
    x0, results = lane.x + 200, []
    for i, t in enumerate(types):
        cfg, y = c["types"][t], 80 + (i - len(types)) * 300
        label = cfg.get("label", t.title())
        tl = g.lane(y, x0)
        prev, out, nodes = route, i, {"lookup": {}, "io": {}}
        if "extract" in cfg:
            ex = tl.put(extractor(f"{label} · extract", cap.text(c, cfg["extract"]["prompt"]), cap.text(c, cfg["extract"]["schema"])))
            g.link(prev, ex, out)
            g.link(chat, ex, 0, "ai_languageModel")
            prev, out, nodes["extract"] = ex, 0, ex
        for name in dict.fromkeys(ch["lookup"] for ch in cfg.get("checks", []) if "lookup" in ch):
            lk = c["lookups"][name]
            n = tl.put(code(f"{label} · lookup {name}", js=f"return [{{ json: {{ data: {cap.text(c, lk['file'])} }} }}];") if "file" in lk
                       else TARGETS[c["targets"][lk["target"]]["adapter"]].lookup(f"{label} · lookup {name}", lk, c["targets"][lk["target"]]))
            g.link(prev, n, out)
            prev, out, nodes["lookup"][name] = n, 0, n
        for ch in cfg.get("checks", []):
            if ch["use"] in IO:
                prev, io = IO[ch["use"]](tl, label, nodes["extract"], ch, c["name"], prev, out)
                out, nodes["io"] = 0, nodes["io"] | io
        act, target = cfg["act"], c["targets"][cfg["act"]["target"]]
        prep = tl.put(code(f"{label} · prepare", "lib-match.js", "lib-checks.js", "lib-map.js", "checks.js", "prepare.js", cfg={
            "checks": cfg.get("checks", []), "vars": cfg.get("vars", {}), "map": act["map"], "dedupe": act.get("dedupe"),
            "texts": {"hold_comment": act["hold"]["comment"]} if act.get("hold") else {}, "nodes": nodes}, **CONTINUE))
        g.link(prev, prep, out)
        exits, rcfg = TARGETS[target["adapter"]].act(tl, label, act, target, prep)
        res = g.put(code(f"{label} · result", "lib-map.js", "lib-result.js", "result.js",
                         cfg=rcfg | {"act": True, "reply": replies.get(t) if cfg.get("reply") else None}), x0 + 3000, y)
        for n, o in exits:
            g.link(n, res, o)
        results.append(res)
    review = g.put(code("Review · result", "lib-map.js", "lib-result.js", "result.js", cfg={"act": False}), x0 + 3000, 80)
    g.link(route, review, len(types))
    results.append(review)

    # review + log
    done = gmail.finish(g, x0 + 3400, 80, c["review"]["label"], loop)
    for r in results:
        g.link(r, done)

    # schedules + test tools
    for j, s in enumerate(c.get("schedules", [])):
        TARGETS[c["targets"][s["target"]]["adapter"]].escalate(g, s, c["targets"][s["target"]], 1400, 700 + j * 360)
    gmail.test_inbox(g, cap.tests(c), 0, 560)
    return g.workflow(workflow_id(c), f"inbox-to-erp · {c['name']}", first)

