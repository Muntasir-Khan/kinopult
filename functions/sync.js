// Кинопульт: /sync — закладки, история, подбор и скрытое, общие для всех устройств.
// Аккаунтов нет: устройство знает код синхронизации и присылает только его SHA-256 (id).
// Каждый список хранится целиком со временем изменения (mt); сохраняется более свежий.

const COLS = ['saved', 'hist', 'taste', 'hidden'];
const HDR = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' };
const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: HDR });

export async function onRequest({ request, env }) {
  const url = new URL(request.url);
  const id = url.searchParams.get('id') || '';
  if (!/^[a-f0-9]{64}$/.test(id)) return json(400, { error: 'bad id' });
  const key = 'sync:' + id;
  let cur = {};
  try { cur = JSON.parse((await env.CACHE.get(key)) || '{}') } catch (e) { cur = {} }

  if (request.method === 'GET') return json(200, cur);
  if (request.method !== 'POST') return json(405, { error: 'method' });

  const text = await request.text();
  if (text.length > 3e6) return json(413, { error: 'too big' });
  let inc;
  try { inc = JSON.parse(text) } catch (e) { return json(400, { error: 'bad json' }) }

  let changed = false;
  for (const c of COLS) {
    const v = inc && inc[c];
    if (!v || typeof v.mt !== 'number' || !Array.isArray(v.list)) continue;
    if (!cur[c] || v.mt > cur[c].mt) { cur[c] = { mt: v.mt, list: v.list }; changed = true }
  }
  if (changed) await env.CACHE.put(key, JSON.stringify(cur));
  return json(200, cur);
}
