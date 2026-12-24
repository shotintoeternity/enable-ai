// The partner form. Everything else on the site is a static file.
// PARTNER_INBOX is a secret: a verified Email Routing address.
const FIELDS = { organization: 200, email: 254, location: 200, help: 5000 };
const FAILED = 'That didn’t send. Please email contactus@villagewellproject.org instead.';

function reply(request, status, message) {
  if ((request.headers.get('Accept') || '').includes('application/json')) {
    return Response.json({ ok: status < 300, message }, { status });
  }
  // Without JavaScript the browser shows this page.
  return new Response(
    `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">` +
    `<title>The Village Well</title><body style="font:18px/1.5 system-ui;max-width:36rem;margin:4rem auto;padding:0 1rem">` +
    `<p>${message}</p><p><a href="/">Back to The Village Well</a></p></body></html>`,
    { status, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

async function partner(request, env) {
  if (request.method !== 'POST') return new Response('Method not allowed', { status: 405, headers: { Allow: 'POST' } });
  if (request.headers.get('Origin') !== new URL(request.url).origin) return reply(request, 403, FAILED);
  if (Number(request.headers.get('Content-Length') || 0) > 50000) return reply(request, 413, FAILED);
  const { success } = await env.PARTNER_LIMIT.limit({ key: request.headers.get('CF-Connecting-IP') || 'unknown' });
  if (!success) return reply(request, 429, FAILED);

  let form;
  try { form = await request.formData(); } catch { return reply(request, 400, FAILED); }
  // People never see this field; only bots fill it in.
  if (form.get('website')) return reply(request, 200, 'Thank you. We’ll reply by email.');

  const v = {};
  for (const [name, max] of Object.entries(FIELDS)) {
    const value = form.get(name);
    v[name] = typeof value === 'string' ? value.trim() : '';
    if (!v[name] || v[name].length > max) return reply(request, 400, 'Please fill in every field, then try again.');
  }
  if (!/^[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+$/.test(v.email)) return reply(request, 400, 'Please check your email address, then try again.');

  try {
    await env.EMAIL.send({
      to: env.PARTNER_INBOX,
      from: { email: 'contactus@villagewellproject.org', name: 'The Village Well website' },
      replyTo: v.email,
      subject: `Partner request: ${v.organization.replace(/\s+/g, ' ')}`,
      text: `Organization: ${v.organization}\nEmail: ${v.email}\nLocation: ${v.location}\n\nHow they'd like to help:\n${v.help}\n`,
    });
  } catch (error) {
    console.error('partner form: send failed', error.code); // never what was typed
    return reply(request, 502, FAILED);
  }
  return reply(request, 200, 'Thank you. We’ll reply by email.');
}

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname === '/api/partner') return partner(request, env);
    return env.ASSETS.fetch(request);
  },
};
