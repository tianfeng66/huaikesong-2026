#!/usr/bin/env python3
"""Run on B70 right after installing files: records the md5 of every program the robot run depends on (ui/manifest.json).
slides.html is NOT listed: the slide deck is edited from a separate session and must stay writable.
selfcheck.py compares against it, so an older copy dropped over a file is noticed before a run, not during one."""
import glob, hashlib, json, os, time
A = "/root/adam-data"
files = [A + "/deploy/adam.sh", A + "/deploy/adam_watch.sh", A + "/ui/mission.py", A + "/ui/ui_server.py", A + "/ui/index.html", A + "/ui/assistant.html",
         A + "/tools/switch_model.sh"] + sorted(glob.glob(A + "/deploy/outputs/nav/*.py")) + sorted(glob.glob(A + "/deploy/outputs/ws/*.py"))
json.dump({"at": time.strftime("%m-%d %H:%M", time.gmtime(time.time() + 8 * 3600)), "files": {f: hashlib.md5(open(f, "rb").read()).hexdigest() for f in files if os.path.exists(f)}},
          open(A + "/ui/manifest.json", "w"), indent=1)
print("manifest:", len(files), "files")
