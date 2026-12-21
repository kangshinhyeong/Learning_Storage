"""지정한 공개 모델 파일만 내려받는다. 필기와 인증 정보는 사용하지 않는다."""
from pathlib import Path
import os

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_XET"] = "1"
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")

from huggingface_hub import hf_hub_download

MODEL = "nlpai-lab/KURE-Reranker-nano"
REVISION = "ad02a90a6bb00811bc9bfe9fdf2f0fdb7f89ad64"
STORAGE = Path(__file__).resolve().parents[2] / "storage"
MODEL_DIR = STORAGE / "kure" / REVISION


def main():
    for file in ("README.md", "config.json", "tokenizer_config.json", "tokenizer.json",
                 "special_tokens_map.json", "added_tokens.json", "vocab.txt", "model.safetensors"):
        path = hf_hub_download(MODEL, file, revision=REVISION, local_dir=MODEL_DIR, token=False)
        print(file, Path(path).stat().st_size, flush=True)


if __name__ == "__main__":
    main()
