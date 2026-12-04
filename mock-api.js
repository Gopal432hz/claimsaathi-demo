// Mock insurer API for fictional "Suraksha Health". All data is fictional.
const http = require('http');
const policies = {
  'SH-1001': { holder: 'Rohan Mehta', dob: '1990-04-12', plan: 'Suraksha Family Floater 5L', nominee: 'Neha Mehta', address: '12 MG Road, Pune', sum_insured: 500000 },
  'SH-1002': { holder: 'Anita Rao', dob: '1985-09-03', plan: 'Suraksha Senior Care 3L', nominee: 'Vikram Rao', address: '45 Indiranagar, Bengaluru', sum_insured: 300000 },
  'SH-1003': { holder: 'Imran Sheikh', dob: '1993-01-27', plan: 'Suraksha Individual 10L', nominee: 'Zoya Sheikh', address: '8 Park Street, Kolkata', sum_insured: 1000000 },
};
const claims = {
  'CL-5001': { policy: 'SH-1001', status: 'DOCUMENTS_PENDING', type: 'Hospitalisation', amount: 84500, missing: ['Discharge summary', 'Final hospital bill (original)'], updated: '2026-12-02' },
  'CL-5002': { policy: 'SH-1002', status: 'UNDER_REVIEW', type: 'Day care', amount: 23000, missing: [], updated: '2026-12-03', eta_days: 3 },
  'CL-5003': { policy: 'SH-1003', status: 'APPROVED', type: 'Hospitalisation', amount: 152000, approved_amount: 139500, missing: [], updated: '2026-12-01', payout: 'NEFT within 2 working days' },
};
const handoffs = [];
const send = (res, code, obj) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(obj)); };
const body = (req) => new Promise(r => { let d = ''; req.on('data', c => d += c); req.on('end', () => r(d ? JSON.parse(d) : {})); });
const verify = (id, dob) => policies[id] && policies[id].dob === dob;
http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://x');
  if (req.method === 'POST' && u.pathname === '/verify') { const b = await body(req); return send(res, 200, { verified: !!verify(b.policy_id, b.dob) }); }
  if (req.method === 'POST' && u.pathname === '/claim_status') {
    const b = await body(req); if (!verify(b.policy_id, b.dob)) return send(res, 403, { error: 'verification_failed' });
    const list = Object.entries(claims).filter(([, c]) => c.policy === b.policy_id).map(([id, c]) => ({ claim_id: id, ...c }));
    return send(res, 200, { claims: list });
  }
  if (req.method === 'POST' && u.pathname === '/update_nominee') {
    const b = await body(req); if (!verify(b.policy_id, b.dob)) return send(res, 403, { error: 'verification_failed' });
    if (!b.confirmed) return send(res, 400, { error: 'confirmation_required' });
    const old = policies[b.policy_id].nominee; policies[b.policy_id].nominee = b.new_nominee;
    return send(res, 200, { ok: true, old_nominee: old, new_nominee: b.new_nominee, reference: 'SR-' + Date.now() });
  }
  if (req.method === 'POST' && u.pathname === '/handoff') { const b = await body(req); handoffs.push(b); return send(res, 200, { ok: true, ticket: 'HO-' + handoffs.length, wait_minutes: 5 }); }
  send(res, 404, { error: 'not_found' });
}).listen(process.env.PORT || 8081, () => console.log('mock api up'));
