"""Stage a single client fix for the next local launch, preserving local edits."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import deploy

ROOT = Path(deploy.REPO)
PENDING = ROOT / ".venv" / "pending-duel.json"
SOURCE = ROOT / "offhangar/offline_battle.py"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def update(stage=False):
    if not stage and not PENDING.exists():
        return
    game = Path(deploy.read_target(None)).resolve()
    client = Path(deploy.check_game(str(game)))
    targets = [client / folder / SOURCE.name for folder in ("offhangar", "gui/mods/offhangar")]
    new = digest(SOURCE)
    if stage:
        old = digest(targets[0])
        if digest(targets[1]) != old:
            raise SystemExit("Different installed scripts. Use LAN installer.")
        PENDING.write_text(json.dumps(dict(game=str(game), old=old, new=new)))
        return
    plan = json.loads(PENDING.read_text())
    if (str(game) != plan["game"] or new != plan["new"] or
            any(digest(t) not in (new, plan["old"]) for t in targets)):
        raise SystemExit("Client or source changed. Check files before updating.")
    for target in targets:
        if digest(target) == new:
            continue
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            path = Path(temp.name)
        try:
            shutil.copy2(SOURCE, path)
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)
    PENDING.unlink()
    print("Duel client updated.")


if __name__ == "__main__":
    update("--stage" in sys.argv)
