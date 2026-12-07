#!/usr/bin/env bash
cd "$HOME/magi" || exit 1
while true; do
  "$HOME/.local/bin/claude" remote-control --name nerv
  rc=$?
  echo "$(date -Is) claude remote-control exited ($rc), restarting in 30s"
  sleep 30
done
