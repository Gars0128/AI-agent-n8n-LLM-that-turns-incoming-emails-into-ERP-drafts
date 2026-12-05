// shortcut: only the first PDF attachment is read; loop over all attachments when emails start carrying several.
return $input.all().map(item => {
  const j = item.json, bin = item.binary || {};
  const pdfKey = Object.keys(bin).find(k => bin[k].mimeType === 'application/pdf' || /\.pdf$/i.test(bin[k].fileName || ''));
  return {
    json: {
      source: 'gmail',
      message_id: j.id,
      thread_id: j.threadId || null,
      received_at: j.date || null,
      sender: (j.from && j.from.value && j.from.value[0] && j.from.value[0].address) || (j.from && j.from.text) || '',
      subject: j.subject || '',
      body: String(j.text || '').slice(0, 8000),
      has_pdf: !!pdfKey,
    },
    binary: pdfKey ? { pdf: bin[pdfKey] } : undefined,
  };
});
