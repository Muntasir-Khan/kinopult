#!/bin/bash
# Выкладывает Кинопульт на Cloudflare Pages (бесплатно).
# Один раз перед этим: npx wrangler login
set -e
cd "$(dirname "$0")"
W="npx --yes wrangler"
PROJECT=kinopult

# в публикацию идёт только страница — keys.json остаётся на компьютере
mkdir -p dist && cp index.html favicon.svg manifest.webmanifest icon-*.png dist/

# хранилище ответов (KV) — создаётся один раз
if ! grep -q kv_namespaces wrangler.toml 2>/dev/null; then
  ID=$($W kv namespace create kinopult-cache 2>&1 | grep -oE '[0-9a-f]{32}' | head -1)
  [ -n "$ID" ] || { echo "Не удалось создать KV"; exit 1; }
  cat > wrangler.toml <<EOF
name = "$PROJECT"
pages_build_output_dir = "dist"
compatibility_date = "2024-11-01"

[[kv_namespaces]]
binding = "CACHE"
id = "$ID"
EOF
fi

$W pages project create "$PROJECT" --production-branch main >/dev/null 2>&1 || true

# ключи — в секреты проекта (их не видно ни в коде, ни в браузере)
python3 -c "import json;[print(k+'\t'+v) for k,v in json.load(open('keys.json')).items()]" |
while IFS=$'\t' read -r k v; do
  printf '%s' "$v" | $W pages secret put "$k" --project-name "$PROJECT" >/dev/null
  echo "ключ $k сохранён"
done

$W pages deploy dist --project-name "$PROJECT" --branch main --commit-dirty=true
