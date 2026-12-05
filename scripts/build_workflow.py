"""Build the single n8n workflow "inbox-to-erp" from prompts/, schemas/, n8n-code/ and test-emails/, then import and publish it.

Usage: python scripts/build_workflow.py [--no-import] [--cli-start "<manual trigger name>"]

One workflow, five entry points:
  Gmail Trigger                          production: every new email -> ERP draft + reply draft (nothing is ever sent)
  Test: run test emails                  the cases in test-emails/ straight into the pipeline (no Gmail)
  Test: put test emails into Gmail inbox inserts the same cases (with PDFs) into the inbox via messages.insert; nothing is sent
  Every hour / Test: run SLA check now   complaints open > 24 h get priority High + an escalation comment

Emails go through the pipeline one at a time (Loop Over Items). The LLM is one sub-node ("Chat Model") shared by every
AI step: swap it for OpenAI / Anthropic / Ollama in one place. Re-running this script overwrites edits made in the n8n UI.
--cli-start only matters for `n8n execute`, which starts at the first manual trigger in node order.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from make_test_pdf import make_pdf  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
N8N = "inbox-to-erp-n8n-1"
WF_ID = "inboxToErpMain01"
ERP = "http://erpnext-frontend-1:8080"  # shared Docker network, see docker-compose.yml
WL_API = "https://wykazpodatnikowvat.mf.gov.pl/api"
REVIEW_LABEL = "Do sprawdzenia"
SLA_HOURS = 24
ERP_CRED = {"erpNextApi": {"id": "erpnextLocal0001", "name": "ERPNext local"}}
PG_CRED = {"postgres": {"id": "pgLogLocal000001", "name": "Postgres log"}}
CRED_BY_TYPE = {  # node type (or http:credentialType) -> credential the user creates in the n8n UI
    "n8n-nodes-base.gmailTrigger": "gmailOAuth2",
    "n8n-nodes-base.gmail": "gmailOAuth2",
    "n8n-nodes-base.httpRequest:gmailOAuth2": "gmailOAuth2",
    "@n8n/n8n-nodes-langchain.lmChatGoogleGemini": "googlePalmApi",
    "@n8n/n8n-nodes-langchain.lmChatXAiGrok": "xAiApi",
}
# The one LLM every AI step uses. LLM_PROVIDER=grok|gemini, LLM_MODEL overrides the model; pace = seconds between emails (free-tier rate limits).
LLMS = {
    "grok": {"type": "@n8n/n8n-nodes-langchain.lmChatXAiGrok", "version": 1, "model": "grok-4-1-fast-non-reasoning", "key": "model", "pace": 1},
    "gemini": {"type": "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", "version": 1.2, "model": "models/gemini-3.5-flash-lite", "key": "modelName", "pace": 8},
}
LLM = LLMS[os.environ.get("LLM_PROVIDER", "grok")]
LLM_MODEL = os.environ.get("LLM_MODEL", LLM["model"])
R = "$('Received').first().json"  # the email currently in the loop
NIP = "String($('Extract invoice').first().json.output?.nip || '').replace(/\\D/g, '')"

read = lambda p: (ROOT / p).read_text(encoding="utf-8")
CONTINUE = {"onError": "continueRegularOutput"}
RETRY = {"retryOnFail": True, "maxTries": 5, "waitBetweenTries": 5000}


# ---------- node helpers ----------
def node(name, ntype, version, pos, params, **extra):
    return {"name": name, "type": ntype, "typeVersion": version, "position": list(pos), "parameters": params, **extra}


def code(name, pos, *files, js="", **extra):
    src = "\n".join(read(f"n8n-code/{f}") for f in files) + js
    return node(name, "n8n-nodes-base.code", 2, pos, {"jsCode": src.strip()}, **extra)


def http(name, pos, method, url, body=None, cred="erpNextApi", **extra):
    p = {"method": method, "url": url, "options": {"timeout": 20000}}
    if cred:
        p |= {"authentication": "predefinedCredentialType", "nodeCredentialType": cred}
        if cred == "erpNextApi":
            extra["credentials"] = ERP_CRED
    if body:
        p |= {"sendBody": True, "specifyBody": "json", "jsonBody": body}
    if method in ("GET", "PUT"):  # idempotent: safe to retry a dropped connection; POST is not (duplicate drafts)
        extra = RETRY | extra
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, p, **extra)


def erp_list(doctype, fields, filters=None):
    q = {"fields": json.dumps(fields), "limit_page_length": "0"}
    if filters:
        q["filters"] = json.dumps(filters)
    return f"{ERP}/api/resource/{urllib.parse.quote(doctype)}?{urllib.parse.urlencode(q)}"


def pg(name, pos, query, params, **extra):
    return node(name, "n8n-nodes-base.postgres", 2.6, pos,
                {"operation": "executeQuery", "query": query, "options": {"queryReplacement": params}},
                credentials=PG_CRED, **extra)


def if_true(name, pos, expr):
    return node(name, "n8n-nodes-base.if", 2.2, pos, {
        "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                       "conditions": [{"id": "c1", "leftValue": expr, "rightValue": "",
                                       "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                       "combinator": "and"}, "options": {}})


def extractor(name, pos, prompt, schema):
    return node(name, "@n8n/n8n-nodes-langchain.informationExtractor", 1.2, pos, {
        "text": f"={{{{ {R}.llm_input }}}}", "schemaType": "manual",
        "inputSchema": read(f"schemas/{schema}"), "options": {"systemPromptTemplate": "=" + read(f"prompts/{prompt}")},
    }, **CONTINUE, **RETRY)


def gmail(name, pos, params, **extra):
    return node(name, "n8n-nodes-base.gmail", 2.1, pos, params, **extra)


def sticky(text, pos, width, height, color):
    return node(text.split("\n")[0].strip("# "), "n8n-nodes-base.stickyNote", 1, pos,
                {"content": text, "width": width, "height": height, "color": color})


# ---------- the workflow ----------
def test_cases():
    cases = json.loads(read("test-emails/m2-cases.json"))
    cases.append({"message_id": "pdf-brandt", "sender": "einkauf@waermetechnik-brandt.example", "subject": "Bestellung BW-7790",
                  "body": "Anbei unsere Bestellung. Bitte um Auftragsbestätigung.", "pdf_text": read("test-emails/order-brandt-de.txt"),
                  "expected_type": "ORDER"})
    return cases


def build(cli_start=None):
    cases = test_cases()
    for_inbox = [{k: v for k, v in c.items() if k not in ("pdf_text", "expected_type")}
                 | ({"pdf_b64": base64.b64encode(make_pdf(c["pdf_text"].splitlines())).decode(), "pdf_name": f"{c['message_id']}.pdf"}
                    if c.get("pdf_text") else {}) for c in cases]
    sla_cutoff = f"$now.minus({{ hours: {SLA_HOURS} }}).toFormat('yyyy-MM-dd HH:mm:ss')"

    nodes = [
        # notes
        sticky("## 1. Intake\nNew Gmail message -> text + first PDF attachment -> one email at a time.", (-60, -160), 1380, 520, 7),
        sticky("## 2. Classify + log\nSkip emails already done, classify with the LLM, write the row to Postgres (email_log).", (1340, -160), 1900, 520, 4),
        sticky("## 3. One branch per email type\nEvery ERP document is a DRAFT. A human approves it in ERPNext.\n"
               "ORDER -> Sales Order · INQUIRY -> Lead · COST_INVOICE -> Purchase Invoice (+ NIP / account / VAT white list, HOLD) · "
               "COMPLAINT -> Issue · OTHER / unsure -> review", (3260, -700), 3300, 1500, 5),
        sticky("## 4. Finish\nLabel 'Do sprawdzenia' when a human must look, reply DRAFT in the sender's language (never sent), final log row.",
               (6600, -160), 2000, 520, 6),
        sticky("## Test tools\nRun test emails: straight into the pipeline.\nPut test emails into Gmail inbox: inserts them, nothing is sent.",
               (-60, 900), 1380, 560, 3),
        sticky(f"## Complaint SLA\nEvery hour: Issues open > {SLA_HOURS} h -> priority High + escalation comment.", (1340, 900), 1460, 300, 2),

        # 1. intake
        node("Gmail Trigger", "n8n-nodes-base.gmailTrigger", 1.3, (0, 0), {
            "pollTimes": {"item": [{"mode": "everyMinute"}]}, "simple": False, "filters": {}, "options": {"downloadAttachments": True}}),
        code("Prepare email", (220, 0), "prepare-email.js"),
        if_true("Has PDF?", (440, 0), "={{ $json.has_pdf }}"),
        node("Extract PDF text", "n8n-nodes-base.extractFromFile", 1.1, (660, -100),
             {"operation": "pdf", "binaryPropertyName": "pdf", "options": {"joinPages": True, "keepSource": "json"}}, **CONTINUE),
        code("Build classifier input", (880, 80), "build-input.js"),
        node("One email at a time", "n8n-nodes-base.splitInBatches", 3, (1100, 80), {"batchSize": 1, "options": {}}),

        # 2. classify + log
        code("Received", (1400, 80), "received.js"),
        pg("Find previous run", (1600, 80), "select erp_doc, status from email_log where message_id = $1",
           "={{ [$json.message_id] }}", alwaysOutputData=True),
        if_true("New email?", (1800, 80), "={{ !$json.erp_doc && $json.status !== 'needs_review' }}"),
        # shortcut: fixed pause per email for free-tier LLM rate limits (~15 req/min); drop it on a paid model.
        node("Pace LLM calls", "n8n-nodes-base.wait", 1.1, (2000, 80), {"resume": "timeInterval", "amount": LLM["pace"], "unit": "seconds"}),
        node("Classify email", "@n8n/n8n-nodes-langchain.informationExtractor", 1.2, (2200, 80), {
            "text": f"={{{{ {R}.llm_input }}}}", "schemaType": "manual", "inputSchema": read("schemas/classification.json"),
            "options": {"systemPromptTemplate": read("prompts/classifier.md")}}, **CONTINUE, **RETRY),
        node("Chat Model", LLM["type"], LLM["version"], (2200, 300), {LLM["key"]: LLM_MODEL, "options": {"temperature": 0}}),
        code("Finalize classification", (2420, 80), "finalize-classification.js"),
        node("Log classification", "n8n-nodes-base.postgres", 2.6, (2640, 80), {
            "operation": "upsert", "schema": {"__rl": True, "mode": "list", "value": "public"},
            "table": {"__rl": True, "mode": "list", "value": "email_log"},
            "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": ["message_id"], "schema": []},
            "options": {}}, credentials=PG_CRED),
        code("Route", (2860, 80), "route.js"),
        node("Switch by type", "n8n-nodes-base.switch", 3.2, (3060, 80), {
            "mode": "expression", "numberOutputs": 5,
            "output": "={{ ['ORDER', 'INQUIRY', 'COST_INVOICE', 'COMPLAINT', 'REVIEW'].indexOf($json.route) }}"}),

        # 3a. ORDER
        extractor("Extract order", (3400, -500), "order.md", "order.json"),
        http("Get items", (3620, -500), "GET", erp_list("Item", ["item_code", "item_name"], [["disabled", "=", 0]])),
        http("Get prices", (3840, -500), "GET", erp_list("Item Price", ["item_code", "price_list_rate"], [["price_list", "=", "Standard Selling"]])),
        http("Get customers", (4060, -500), "GET", erp_list("Customer", ["name", "customer_name", "tax_id"])),
        code("Build Sales Order", (4280, -500), "lib-match.js", "build-sales-order.js", **CONTINUE),
        http("Create Sales Order", (4500, -500), "POST", f"{ERP}/api/resource/Sales%20Order", "={{ JSON.stringify($json.so) }}", **CONTINUE),
        code("Order result", (6300, -500), "lib-result.js", "order-result.js"),
        # 3b. INQUIRY
        extractor("Extract inquiry", (3400, -260), "inquiry.md", "inquiry.json"),
        http("Find lead", (3620, -260), "GET",
             f"={{{{ '{ERP}/api/resource/Lead?fields=' + encodeURIComponent('[\"name\"]') + '&filters=' + encodeURIComponent(JSON.stringify([['email_id', '=', {R}.sender]])) }}}}"),
        if_true("Lead exists?", (3840, -260), "={{ ($json.data || []).length > 0 }}"),
        code("Build lead", (4060, -180), "build-lead.js"),
        http("Create Lead", (4280, -180), "POST", f"{ERP}/api/resource/Lead", "={{ JSON.stringify($json.lead) }}", **CONTINUE),
        code("Inquiry result", (6300, -260), "lib-result.js", "inquiry-result.js"),
        # 3c. COST_INVOICE
        extractor("Extract invoice", (3400, 80), "invoice.md", "invoice.json"),
        http("Get suppliers", (3620, 80), "GET", erp_list("Supplier", ["name", "supplier_name", "tax_id"])),
        pg("Get account history", (3840, 80),
           "select iban from email_log where nip = $1 and iban is not null and message_id <> $2 and status = 'draft_created' order by logged_at desc limit 1",
           f"={{{{ [{NIP}, {R}.message_id] }}}}", alwaysOutputData=True),
        pg("Get white list cache", (4060, 80),
           "select response from wl_cache where nip = $1 and (day = current_date or day is null) order by day nulls first limit 1",
           f"={{{{ [{NIP} || '-'] }}}}", alwaysOutputData=True),
        if_true("Cached?", (4280, 80), "={{ !!$json.response }}"),
        http("Call white list", (4500, 240), "GET", f"={{{{ '{WL_API}/search/nip/' + {NIP} + '?date=' + $now.toFormat('yyyy-MM-dd') }}}}",
             cred=None, **CONTINUE),
        # shortcut: the API allows 100 searches/day per IP; the cache keeps it to one call per NIP per day.
        pg("Save white list cache", (4720, 240),
           "insert into wl_cache (nip, day, response) select $1, current_date, $2::jsonb where $3::boolean "
           "on conflict (nip, day) do update set response = excluded.response returning response",
           f"={{{{ [{NIP}, JSON.stringify($json), !!$json.result] }}}}", alwaysOutputData=True),
        code("Check invoice", (4940, 80), "lib-checks.js", "check-invoice.js", **CONTINUE),
        http("Create Purchase Invoice", (5160, 80), "POST", f"{ERP}/api/resource/Purchase%20Invoice", "={{ JSON.stringify($json.pi) }}", **CONTINUE),
        if_true("HOLD?", (5380, 80), "={{ $('Check invoice').first().json.reasons.length > 0 && !!$json.data?.name }}"),
        http("Tag HOLD", (5600, 0), "POST", f"{ERP}/api/method/frappe.desk.doctype.tag.tag.add_tag",  # tags show in list view and form
             "={{ JSON.stringify({ tag: 'HOLD', dt: 'Purchase Invoice', dn: $json.data.name }) }}", **CONTINUE),
        http("Comment HOLD reason", (5820, 0), "POST", f"{ERP}/api/resource/Comment",  # remarks are buried in a tab; the timeline is not
             "={{ JSON.stringify({ comment_type: 'Comment', reference_doctype: 'Purchase Invoice', "
             "reference_name: $('Create Purchase Invoice').first().json.data.name, "
             "content: 'HOLD – do not pay before checking: ' + $('Check invoice').first().json.reasons.join('; ') }) }}", **CONTINUE),
        code("Invoice result", (6300, 80), "lib-result.js", "invoice-result.js"),
        # 3d. COMPLAINT
        http("Create Issue", (3400, 420), "POST", f"{ERP}/api/resource/Issue",
             f"={{{{ JSON.stringify({{ subject: {R}.subject || 'Reklamacja', raised_by: {R}.sender, priority: 'Medium', "
             f"description: ({R}.body + ({R}.pdf_text ? '\\n\\n--- PDF ---\\n' + {R}.pdf_text : '')).slice(0, 10000) }}) }}}}", **CONTINUE),
        code("Complaint result", (6300, 420), "lib-result.js", "complaint-result.js"),
        # 3e. REVIEW (OTHER, low confidence, classifier error)
        code("Review result", (6300, 640), "lib-result.js", "review-result.js"),

        # 4. finish
        if_true("Needs a human?", (6700, 80), "={{ $json.source === 'gmail' && $json.status !== 'draft_created' }}"),
        gmail("List labels", (6900, -80), {"resource": "label", "operation": "getAll", "returnAll": True}, **CONTINUE),
        code("Find review label", (7100, -80), "find-label.js"),
        if_true("Label missing?", (7300, -80), "={{ !$json.id }}"),
        gmail("Create label", (7500, -160), {"resource": "label", "operation": "create", "name": REVIEW_LABEL, "options": {}}, **CONTINUE),
        gmail("Label for review", (7700, -80), {"resource": "message", "operation": "addLabels",
                                                 "messageId": "={{ $('Needs a human?').first().json.message_id }}",
                                                 "labelIds": "={{ [$json.id] }}"}, **CONTINUE),
        code("Keep result", (7900, -80), js="return [{ json: $('Needs a human?').first().json }];"),
        if_true("Need reply draft?", (8100, 80), "={{ $json.source === 'gmail' && !!$json.reply_body }}"),
        gmail("Create reply draft", (8300, -20), {
            "resource": "draft", "operation": "create", "subject": "={{ $json.reply_subject }}", "emailType": "text",
            "message": "={{ $json.reply_body }}", "options": {"threadId": "={{ $json.thread_id }}", "sendTo": "={{ $json.sender }}"}}, **CONTINUE),
        code("Mark draft", (8500, -20), "mark-draft.js"),
        pg("Log result", (8700, 80),
           "update email_log set status = $2, erp_doc = $3, note = $4, nip = $5, iban = $6, reply_draft = $7, duration_ms = $8 where message_id = $1",
           "={{ [$json.message_id, $json.status, $json.erp_doc, $json.note, $json.nip, $json.iban, $json.reply_draft, $json.duration_ms] }}"),

        # test tools
        node("Test: run test emails", "n8n-nodes-base.manualTrigger", 1, (0, 1000), {}),
        code("Load test emails", (220, 1000), js="return " + json.dumps(cases, ensure_ascii=False) +
             ".map(c => ({ json: { ...c, source: 'test', received_at: null, thread_id: null, has_pdf: !!c.pdf_text } }));"),
        node("Test: put test emails into Gmail inbox", "n8n-nodes-base.manualTrigger", 1, (0, 1240), {}),
        code("Test emails with PDFs", (220, 1240), js="return " + json.dumps(for_inbox, ensure_ascii=False) + ".map(c => ({ json: c }));"),
        code("Build MIME", (440, 1240), "build-mime.js"),
        http("Insert into inbox", (660, 1240), "POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages?internalDateSource=receivedTime",
             "={{ JSON.stringify({ raw: $json.raw, labelIds: ['INBOX', 'UNREAD'] }) }}", cred="gmailOAuth2"),

        # complaint SLA
        node("Every hour", "n8n-nodes-base.scheduleTrigger", 1.2, (1400, 1000), {"rule": {"interval": [{"field": "hours", "hoursInterval": 1}]}}),
        node("Test: run SLA check now", "n8n-nodes-base.manualTrigger", 1, (1400, 1160), {}),
        http("Get overdue issues", (1620, 1000), "GET",
             f"={{{{ '{ERP}/api/resource/Issue?limit_page_length=0&fields=' + encodeURIComponent('[\"name\",\"subject\"]') + '&filters=' + "
             f"encodeURIComponent(JSON.stringify([['status', '=', 'Open'], ['priority', '!=', 'High'], ['creation', '<', {sla_cutoff}]])) }}}}"),
        code("Split overdue", (1840, 1000), "split-overdue.js"),
        http("Raise priority", (2060, 1000), "PUT", f"={{{{ '{ERP}/api/resource/Issue/' + encodeURIComponent($json.name) }}}}", '={"priority": "High"}'),
        http("Add escalation comment", (2280, 1000), "POST", f"{ERP}/api/resource/Comment",
             "={{ JSON.stringify({ comment_type: 'Comment', reference_doctype: 'Issue', reference_name: $('Split overdue').item.json.name, "
             f"content: 'Eskalacja: zgłoszenie otwarte dłużej niż {SLA_HOURS} h, priorytet podniesiony na High.' }}) }}}}"),
    ]
    if cli_start:  # n8n execute starts at the first manual trigger in node order
        nodes.sort(key=lambda n: n["name"] != cli_start)

    edges = [
        ("Gmail Trigger", "Prepare email"), ("Prepare email", "Has PDF?"), ("Has PDF?", "Extract PDF text", 0),
        ("Has PDF?", "Build classifier input", 1), ("Extract PDF text", "Build classifier input"),
        ("Test: run test emails", "Load test emails"), ("Load test emails", "Build classifier input"),
        ("Build classifier input", "One email at a time"), ("One email at a time", "Received", 1),
        ("Received", "Find previous run"), ("Find previous run", "New email?"),
        ("New email?", "Pace LLM calls", 0), ("New email?", "One email at a time", 1),
        ("Pace LLM calls", "Classify email"), ("Classify email", "Finalize classification"),
        ("Finalize classification", "Log classification"), ("Log classification", "Route"), ("Route", "Switch by type"),
        ("Switch by type", "Extract order", 0), ("Switch by type", "Extract inquiry", 1), ("Switch by type", "Extract invoice", 2),
        ("Switch by type", "Create Issue", 3), ("Switch by type", "Review result", 4),
        ("Extract order", "Get items"), ("Get items", "Get prices"), ("Get prices", "Get customers"),
        ("Get customers", "Build Sales Order"), ("Build Sales Order", "Create Sales Order"), ("Create Sales Order", "Order result"),
        ("Extract inquiry", "Find lead"), ("Find lead", "Lead exists?"), ("Lead exists?", "Inquiry result", 0),
        ("Lead exists?", "Build lead", 1), ("Build lead", "Create Lead"), ("Create Lead", "Inquiry result"),
        ("Extract invoice", "Get suppliers"), ("Get suppliers", "Get account history"), ("Get account history", "Get white list cache"),
        ("Get white list cache", "Cached?"), ("Cached?", "Check invoice", 0), ("Cached?", "Call white list", 1),
        ("Call white list", "Save white list cache"), ("Save white list cache", "Check invoice"),
        ("Check invoice", "Create Purchase Invoice"), ("Create Purchase Invoice", "HOLD?"), ("HOLD?", "Tag HOLD", 0), ("HOLD?", "Invoice result", 1), ("Tag HOLD", "Comment HOLD reason"), ("Comment HOLD reason", "Invoice result"),
        ("Create Issue", "Complaint result"),
        *[(r, "Needs a human?") for r in ("Order result", "Inquiry result", "Invoice result", "Complaint result", "Review result")],
        ("Needs a human?", "List labels", 0), ("Needs a human?", "Need reply draft?", 1),
        ("List labels", "Find review label"), ("Find review label", "Label missing?"),
        ("Label missing?", "Create label", 0), ("Label missing?", "Label for review", 1), ("Create label", "Label for review"),
        ("Label for review", "Keep result"), ("Keep result", "Need reply draft?"),
        ("Need reply draft?", "Create reply draft", 0), ("Need reply draft?", "Log result", 1),
        ("Create reply draft", "Mark draft"), ("Mark draft", "Log result"), ("Log result", "One email at a time"),
        *[("Chat Model", n, 0, "ai_languageModel") for n in ("Classify email", "Extract order", "Extract inquiry", "Extract invoice")],
        ("Test: put test emails into Gmail inbox", "Test emails with PDFs"), ("Test emails with PDFs", "Build MIME"),
        ("Build MIME", "Insert into inbox"),
        ("Every hour", "Get overdue issues"), ("Test: run SLA check now", "Get overdue issues"), ("Get overdue issues", "Split overdue"), ("Split overdue", "Raise priority"),
        ("Raise priority", "Add escalation comment"),
    ]
    conns = {}
    for e in edges:  # (from, to) | (from, to, output) | (from, to, output, type)
        src, dst = e[0], e[1]
        out = e[2] if len(e) > 2 else 0
        kind = e[3] if len(e) > 3 else "main"
        outs = conns.setdefault(src, {}).setdefault(kind, [])
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": dst, "type": kind, "index": 0})
    names = [n["name"] for n in nodes]
    assert len(names) == len(set(names)), "duplicate node name"
    assert all(e[0] in names and e[1] in names for e in edges), "edge to unknown node"
    for i, n in enumerate(nodes):
        n["id"] = f"1b0e2e70-0000-4000-8000-{i:012d}"
    return {"id": WF_ID, "name": "inbox-to-erp", "active": False, "settings": {"executionOrder": "v1"}, "nodes": nodes, "connections": conns}


# ---------- n8n CLI ----------
def sh(cmd, stdin=None):
    r = subprocess.run(["docker", "exec", "-i", N8N, "sh", "-c", cmd], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return r.stdout


def env():
    f = ROOT / ".env"
    return dict(l.split("=", 1) for l in f.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#")) if f.exists() else {}


def local_creds(have):
    """ERPNext + Postgres credentials come from .env (n8n encrypts them on import); Gmail and the LLM key are added in the UI."""
    e, out = env(), []
    if "erpNextApi" not in have and e.get("ERPNEXT_API_KEY"):
        out.append({**ERP_CRED["erpNextApi"], "type": "erpNextApi", "data": {
            "apiKey": e["ERPNEXT_API_KEY"], "apiSecret": e["ERPNEXT_API_SECRET"], "environment": "selfHosted", "domain": ERP}})
    if "postgres" not in have and e.get("POSTGRES_PASSWORD"):
        out.append({**PG_CRED["postgres"], "type": "postgres", "data": {
            "host": "postgres", "port": 5432, "database": e["POSTGRES_DB"], "user": e["POSTGRES_USER"], "password": e["POSTGRES_PASSWORD"]}})
    return out


def n8n_import(wf):
    exported = json.loads(sh("n8n export:credentials --all --output=/tmp/c.json >/dev/null 2>&1; cat /tmp/c.json; rm -f /tmp/c.json") or "[]")
    creds = {c["type"]: {"id": c["id"], "name": c["name"]} for c in exported}
    new = local_creds(creds)
    if new:
        sh("cat > /tmp/nc.json && n8n import:credentials --input=/tmp/nc.json >/dev/null; rm -f /tmp/nc.json", json.dumps(new))
        creds |= {c["type"]: {"id": c["id"], "name": c["name"]} for c in new}
        print("created credentials:", ", ".join(c["name"] for c in new))
    for needed in ("gmailOAuth2", CRED_BY_TYPE[LLM["type"]]):
        if needed not in creds:
            print(f"warning: no {needed} credential in n8n yet; add it in the UI and re-run")
    wf = json.loads(json.dumps(wf))
    for n in wf["nodes"]:
        ctype = CRED_BY_TYPE.get(n["type"]) or CRED_BY_TYPE.get(f'{n["type"]}:{n["parameters"].get("nodeCredentialType")}')
        if ctype in creds:
            n["credentials"] = {ctype: creds[ctype]}
    print(sh("cat > /tmp/w.json && n8n import:workflow --input=/tmp/w.json 2>&1 | tail -1; rm -f /tmp/w.json", json.dumps(wf, ensure_ascii=False)).strip())
    sh(f"n8n publish:workflow --id={WF_ID} 2>&1 | tail -1")
    print("published", wf["name"])


if __name__ == "__main__":
    start = sys.argv[sys.argv.index("--cli-start") + 1] if "--cli-start" in sys.argv else None
    wf = build()
    out = ROOT / "workflows" / "inbox-to-erp.json"
    out.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for old in ("main", "email", "sla", "label", "inject", "m1-smoke"):
        (ROOT / "workflows" / f"{old}.json").unlink(missing_ok=True)
    print("wrote", out.relative_to(ROOT))
    if "--no-import" not in sys.argv:
        n8n_import(build(start) if start else wf)
