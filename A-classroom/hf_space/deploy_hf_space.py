"""把互動教材部署到 Hugging Face Space（Static SDK）
用法（在 hf_space 資料夾）：雙擊 deploy_hf_space.bat，或 uv run --with huggingface_hub python deploy_hf_space.py
第一次會要求登入：到 https://huggingface.co/settings/tokens 建立「Write」權限的 token 貼上。
"""
import sys
from pathlib import Path
from huggingface_hub import HfApi, login

REPO = sys.argv[1] if len(sys.argv) > 1 else "wangsongwen/TalkMateAI-Classroom"
here = Path(__file__).parent
api = HfApi()
try:
    print("登入身分：", api.whoami()["name"])
except Exception:
    login()  # 互動式貼上 token
api.create_repo(REPO, repo_type="space", space_sdk="static", exist_ok=True)
api.upload_folder(repo_id=REPO, repo_type="space", folder_path=str(here),
                  allow_patterns=["index.html", "README.md"],
                  commit_message="Update TalkMateAI classroom learning platform")
print(f"✅ 完成：https://huggingface.co/spaces/{REPO}")
print(f"   網頁：https://{REPO.replace('/', '-').lower()}.static.hf.space")
