// Builds RFC 822 messages for Gmail messages.insert: they land in the inbox without being sent by anyone.
const b64 = s => Buffer.from(s, 'utf8').toString('base64');
const wrap = s => s.replace(/.{1,76}/g, '$&\r\n');
const enc = s => `=?UTF-8?B?${b64(s)}?=`;
return $input.all().map(({ json: c }) => {
  const boundary = 'b' + Math.random().toString(16).slice(2);
  const head = [`From: ${c.sender}`, `To: me`, `Subject: ${enc(c.subject)}`, `Date: ${new Date().toUTCString()}`,
    `Message-ID: <${c.message_id}.${Date.now()}@test.example>`, 'MIME-Version: 1.0'];
  const text = ['Content-Type: text/plain; charset=UTF-8', 'Content-Transfer-Encoding: base64', '', wrap(b64(c.body))].join('\r\n');
  const msg = c.pdf_b64
    ? [...head, `Content-Type: multipart/mixed; boundary="${boundary}"`, '', `--${boundary}`, text,
       `--${boundary}`, `Content-Type: application/pdf; name="${c.pdf_name}"`, `Content-Disposition: attachment; filename="${c.pdf_name}"`,
       'Content-Transfer-Encoding: base64', '', wrap(c.pdf_b64), `--${boundary}--`, ''].join('\r\n')
    : [...head, text].join('\r\n');
  return { json: { case: c.message_id, raw: Buffer.from(msg, 'utf8').toString('base64url') } };
});
