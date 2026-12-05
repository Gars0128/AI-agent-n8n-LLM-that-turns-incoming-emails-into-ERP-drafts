// Gmail+PDF items carry the PDF text in `text` (Extract From File); test items carry `pdf_text`.
return $input.all().map(({ json: j }) => {
  const pdf = String(j.pdf_text || (j.has_pdf ? j.text || '' : '')).slice(0, 8000);
  return { json: {
    source: j.source, message_id: j.message_id, thread_id: j.thread_id || null, received_at: j.received_at,
    sender: j.sender, subject: j.subject, body: j.body, pdf_text: pdf, expected_type: j.expected_type || null,
    llm_input: `From: ${j.sender}\nSubject: ${j.subject}\n\n${j.body}` + (pdf ? `\n\n--- PDF attachment ---\n${pdf}` : ''),
  } };
});
