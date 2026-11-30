"""deploy the forgeai console to a hugging face space (docker sdk).

    python scripts/deploy_hf.py            # create/update the space, set secrets, upload the app + committed runs
    python scripts/deploy_hf.py --no-runs  # code only

needs HF_TOKEN (write) in .env. provider keys in .env become encrypted space secrets; they never get uploaded as files.
"""
import argparse
import os
import secrets
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)

SPACE_README = """---
title: forgeai
colorFrom: gray
colorTo: red
sdk: docker
app_port: 7860
pinned: false
short_description: brief + documents in, a tested agent and an honest report out
---

# forgeai console

the live console for [forgeai](https://github.com/adhavan18/forgeai): every committed factory run as a readable report,
chat with the agents it built (press `/`), and build a new agent from a brief and documents (passcode protected,
because it spends api quota). source, demo runs and the full write-up are in the github repo.
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--space", default="forgeai")
    ap.add_argument("--no-runs", action="store_true")
    a = ap.parse_args()
    api = HfApi(token=os.environ["HF_TOKEN"])
    user = api.whoami()["name"]
    repo = f"{user}/{a.space}"
    api.create_repo(repo, repo_type="space", space_sdk="docker", exist_ok=True)

    # secrets: provider keys + build passcode + token-signing key. values are sent to hugging face only.
    passcode_file = ROOT / "notes" / "space_passcode.txt"
    passcode_file.parent.mkdir(exist_ok=True)
    if not passcode_file.exists():
        passcode_file.write_text(secrets.token_urlsafe(9), encoding="utf-8")
    sec = {k: os.getenv(k) for k in ("GROQ_API_KEY", "CEREBRAS_API_KEY", "GEMINI_API_KEY") if os.getenv(k)}
    sec["FORGE_UI_BUILD_PASSCODE"] = passcode_file.read_text(encoding="utf-8").strip()
    sec["FORGE_TOKEN_SECRET"] = secrets.token_hex(32)
    for k, v in sec.items():
        api.add_space_secret(repo, k, v)
    print(f"secrets set: {sorted(sec)}")

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "README.md").write_text(SPACE_README, encoding="utf-8")
        api.upload_file(path_or_fileobj=str(Path(tmp) / "README.md"), path_in_repo="README.md", repo_id=repo, repo_type="space")
    allow = ["Dockerfile", ".dockerignore", "requirements-server.txt", "forgeai/**", "prompts/**", "web/**", "data/**", "runs/.keep"]
    if not a.no_runs:
        allow += ["runs/sms_assistant/**", "runs/procurement_assistant/**", "runs/sms_assistant_regression/**",
                  "runs/rehearsal_*/**"]
    api.upload_folder(folder_path=str(ROOT), repo_id=repo, repo_type="space", allow_patterns=allow,
                      ignore_patterns=["**/__pycache__/**", "**/*.pyc", "runs/_*/**", "runs/console_*/**"],
                      commit_message="deploy forgeai console")
    print(f"deployed: https://huggingface.co/spaces/{repo}")
    print(f"app url:  https://{user}-{a.space}.hf.space")


if __name__ == "__main__":
    main()
