import base64
import json
import subprocess
from pathlib import Path

REPO = "xiaoyangyyy/origin-food"
ROOT = Path(r"D:\555")
FILES = [
    path.relative_to(ROOT).as_posix()
    for path in (ROOT / "ich").rglob("*")
    if path.is_file()
]


def gh(path: str, payload: dict | None = None, method: str = "GET"):
    cmd = ["gh", "api", "--method", method, path]
    data = None
    if payload is not None:
        cmd.append("--input")
        cmd.append("-")
        data = json.dumps(payload)
    proc = subprocess.run(cmd, input=data, text=True, capture_output=True)
    if proc.returncode != 0:
        raise SystemExit(proc.stderr.strip() or proc.stdout.strip())
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


ref = gh(f"repos/{REPO}/git/ref/heads/main")
parent = ref["object"]["sha"]
commit = gh(f"repos/{REPO}/git/commits/{parent}")
base_tree = commit["tree"]["sha"]
print("parent", parent, flush=True)

tree = []
for name in FILES:
    raw = (ROOT / name).read_bytes()
    blob = gh(
        f"repos/{REPO}/git/blobs",
        {"content": base64.b64encode(raw).decode("ascii"), "encoding": "base64"},
        "POST",
    )
    tree.append({"path": name, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    print("blob", name, len(raw), flush=True)

new_tree = gh(
    f"repos/{REPO}/git/trees",
    {"base_tree": base_tree, "tree": tree},
    "POST",
)
new_commit = gh(
    f"repos/{REPO}/git/commits",
    {
        "message": "Add the UNESCO intangible cultural heritage lists.",
        "tree": new_tree["sha"],
        "parents": [parent],
    },
    "POST",
)
updated = gh(
    f"repos/{REPO}/git/refs/heads/main",
    {"sha": new_commit["sha"]},
    "PATCH",
)
print("pushed", updated["object"]["sha"], flush=True)
