#!/usr/bin/env bash
# deploy_lock.sh lock|unlock|status : read-only lock (chattr +i) on the program files listed in ui/manifest.json,
# so a copy of an older file cannot silently replace them. See docs/DEPLOY_RULES.md (README_DEPLOY.md on B70).
M=/root/adam-data/ui/manifest.json
files=$(python3 -c "import json;print('\n'.join(json.load(open('$M'))['files']))")
case "$1" in
  lock)   for f in $files; do chattr +i "$f" 2>/dev/null || echo "cannot lock $f"; done; echo "locked $(echo "$files" | wc -l) files" ;;
  unlock) for f in $files; do chattr -i "$f" 2>/dev/null; done; echo "unlocked" ;;
  status) n=0; for f in $files; do lsattr "$f" 2>/dev/null | cut -c1-22 | grep -q i && n=$((n+1)); done; echo "$n of $(echo "$files" | wc -l) files locked" ;;
  *) echo "usage: deploy_lock.sh lock|unlock|status" ;;
esac
