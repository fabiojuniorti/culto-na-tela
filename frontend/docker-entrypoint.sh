#!/bin/sh
# Frontend com overlay de atualização: se data/app-overlay/frontend tem
# um build novo, ele é servido no lugar do build da imagem. Um vigia
# percebe a troca do manifesto e recarrega o nginx sem reiniciar o
# contêiner (a atualização pelo botão reflete sozinha).
set -e
OVERLAY=/app/data/app-overlay/frontend
HTML=/usr/share/nginx/html
MARKER=/app/data/app-overlay/manifest.json

apply_overlay() {
  if [ -f "$OVERLAY/index.html" ]; then
    cp -a "$OVERLAY/." "$HTML/"
  fi
}

apply_overlay

(
  last=""
  while true; do
    sleep 5
    current=$(cat "$MARKER" 2>/dev/null || echo "")
    if [ "$current" != "$last" ]; then
      last="$current"
      apply_overlay
      nginx -s reload 2>/dev/null || true
    fi
  done
) &

exec nginx -g 'daemon off;'
