"""Workflow side of checks that need I/O before the pure JS check runs (core/js/checks.js).

Each function puts its nodes on the lane, links them after output `out` of `prev`, and returns (last node, {io name: node the JS reads}).
"""
import json

from core.n8n import CONTINUE, code, http, if_true, pg

WL_API = "https://wykazpodatnikowvat.mf.gov.pl/api"


def _field(extract, check, key, default):
    """JS expression: digits-only value of an extracted field (e.g. the NIP) of the email in the loop."""
    return f"String($('{extract}').first().json.output?.[{json.dumps(check.get(key, default))}] || '').replace(/\\D/g, '')"


def account_history(lane, label, extract, check, capsule, prev, out):
    nip = _field(extract, check, "tax_id", "nip")
    n = lane.put(pg(f"{label} · account history",
                    "select iban from email_log where capsule = $3 and nip = $1 and iban is not null and message_id <> $2 "
                    "and status = 'draft_created' order by logged_at desc limit 1",
                    f"={{{{ [{nip}, $('Received').first().json.message_id, {json.dumps(capsule)}] }}}}", alwaysOutputData=True))
    lane.g.link(prev, n, out)
    return n, {"account_history": n}


def pl_vat_white_list(lane, label, extract, check, capsule, prev, out):
    nip = _field(extract, check, "tax_id", "nip")
    g = lane.g
    cached = lane.put(pg(f"{label} · white list cache",
                         "select response from wl_cache where nip = $1 and (day = current_date or day is null) order by day nulls first limit 1",
                         f"={{{{ [{nip} || '-'] }}}}", alwaysOutputData=True))
    hit = lane.put(if_true(f"{label} · cached?", "={{ !!$json.response }}"))
    call = lane.put(http(f"{label} · call white list", "GET", f"={{{{ '{WL_API}/search/nip/' + {nip} + '?date=' + $now.toFormat('yyyy-MM-dd') }}}}",
                         **CONTINUE), dy=160)
    # shortcut: the register allows 100 searches/day per IP; the cache keeps it to one call per NIP per day.
    save = lane.put(pg(f"{label} · save white list",
                       "insert into wl_cache (nip, day, response) select $1, current_date, $2::jsonb where $3::boolean "
                       "on conflict (nip, day) do update set response = excluded.response returning response",
                       f"={{{{ [{nip}, JSON.stringify($json), !!$json.result] }}}}", alwaysOutputData=True), dy=160)
    merged = lane.put(code(f"{label} · white list", js="return [{ json: { response: $input.first().json.response ?? null } }];"))
    g.link(prev, cached, out)
    g.link(cached, hit)
    g.link(hit, merged, 0)
    g.link(hit, call, 1)
    g.chain(call, save, merged)
    return merged, {"white_list": merged}


IO = {"account_history": account_history, "pl_vat_white_list": pl_vat_white_list}
