#!/bin/sh
# Sube publico/ si cambió. Reintenta: los otros trabajos empujan a la misma rama.
set -e
git config --global user.name 'github-actions[bot]'
git config --global user.email '41898282+github-actions[bot]@users.noreply.github.com'
[ -d publico ] && git add publico
git diff --cached --quiet && exit 0
git commit -q -m "Datos $(date -u +%F)"
for _ in 1 2 3 4 5; do
  git pull -q --rebase && git push -q && exit 0
  sleep 10
done
exit 1
