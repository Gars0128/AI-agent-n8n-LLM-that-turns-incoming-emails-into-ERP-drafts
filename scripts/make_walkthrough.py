"""Render the README walkthrough: docs/walkthrough.mp4 + docs/walkthrough.gif.

Emails, pipeline and results are drawn as slides; the ERPNext screens are real screenshots of the running demo.
Run after a clean demo run: python scripts/reset_demo.py --capsule termohurt, then "Test: run test emails" (and the SLA check) in n8n.
Needs: playwright (python -m playwright install chromium), ffmpeg, ERPNext on :8080, Postgres log.
"""
import base64
import html
import json
import pathlib
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import capsule as cap  # noqa: E402

ERP = "http://localhost:8080"
W, H = 1280, 720
FADE = 0.5

LOG = {r[0]: r[1:] for r in (l.split("|") for l in subprocess.run(
    ["docker", "exec", "inbox-to-erp-postgres-1", "psql", "-U", "inbox", "-d", "inbox_log", "-At", "-c",
     "select message_id, coalesce(type,''), status, coalesce(erp_doc,''), duration_ms from email_log where capsule = 'termohurt' order by message_id"],
    capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines() if l)}
ALL = cap.tests(cap.load("termohurt"))
CASES = [c for c in ALL if c["message_id"] != "pdf-brandt"]  # the PDF order gets its own first row
EXPECTED = {c["message_id"]: c["expected_type"] for c in ALL}
PDF_ORDER = next(c["pdf_text"] for c in ALL if c["message_id"] == "pdf-brandt")
SO = LOG["pdf-brandt"][2].split()[-1]
HOLD_PI = LOG["test-11"][2].split()[-1]
ISSUE = LOG["test-07"][2].split()[-1]
BIURO = [l.split("|") for l in subprocess.run(
    ["docker", "exec", "inbox-to-erp-postgres-1", "psql", "-U", "inbox", "-d", "inbox_log", "-At", "-c",
     "select id, supplier, invoice_no, gross, coalesce(hold_reason, '') from biuro_cost_invoices order by id"],
    capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines() if l]
WF = json.loads((ROOT / "workflows/termohurt.json").read_text(encoding="utf-8"))
e = html.escape

CSS = """
*{box-sizing:border-box;margin:0}
body{width:1280px;height:720px;font-family:'Segoe UI',Inter,system-ui,sans-serif;background:#0f172a;color:#e2e8f0;overflow:hidden}
.head{height:108px;padding:26px 48px 0;display:flex;gap:18px;align-items:flex-start}
.step{background:#38bdf8;color:#0f172a;font-weight:800;border-radius:10px;padding:6px 14px;font-size:20px;margin-top:4px}
h1{font-size:34px;font-weight:700;color:#fff} .sub{font-size:19px;color:#94a3b8;margin-top:4px}
.body{height:612px;padding:0 48px 36px;display:flex;gap:28px;align-items:flex-start}
.shot{border-radius:12px;overflow:hidden;box-shadow:0 20px 50px #0008;border:1px solid #334155;align-self:flex-start}
.shot img{display:block}
.notes{flex:1;display:flex;flex-direction:column;gap:14px;padding-top:6px}
.note{background:#1e293b;border-left:4px solid #38bdf8;border-radius:8px;padding:12px 16px;font-size:18px;line-height:1.35}
.note b{color:#fff} .warn{border-color:#f59e0b} .ok{border-color:#22c55e}
.card{background:#fff;color:#0f172a;border-radius:12px;box-shadow:0 20px 50px #0008}
.mono{font-family:Consolas,'Cascadia Mono',monospace}
.tag{display:inline-block;border-radius:6px;padding:2px 8px;font-size:13px;font-weight:700}
"""
TYPE_COLOR = {"ORDER": "#2563eb", "INQUIRY": "#7c3aed", "COST_INVOICE": "#0891b2", "COMPLAINT": "#dc2626", "OTHER": "#64748b"}


def page(step, title, sub, body):
    badge = f'<div class="step">{step}</div>' if step else ""
    return (f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div class="head">{badge}'
            f'<div><h1>{title}</h1><div class="sub">{sub}</div></div></div><div class="body">{body}</div></body></html>')


def img(png, width, crop_h=None):
    src = "data:image/png;base64," + base64.b64encode(png).decode()
    style = f"height:{crop_h}px;overflow:hidden" if crop_h else ""
    return f'<div class="shot" style="{style}"><img src="{src}" style="width:{width}px"></div>'


def notes(*items):
    return '<div class="notes">' + "".join(f'<div class="note {c}">{t}</div>' for c, t in items) + "</div>"


def erp_shots(pw):
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.request.post(f"{ERP}/api/method/login", data={"usr": "Administrator", "pwd": "admin"})

    def shot(path, bottom=False):
        pg.goto(ERP + path)
        pg.wait_for_timeout(3000)
        if bottom:
            pg.mouse.move(700, 500)
            pg.mouse.wheel(0, 5000)
            pg.wait_for_timeout(1200)
        return pg.screenshot()

    out = {"so": shot(f"/desk/sales-order/{SO}"), "pi": shot(f"/desk/purchase-invoice/{HOLD_PI}"),
           "pi_bottom": shot(f"/desk/purchase-invoice/{HOLD_PI}", bottom=True),
           "issue": shot(f"/desk/issue/{ISSUE}", bottom=True), "leads": shot("/desk/lead")}
    b.close()
    return out


def workflow_svg(wf, w=1184, h=540):
    """The real generated n8n graph (main pipeline), one dot per node, coloured by what it talks to."""
    keep = [n for n in wf["nodes"] if n["type"] != "n8n-nodes-base.stickyNote" and n["position"][1] < 500]
    pos = {n["name"]: n["position"] for n in keep}
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    kx, ky = (w - 160) / (max(xs) - min(xs)), (h - 130) / (max(ys) - min(ys))
    at = lambda p: (140 + (p[0] - min(xs)) * kx, 70 + (p[1] - min(ys)) * ky)
    kind = lambda t: ("#a855f7" if "langchain" in t else "#f97316" if "httpRequest" in t else "#22c55e" if "postgres" in t
                      else "#ef4444" if "gmail" in t.lower() else "#38bdf8" if t.endswith(("if", "switch", "splitInBatches")) else "#94a3b8")
    lines = []
    for src, outs in wf["connections"].items():
        for branch in (b for kind_ in outs.values() for b in kind_):
            for c in branch or []:
                if src in pos and c["node"] in pos:
                    (x1, y1), (x2, y2) = at(pos[src]), at(pos[c["node"]])
                    lines.append(f'<path d="M{x1:.0f},{y1:.0f} C{(x1 + x2) / 2:.0f},{y1:.0f} {(x1 + x2) / 2:.0f},{y2:.0f} {x2:.0f},{y2:.0f}" '
                                 'stroke="#475569" stroke-width="1.6" fill="none"/>')
    dots = "".join(f'<rect x="{at(p)[0] - 9:.0f}" y="{at(p)[1] - 9:.0f}" width="18" height="18" rx="4" fill="{kind(n["type"])}"/>'
                   for n in keep for p in [n["position"]])
    lane = lambda name, y: f'<text x="0" y="{at([0, y])[1] + 5:.0f}" fill="#e2e8f0" font-size="15" font-weight="600">{name}</text>'
    lanes = "".join(lane(t, y) for t, y in [("Order", -1120), ("Inquiry", -820), ("Invoice", -520), ("Complaint", -220), ("Other → review", 80)])
    bands = "".join(f'<text x="{at([x, 0])[0]:.0f}" y="24" fill="#38bdf8" font-size="16" font-weight="700" text-anchor="middle">{t}</text>'
                    for t, x in [("intake", 300), ("classify (LLM)", 2000), ("extract → checks → act", 4300), ("review + log", 7800)])
    legend = "".join(f'<rect x="{130 + i * 170}" y="{h - 22}" width="14" height="14" rx="3" fill="{c}"/>'
                     f'<text x="{150 + i * 170}" y="{h - 10}" fill="#94a3b8" font-size="14">{t}</text>'
                     for i, (c, t) in enumerate([("#a855f7", "LLM"), ("#f97316", "ERPNext API"), ("#22c55e", "Postgres"),
                                                 ("#ef4444", "Gmail"), ("#38bdf8", "routing"), ("#94a3b8", "code")]))
    return f'<svg width="{w}" height="{h}" font-family="Segoe UI, sans-serif">{"".join(lines)}{dots}{lanes}{bands}{legend}</svg>'


def scenes(s):
    inbox_rows = [("einkauf@waermetechnik-brandt.example", "Bestellung BW-7790", True, "ORDER")] + [
        (c["sender"], c["subject"], bool(c.get("pdf_text")), c["expected_type"]) for c in CASES]
    rows = "".join(
        f'<div style="display:flex;gap:14px;padding:9px 18px;border-bottom:1px solid #e2e8f0;font-size:16px;'
        f'{"background:#e0f2fe;font-weight:600" if i == 0 else ""}"><span style="width:330px;color:#475569">{e(f)}</span>'
        f'<span style="flex:1">{e(sub)}</span><span style="width:70px;white-space:nowrap">{"📎 PDF" if pdf else ""}</span></div>'
        for i, (f, sub, pdf, _) in enumerate(inbox_rows))
    pdf_lines = "<br>".join(e(l) for l in PDF_ORDER.splitlines())
    boxes = [("📥", "Gmail Trigger", "new email + PDF"), ("📄", "PDF → text", "Extract From File"),
             ("🧠", "LLM classifier", "ORDER · INQUIRY · INVOICE<br>COMPLAINT · OTHER"),
             ("🔎", "Extract + match", "lines → catalog codes<br>KW 51 → 18-12-2026"),
             ("🧾", "ERPNext draft", "Sales Order (Draft)"), ("✉️", "Reply draft", "in the sender's language")]
    flow = '<div style="display:flex;align-items:center;gap:10px;margin-top:20px">' + '<div style="font-size:30px;color:#38bdf8">→</div>'.join(
        f'<div style="background:#1e293b;border:2px solid {"#38bdf8" if i in (2, 3, 4) else "#334155"};border-radius:12px;'
        f'width:170px;height:180px;padding:14px;text-align:center"><div style="font-size:34px">{ic}</div>'
        f'<div style="font-weight:700;font-size:17px;margin-top:6px;color:#fff">{t}</div>'
        f'<div style="font-size:13.5px;color:#94a3b8;margin-top:4px">{d}</div></div>' for i, (ic, t, d) in enumerate(boxes)) + "</div>"
    branches = "".join(
        f'<div style="flex:1;background:#1e293b;border-radius:10px;padding:12px 14px;border-top:4px solid {TYPE_COLOR[t]}">'
        f'<div style="font-weight:700;color:#fff">{n}</div><div style="color:#94a3b8;font-size:15px;margin-top:4px">{d}</div></div>'
        for t, n, d in [("ORDER", "Order", "draft Sales Order + reply"), ("INQUIRY", "Inquiry", "Lead + reply"),
                        ("COST_INVOICE", "Supplier invoice", "NIP/IBAN + VAT white list → draft PI or HOLD"),
                        ("COMPLAINT", "Complaint", "Issue + reply, 24 h SLA"), ("OTHER", "Unsure / other", "label “Do sprawdzenia”")])
    results = "".join(
        f'<div style="display:flex;gap:12px;padding:6px 0;border-bottom:1px solid #334155;font-size:15.5px">'
        f'<span style="width:110px" class="mono">{k}</span><span class="tag" style="background:{TYPE_COLOR.get(v[0], "#64748b")};color:#fff;width:120px;text-align:center">{v[0]}</span>'
        f'<span style="width:130px;color:{"#22c55e" if v[1] == "draft_created" else "#f59e0b"}">{v[1]}</span>'
        f'<span style="flex:1;color:#cbd5e1">{e(v[2])}</span><span style="color:#94a3b8">{int(v[3]) / 1000:.1f} s</span></div>'
        for k, v in LOG.items())
    secs = [int(v[3]) for v in LOG.values()]
    reply = (f"Guten Tag,<br><br>vielen Dank für Ihre Bestellung BW-7790. Wir haben sie unter der Nummer {SO} erfasst. "
             "Die Auftragsbestätigung mit Liefertermin folgt nach Prüfung.<br><br>Mit freundlichen Grüßen<br>TermoHurt Sp. z o.o.")
    return [
        (3.5, page("", "inbox-to-erp", "Emails in → ERP drafts out. n8n + LLM + ERPNext.",
                   '<div style="margin:60px auto;text-align:center"><div style="font-size:64px;font-weight:800;color:#fff;line-height:1.15">'
                   'An email arrives.<br><span style="color:#38bdf8">Seconds later</span>, a draft in the ERP.</div>'
                   '<div style="font-size:24px;color:#94a3b8;margin-top:34px">Polish · German · English · PDF attachments<br>'
                   'Nothing is sent, submitted or paid without a human.</div></div>')),
        (4.5, page("1", "Emails arrive in the inbox", "12 test emails: orders, inquiries, invoices, complaints, noise",
                   f'<div class="card" style="width:1184px;overflow:hidden">{rows}</div>')),
        (5.5, page("1", "A German customer orders by PDF", "No item codes for most lines, delivery date as a calendar week",
                   '<div class="card" style="width:430px;padding:22px;font-size:16px;line-height:1.5;align-self:flex-start">'
                   '<b>From:</b> einkauf@waermetechnik-brandt.example<br><b>Subject:</b> Bestellung BW-7790<br><br>'
                   'Sehr geehrte Damen und Herren,<br>anbei unsere Bestellung als PDF.<br><br>'
                   '<span style="background:#fee2e2;color:#b91c1c;border-radius:6px;padding:4px 10px;font-weight:600">📎 BW-7790.pdf</span></div>'
                   f'<div class="card mono" style="flex:1;padding:22px;font-size:14px;line-height:1.55;white-space:nowrap;overflow:hidden">{pdf_lines}</div>')),
        (6.5, page("2", "n8n reads, classifies and extracts", "One workflow; the LLM is one swappable node (Grok / Gemini / OpenAI / Ollama)",
                   f'<div style="width:100%;margin-top:60px">{flow}<div style="display:flex;gap:12px;margin-top:50px">{branches}</div></div>')),
        (6.5, page("2", "This is the real n8n workflow", f"{len(WF['nodes'])} nodes, generated from the capsule config by core/ · one lane per email type",
                   workflow_svg(WF))),
        (7, page("3", "A draft Sales Order appears in ERPNext", "Real ERPNext screen, created by the workflow",
                 img(s["so"], 840, 525) + notes(("ok", f"<b>{SO}</b> · status <b>Draft</b>"),
                                                ("", "German lines → catalog codes<br><b>Umwälzpumpe 25-60 → TH-SP-PUMP-25</b>"),
                                                ("", "<b>KW 51</b> → delivery <b>18-12-2026</b>"),
                                                ("", "Prices from the ERP price list, <b>not</b> from the LLM"),
                                                ("warn", "A human reviews and clicks <b>Submit</b>")))),
        (5, page("3", "A reply waits in Drafts — in German", "Created as a Gmail draft. Never sent automatically.",
                 '<div class="card" style="width:760px;padding:26px;font-size:18px;line-height:1.5">'
                 '<div style="color:#64748b;font-size:15px">To: einkauf@waermetechnik-brandt.example<br>Subject: Re: Bestellung BW-7790</div>'
                 f'<hr style="margin:14px 0;border:none;border-top:1px solid #e2e8f0">{reply}'
                 '<div style="margin-top:18px"><span class="tag" style="background:#fef3c7;color:#92400e">DRAFT · not sent</span></div></div>'
                 + notes(("", "Language detected by the LLM"), ("", "Order number from ERPNext"), ("ok", "One click to send — by a person")))),
        (6.5, page("4", "Supplier invoice with a new bank account → HOLD", "NIP + IBAN checksums, Polish VAT white list, account history",
                   img(s["pi"], 840, 525) + notes(("warn", f"<b>{HOLD_PI}</b> created as Draft with tag <b>HOLD</b>"),
                                                  ("", "Account is <b>not on the VAT white list</b> for this NIP"),
                                                  ("", "Account <b>differs</b> from this supplier's earlier invoices"),
                                                  ("ok", "Classic invoice fraud caught before anyone pays")))),
        (5, page("4", "The reason is written on the invoice", "So accounting sees why it is on hold",
                 img(s["pi_bottom"], 840, 525) + notes(("warn", "HOLD – do not pay before checking: …"),
                                                       ("", "Same text in the invoice remarks")))),
        (5.5, page("5", "Complaint → Issue, escalated after 24 h", "An hourly check raises priority of complaints left open",
                   img(s["issue"], 840, 525) + notes(("", "Email → <b>Issue</b> + reply draft"),
                                                     ("warn", "Open &gt; 24 h → priority <b>High</b> + comment"),
                                                     ("", "Newsletters and auto-replies get the Gmail label <b>Do sprawdzenia</b>")))),
        (6.5, page("6", "Every email is logged", "Postgres log → metrics: automatic vs human, time per email",
                   f'<div style="width:100%;margin-top:20px">{results}</div>')),
        (4.5, page("", "Results on 12 test emails", "",
                   '<div style="display:flex;gap:26px;margin:120px auto 0">' + "".join(
                       f'<div style="background:#1e293b;border-radius:16px;width:260px;padding:30px;text-align:center">'
                       f'<div style="font-size:54px;font-weight:800;color:{c}">{v}</div><div style="font-size:19px;color:#94a3b8;margin-top:8px">{t}</div></div>'
                       for v, t, c in [(f"{sum(v[0] == EXPECTED.get(k) for k, v in LOG.items())}/{len(LOG)}", "classified correctly", "#22c55e"),
                                       (f"{sum(secs) / len(secs) / 1000:.1f} s", "average per email", "#38bdf8"),
                                       ("1/1" if LOG["test-11"][1] == "on_hold" else "0/1", "swapped bank account caught", "#f59e0b"), ("0", "emails or payments sent automatically", "#fff")]) + "</div>")),
        (7, page("7", "Same core, new client = one folder", "capsules/biuro-demo: an accounting office, built from config only, zero core changes",
                 '<div class="card mono" style="width:470px;padding:22px 26px;font-size:16.5px;line-height:1.55;white-space:pre">'
                 '<b>core/</b>            <span style="color:#64748b"># same for every client</span>\n'
                 '  pipeline.py     <span style="color:#64748b"># the 8 stages</span>\n'
                 '  adapters/       <span style="color:#64748b"># Gmail · ERPNext · table</span>\n'
                 '  js/             <span style="color:#64748b"># checks, mapping</span>\n'
                 '<b>capsules/</b>        <span style="color:#64748b"># one folder per client</span>\n'
                 '  <b style="color:#2563eb">termohurt/</b>     <span style="color:#64748b"># wholesaler → ERPNext</span>\n'
                 '  <b style="color:#0891b2">biuro-demo/</b>    <span style="color:#64748b"># invoices → table</span>\n'
                 '    capsule.json\n    prompts/  schemas/\n    test-emails/</div>'
                 '<div style="flex:1"><div style="font-size:17px;color:#94a3b8;margin-bottom:10px">biuro-demo result: cost invoice register</div>'
                 + "".join(f'<div style="display:flex;gap:12px;padding:8px 0;border-bottom:1px solid #334155;font-size:15.5px">'
                           f'<span style="width:28px;color:#94a3b8">{r[0]}</span><span style="width:230px">{e(r[1])}</span>'
                           f'<span style="width:80px;text-align:right">{e(r[3])}</span>'
                           f'<span style="flex:1;color:{"#f59e0b" if r[4] else "#22c55e"}">{"HOLD: " + ("bank account changed" if "differs" in r[4] else "invalid NIP" if "checksum" in r[4] else e(r[4][:40])) if r[4] else "ready to book"}</span></div>'
                           for r in BIURO) + '</div>')),
        (3.5, page("", "inbox-to-erp", "n8n · LLM (swappable) · ERPNext · Postgres · Docker",
                   '<div style="margin:70px auto;text-align:center;font-size:26px;color:#cbd5e1;line-height:1.7">'
                   'One core, any client: a new use case is a folder in capsules/.<br>Runs locally with Docker. Test data only · drafts only · no secrets in git.<br>'
                   '<span style="color:#38bdf8">See the README for setup and limits.</span></div>')),
    ]


def main():
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp())
    with sync_playwright() as pw:
        sc = scenes(erp_shots(pw))
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        for i, (_, doc) in enumerate(sc):
            pg.set_content(doc)
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(tmp / f"{i:02}.png"))
        b.close()
    durs = [d for d, _ in sc]
    args, chain, last, offset = [], [], "0:v", 0.0
    for i, d in enumerate(durs):
        args += ["-loop", "1", "-t", str(d), "-i", str(tmp / f"{i:02}.png")]
    for i in range(1, len(durs)):
        offset += durs[i - 1] - FADE
        out = f"v{i}"
        chain.append(f"[{last}][{i}:v]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[{out}]")
        last = out
    mp4 = docs / "walkthrough.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, "-filter_complex", ";".join(chain), "-map", f"[{last}]",
                    "-r", "25", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "20", str(mp4)], check=True)
    gif = docs / "walkthrough.gif"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
                    "fps=4,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",  # < 3 MB for mobile
                    str(gif)], check=True)
    for f in (mp4, gif):
        print(f"wrote {f.relative_to(ROOT)} ({f.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
