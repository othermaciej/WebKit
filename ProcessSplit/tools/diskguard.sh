#!/bin/bash
# diskguard.sh OUTDIR LOG: kill the ninja whose cwd is OUTDIR if free space < 5 GiB; exits when no such ninja remains.
OUT=$1; LOG=$2
pids() { for p in $(pgrep -f 'ninja'); do [ "$(lsof -a -p $p -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')" = "$OUT" ] && echo $p; done; }
sleep 90
while [ -n "$(pids)" ]; do
  free=$(df -k "$HOME/Work" | tail -1 | awk '{print int($4/1048576)}')
  if [ "$free" -lt 5 ]; then
    echo "$(date) DISKGUARD: ${free} GiB free, stopping build in $OUT" >> "$LOG"
    kill $(pids); exit 1
  fi
  sleep 30
done
