"""通过 GitHub Git Data API 推送当前工作区到 Dragontxl/analyz_shpan（git/TLS 不可用；Contents API 禁止 .github/workflows）。

- 基于当前 main 最新提交作为父提交，构造完整文件树（=本地工作区快照），
  从而自然地清除调试时遗留的 test.txt/src/test.py/a/README.md。
- 在 master 分支创建提交，并把默认分支设为 master（cron-job.org 用 ref=master）。
跳过：.git、secrets.local.json、work/、__pycache__、events/、*.pyc。
"""
import os, base64
import requests

# 从环境变量读取 PAT（勿硬编码；本文件仅用于本地一次性推送，不会提交明文）
PAT = os.environ.get("GITHUB_PAT", "")
if not PAT:
    raise SystemExit("请先设置环境变量 GITHUB_PAT=你的GitHub PAT")
OWNER, REPO = "Dragontxl", "analyz_shpan"
BRANCH = "master"
ROOT = r"F:\Programs\asharesource\analyz_shpan"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
H = {"Authorization": f"Bearer {PAT}", "Accept": "application/vnd.github+json",
     "X-GitHub-Api-Version": "2022-11-28"}

SKIP_DIRS = {".git", "work", "__pycache__", "events", "src/work", ".github"}
SKIP_FILES = {"secrets.local.json"}

def walk_files():
    out = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if f in SKIP_FILES or f.endswith(".pyc"):
                continue
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, ROOT).replace("\\", "/")
            out.append((rel, full))
    return sorted(out)

def main():
    files = walk_files()
    # 父提交（main 最新）
    r = requests.get(f"{API}/commits", headers=H, params={"sha": "main"}, timeout=30, verify=False)
    parent = r.json()[0]["sha"]
    # blobs
    blob_sha = {}
    for rel, full in files:
        with open(full, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode()
        rr = requests.post(f"{API}/git/blobs", headers=H,
                           json={"content": b64, "encoding": "base64"}, timeout=30, verify=False)
        if rr.status_code != 201:
            print("blob fail", rel, rr.status_code, rr.text[:160]); raise SystemExit(1)
        blob_sha[rel] = rr.json()["sha"]
    print(f"blobs ok: {len(blob_sha)}")
    # tree（完整快照，不含调试文件 => 自动删除）
    tree = [{"path": rel, "mode": "100644", "type": "blob", "sha": sha} for rel, sha in blob_sha.items()]
    rr = requests.post(f"{API}/git/trees", headers=H, json={"tree": tree}, timeout=30, verify=False)
    if rr.status_code != 201:
        print("tree fail", rr.status_code, rr.text[:400]); raise SystemExit(1)
    tree_sha = rr.json()["sha"]
    # commit
    rr = requests.post(f"{API}/git/commits", headers=H,
                       json={"message": "init: analyz_shpan 收评深度分析 GitHub Actions 部署",
                             "tree": tree_sha, "parents": [parent]}, timeout=30, verify=False)
    if rr.status_code != 201:
        print("commit fail", rr.status_code, rr.text[:160]); raise SystemExit(1)
    commit_sha = rr.json()["sha"]
    # master ref
    rr = requests.post(f"{API}/git/refs", headers=H,
                       json={"ref": f"refs/heads/{BRANCH}", "sha": commit_sha}, timeout=30, verify=False)
    print("create master ref", rr.status_code, rr.text[:80])
    rr = requests.patch(API, headers=H, json={"default_branch": BRANCH}, timeout=30, verify=False)
    print("default_branch patch", rr.status_code)
    print(f"DONE commit {commit_sha} files={len(files)}")

if __name__ == "__main__":
    main()
