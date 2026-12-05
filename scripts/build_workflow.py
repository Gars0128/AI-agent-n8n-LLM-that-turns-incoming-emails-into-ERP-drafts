"""Build workflows/inbox-to-erp.json from prompts/ and test-emails/, then import it into the running n8n.

Usage: python scripts/build_workflow.py [--no-import]
The LLM is one sub-node ("Chat Model"); swap it in n8n for OpenAI / Anthropic / Ollama without touching anything else.
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
N8N = "inbox-to-erp-n8n-1"
WF_ID = "inboxToErpMain01"

PROMPT = (ROOT / "prompts" / "classifier.md").read_text(encoding="utf-8")
CASES = json.loads((ROOT / "test-emails" / "m2-cases.json").read_text(encoding="utf-8"))
TYPES = ["ORDER", "INQUIRY", "COST_INVOICE", "COMPLAINT", "OTHER"]

SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": TYPES},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "language": {"type": "string", "enum": ["pl", "de", "en", "other"]},
        "reason": {"type": "string"},
    },
    "required": ["type", "confidence", "language", "reason"],
}

PREPARE_JS = r"""
// shortcut: only the first PDF attachment is read; loop over all attachments when emails start carrying several.
return $input.all().map(item => {
  const j = item.json, bin = item.binary || {};
  const pdfKey = Object.keys(bin).find(k => bin[k].mimeType === 'application/pdf' || /\.pdf$/i.test(bin[k].fileName || ''));
  return {
    json: {
      source: 'gmail',
      message_id: j.id,
      received_at: j.date || null,
      sender: (j.from && j.from.value && j.from.value[0] && j.from.value[0].address) || (j.from && j.from.text) || '',
      subject: j.subject || '',
      body: String(j.text || '').slice(0, 8000),
      has_pdf: !!pdfKey,
      t0: Date.now(),
    },
    binary: pdfKey ? { pdf: bin[pdfKey] } : undefined,
  };
});
"""

LOAD_TESTS_JS = "const cases = " + json.dumps(CASES, ensure_ascii=False) + r""";
return cases.map(c => ({ json: { ...c, source: 'test', received_at: null, has_pdf: !!c.pdf_text, t0: Date.now() } }));
"""

BUILD_INPUT_JS = r"""
// Gmail+PDF items carry the PDF text in `text` (Extract From File); test items carry `pdf_text`.
return $input.all().map(({ json: j }) => {
  const pdf = String(j.pdf_text || (j.has_pdf ? j.text || '' : '')).slice(0, 8000);
  return { json: {
    source: j.source, message_id: j.message_id, received_at: j.received_at, sender: j.sender, subject: j.subject,
    body: j.body, pdf_text: pdf, expected_type: j.expected_type || null, t0: j.t0,
    llm_input: `From: ${j.sender}\nSubject: ${j.subject}\n\n${j.body}` + (pdf ? `\n\n--- PDF attachment ---\n${pdf}` : ''),
  } };
});
"""

FINALIZE_JS = r"""
const THRESHOLD = 0.8; // below this a human reviews the email
return $input.all().map((item, i) => {
  const src = $('Build classifier input').itemMatching(i).json;
  const o = item.json.output;
  const ok = !!(o && o.type);
  const confidence = ok ? Number(o.confidence) : null;
  const status = !ok ? 'error' : (o.type === 'OTHER' || confidence < THRESHOLD) ? 'needs_review' : 'classified';
  return { json: {
    message_id: src.message_id, source: src.source, received_at: src.received_at || null,
    sender: src.sender, subject: src.subject, has_pdf: !!src.pdf_text,
    type: ok ? o.type : null, confidence, language: ok ? o.language : null,
    reason: ok ? o.reason : String(item.json.error || 'no classifier output').slice(0, 500),
    expected_type: src.expected_type, status,
    duration_ms: Date.now() - src.t0, // shortcut: measured per batch, so items in one poll share the wait
  } };
});
"""


def code(name, js, x, y):
    return {"name": name, "type": "n8n-nodes-base.code", "typeVersion": 2, "position": [x, y], "parameters": {"jsCode": js.strip()}}


def build() -> dict:
    nodes = [
        {"name": "Gmail Trigger", "type": "n8n-nodes-base.gmailTrigger", "typeVersion": 1.3, "position": [0, 0],
         "parameters": {"pollTimes": {"item": [{"mode": "everyMinute"}]}, "simple": False, "filters": {}, "options": {"downloadAttachments": True}}},
        code("Prepare email", PREPARE_JS, 220, 0),
        {"name": "Has PDF?", "type": "n8n-nodes-base.if", "typeVersion": 2.2, "position": [440, 0],
         "parameters": {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                                       "conditions": [{"id": "has-pdf", "leftValue": "={{ $json.has_pdf }}", "rightValue": "",
                                                       "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                                       "combinator": "and"}, "options": {}}},
        {"name": "Extract PDF text", "type": "n8n-nodes-base.extractFromFile", "typeVersion": 1.1, "position": [660, -100],
         "parameters": {"operation": "pdf", "binaryPropertyName": "pdf", "options": {"joinPages": True, "keepSource": "json"}},
         "onError": "continueRegularOutput"},
        {"name": "Run 10 test emails", "type": "n8n-nodes-base.manualTrigger", "typeVersion": 1, "position": [0, 260], "parameters": {}},
        code("Load test emails", LOAD_TESTS_JS, 220, 260),
        code("Build classifier input", BUILD_INPUT_JS, 880, 80),
        {"name": "Classify email", "type": "@n8n/n8n-nodes-langchain.informationExtractor", "typeVersion": 1.2, "position": [1100, 80],
         "parameters": {"text": "={{ $json.llm_input }}", "schemaType": "manual", "inputSchema": json.dumps(SCHEMA, indent=2),
                        "options": {"systemPromptTemplate": PROMPT}},
         "onError": "continueRegularOutput"},
        {"name": "Chat Model", "type": "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", "typeVersion": 1.2, "position": [1100, 300],
         "parameters": {"modelName": "models/gemini-3.5-flash-lite", "options": {"temperature": 0}}},
        code("Finalize", FINALIZE_JS, 1360, 80),
        {"name": "Log to Postgres", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6, "position": [1580, 80],
         "parameters": {"operation": "upsert", "schema": {"__rl": True, "mode": "list", "value": "public"},
                        "table": {"__rl": True, "mode": "list", "value": "email_log"},
                        "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": ["message_id"], "schema": []},
                        "options": {}},
         "credentials": {"postgres": {"id": "pgLogLocal000001", "name": "Postgres log"}}},
    ]
    for i, n in enumerate(nodes):
        n["id"] = f"00000000-0000-4000-8000-{i:012d}"
    main = lambda *targets: {"main": [[{"node": t, "type": "main", "index": 0} for t in targets]]}
    connections = {
        "Gmail Trigger": main("Prepare email"),
        "Prepare email": main("Has PDF?"),
        "Has PDF?": {"main": [[{"node": "Extract PDF text", "type": "main", "index": 0}], [{"node": "Build classifier input", "type": "main", "index": 0}]]},
        "Extract PDF text": main("Build classifier input"),
        "Run 10 test emails": main("Load test emails"),
        "Load test emails": main("Build classifier input"),
        "Build classifier input": main("Classify email"),
        "Classify email": main("Finalize"),
        "Finalize": main("Log to Postgres"),
        "Chat Model": {"ai_languageModel": [[{"node": "Classify email", "type": "ai_languageModel", "index": 0}]]},
    }
    return {"id": WF_ID, "name": "inbox-to-erp: classify + log", "active": False, "settings": {"executionOrder": "v1"},
            "nodes": nodes, "connections": connections}


def sh(cmd: str, stdin: str | None = None) -> str:
    r = subprocess.run(["docker", "exec", "-i", N8N, "sh", "-c", cmd], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return r.stdout


def import_to_n8n(wf: dict) -> None:
    # Link credentials the user created in the n8n UI (Gmail, LLM) by type, so a re-import keeps them.
    creds = json.loads(sh("n8n export:credentials --all --output=/tmp/c.json >/dev/null 2>&1; cat /tmp/c.json; rm -f /tmp/c.json") or "[]")
    by_type = {c["type"]: {"id": c["id"], "name": c["name"]} for c in creds}
    for node, ctype in (("Gmail Trigger", "gmailOAuth2"), ("Chat Model", "googlePalmApi")):
        if ctype in by_type:
            next(n for n in wf["nodes"] if n["name"] == node)["credentials"] = {ctype: by_type[ctype]}
    print(sh("cat > /tmp/w.json && n8n import:workflow --input=/tmp/w.json 2>&1 | tail -1; rm -f /tmp/w.json", json.dumps(wf, ensure_ascii=False)).strip())


if __name__ == "__main__":
    wf = build()
    (ROOT / "workflows" / "inbox-to-erp.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote workflows/inbox-to-erp.json")
    if "--no-import" not in sys.argv:
        import_to_n8n(wf)
