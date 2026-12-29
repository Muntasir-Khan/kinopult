// Кинопульт: /proxy на Cloudflare Pages.
// Ключи API — в секретах проекта (TMDB_KEY, KP_KEYS через запятую, KPU_KEY, OMDB_KEY),
// ответы хранятся в KV (привязка CACHE), чтобы не тратить дневные лимиты повторно.

const TTL = {
  'api.poiskkino.dev': 86400,
  'kinopoiskapiunofficial.tech': 86400,
  'www.omdbapi.com': 14 * 86400,
  'api.themoviedb.org': 6 * 3600,
};
const JSON_HDR = { 'Content-Type': 'application/json; charset=utf-8' };
const sleep = ms => new Promise(r => setTimeout(r, ms));

function reply(status, body, cache) {
  return new Response(body, { status, headers: { ...JSON_HDR, 'X-Cache': cache } });
}

async function sha1(text) {
  const buf = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function upstream(target, env) {
  const url = new URL(target);
  const headers = { Accept: 'application/json', 'User-Agent': 'kinopult/1.0' };
  switch (url.hostname) {
    case 'api.themoviedb.org':
      url.searchParams.set('api_key', env.TMDB_KEY || '');
      return fetch(url, { headers });
    case 'www.omdbapi.com':
      url.searchParams.set('apikey', env.OMDB_KEY || '');
      return fetch(url, { headers });
    case 'kinopoiskapiunofficial.tech':
      return fetch(url, { headers: { ...headers, 'X-API-KEY': env.KPU_KEY || '' } });
  }
  // poiskkino: перебираем ключи, на 429 (лимит в секунду) — короткая пауза и повтор
  const keys = (env.KP_KEYS || '').split(',').map(s => s.trim()).filter(Boolean);
  let res = new Response('{"error":"no keys"}', { status: 500 });
  for (const key of keys) {
    for (let attempt = 0; attempt < 3; attempt++) {
      res = await fetch(url, { headers: { ...headers, 'X-API-KEY': key } });
      if (res.status === 429 && attempt < 2) { await sleep(400); continue; }
      break;
    }
    if (![401, 403, 429].includes(res.status)) break;
  }
  return res;
}

export async function onRequestGet({ request, env, waitUntil }) {
  let target;
  try { target = new URL(new URL(request.url).searchParams.get('u') || ''); }
  catch (e) { return reply(400, '{"error":"bad url"}', 'MISS'); }
  if (target.protocol !== 'https:' || !(target.hostname in TTL)) return reply(400, '{"error":"host not allowed"}', 'MISS');

  const key = 'r:' + await sha1(target.toString());
  if (env.CACHE) {
    const hit = await env.CACHE.get(key);
    if (hit !== null) return reply(200, hit, 'HIT');
  }

  let res;
  try { res = await upstream(target, env); }
  catch (e) { return reply(502, JSON.stringify({ error: String(e) }), 'MISS'); }
  const body = await res.text();
  if (res.status === 200 && env.CACHE) {
    waitUntil(env.CACHE.put(key, body, { expirationTtl: TTL[target.hostname] }).catch(() => {}));
  }
  return reply(res.status, body, 'MISS');
}
