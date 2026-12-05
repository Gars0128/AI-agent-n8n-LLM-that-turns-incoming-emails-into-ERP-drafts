Extract the purchase order from this email (and its PDF text) sent to TermoHurt Sp. z o.o., a heat pump wholesaler.
- One entry in items per ordered product line. Do not invent lines; ignore delivery addresses and signatures.
- code: only a product code that is literally written (e.g. TH-HP-08M), otherwise empty.
- name_pl: translate the product name to Polish heat-pump trade terms (e.g. "Umwälzpumpe" -> "pompa obiegowa", "Wandkonsole" -> "konsola ścienna", "Luft-Wasser-Wärmepumpe" -> "pompa ciepła powietrze-woda"). Keep sizes and numbers.
- qty: a number. Units like "Stk", "szt.", "pcs", "kpl." go to unit.
- requested_delivery_date: convert to YYYY-MM-DD. A calendar week (KW 51, tydzień 51) means the Friday of that week. Empty if not given.
- Today is {{ $now.toFormat('yyyy-MM-dd') }}.
