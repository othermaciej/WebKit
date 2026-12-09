#!/bin/bash
# entries.sh [N] : rerun analysis and print compact top entry edges per process
cd "${SPLIT_NOTES:-$HOME/Work/split-notes}" && python3 -I tools/run_atoms.py >/tmp/run_atoms.log 2>&1 || { tail -20 /tmp/run_atoms.log; exit 1; }
grep -E "consumer (UI|Web|Net|GPU)" /tmp/run_atoms.log
python3 -I - "${1:-12}" <<'PY'
import os,re,sys
n=int(sys.argv[1]); cur=None; k=0; lines=open(os.path.expanduser(os.environ.get("SPLIT_NOTES", "~/Work/split-notes")) + "/data/atoms-out/entries.txt").read().splitlines()
i=0
while i < len(lines):
    l=lines[i]
    if l.startswith("=="):
        print(l[:90]); k=0; i+=1; continue
    m=re.match(r"\s*(\d+)\s+(\S+) :: (.*)",l)
    if m and k<n:
        par=lines[i+1].strip()[3:]
        pm=re.match(r"(\S+) :: (.*)",par)
        print(f"  {int(m.group(1)):7d} {m.group(2)[:-2]:38s} <- {pm.group(1)[:-2] if pm else par:38s} via {(m.group(3) if not m.group(3).startswith('ltmp') else (pm.group(2) if pm else ''))[:110]}")
        k+=1
    i+=2 if m else 1
PY
