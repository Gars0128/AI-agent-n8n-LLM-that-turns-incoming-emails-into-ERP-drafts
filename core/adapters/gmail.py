"""Intake adapter: Gmail. New mail in, review label and reply DRAFTS out. Nothing is ever sent."""
import base64
import json

from core.n8n import CONTINUE, code, http, if_true, manual, node, pg
from core.pdf import make_pdf


def gmail(name, params, **extra):
    return node(name, "n8n-nodes-base.gmail", 2.1, params, **extra)


def intake(g, cfg, y):
    """Gmail Trigger -> normalized email items. Returns the node that emits them (before the per-email loop)."""
    lane = g.lane(y)
    trig = lane.put(node("Gmail Trigger", "n8n-nodes-base.gmailTrigger", 1.3, {
        "pollTimes": {"item": [{"mode": "everyMinute"}]}, "simple": False,
        "filters": {"q": cfg["query"]} if cfg.get("query") else {}, "options": {"downloadAttachments": True}}))
    prep = lane.put(code("Prepare email", "prepare-email.js"))
    has_pdf = lane.put(if_true("Has PDF?", "={{ $json.has_pdf }}"))
    pdf = lane.put(node("Extract PDF text", "n8n-nodes-base.extractFromFile", 1.1,
                        {"operation": "pdf", "binaryPropertyName": "pdf", "options": {"joinPages": True, "keepSource": "json"}}, **CONTINUE), dy=-100)
    build = lane.put(code("Build classifier input", "build-input.js"))
    g.chain(trig, prep, has_pdf)
    g.link(has_pdf, pdf, 0)
    g.link(has_pdf, build, 1)
    g.link(pdf, build)
    return build


def finish(g, x, y, review_label, loop):
    """After the result: label the thread for a human when needed, create the reply draft, write the final log row."""
    lane = g.lane(y, x)
    human = lane.put(if_true("Needs a human?", "={{ $json.source === 'gmail' && $json.status !== 'draft_created' }}"))
    labels = lane.put(gmail("List labels", {"resource": "label", "operation": "getAll", "returnAll": True}, **CONTINUE), dy=-160)
    find = lane.put(code("Find review label", "find-label.js", cfg={"label": review_label}), dy=-160)
    missing = lane.put(if_true("Label missing?", "={{ !$json.id }}"), dy=-160)
    create = lane.put(gmail("Create label", {"resource": "label", "operation": "create", "name": review_label, "options": {}}, **CONTINUE), dy=-260)
    add = lane.put(gmail("Label for review", {"resource": "message", "operation": "addLabels",
                                              "messageId": "={{ $('Needs a human?').first().json.message_id }}",
                                              "labelIds": "={{ [$json.id] }}"}, **CONTINUE), dy=-160)
    keep = lane.put(code("Keep result", js="return [{ json: $('Needs a human?').first().json }];"), dy=-160)
    need = lane.put(if_true("Need reply draft?", "={{ $json.source === 'gmail' && !!$json.reply_body }}"))
    draft = lane.put(gmail("Create reply draft", {
        "resource": "draft", "operation": "create", "subject": "={{ $json.reply_subject }}", "emailType": "text",
        "message": "={{ $json.reply_body }}", "options": {"threadId": "={{ $json.thread_id }}", "sendTo": "={{ $json.sender }}"}}, **CONTINUE), dy=-100)
    mark = lane.put(code("Mark draft", "mark-draft.js"), dy=-100)
    log = lane.put(pg("Log result",
                      "update email_log set status = $2, erp_doc = $3, note = $4, nip = $5, iban = $6, reply_draft = $7, duration_ms = $8 where message_id = $1",
                      "={{ [$json.message_id, $json.status, $json.erp_doc, $json.note, $json.nip, $json.iban, $json.reply_draft, $json.duration_ms] }}"))
    g.link(human, labels, 0)
    g.link(human, need, 1)
    g.chain(labels, find, missing)
    g.link(missing, create, 0)
    g.link(missing, add, 1)
    g.chain(create, add, keep, need)
    g.link(need, draft, 0)
    g.link(need, log, 1)
    g.chain(draft, mark, log, loop)
    return human


def test_inbox(g, cases, x, y):
    """Manual tool: insert the capsule's test emails (PDFs included) into the inbox via messages.insert. Nothing is sent."""
    items = [{k: v for k, v in c.items() if not k.startswith("expected") and k != "pdf_text"}
             | ({"pdf_b64": base64.b64encode(make_pdf(c["pdf_text"].splitlines())).decode(), "pdf_name": f"{c['message_id']}.pdf"}
                if c.get("pdf_text") else {}) for c in cases]
    lane = g.lane(y, x)
    g.chain(lane.put(manual("Test: put test emails into Gmail inbox")),
            lane.put(code("Test emails with PDFs", js="return " + json.dumps(items, ensure_ascii=False) + ".map(c => ({ json: c }));")),
            lane.put(code("Build MIME", "build-mime.js")),
            lane.put(http("Insert into inbox", "POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages?internalDateSource=receivedTime",
                          "={{ JSON.stringify({ raw: $json.raw, labelIds: ['INBOX', 'UNREAD'] }) }}", cred="gmailOAuth2")))
