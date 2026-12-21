"""로컬 KURE 모델을 별도 환경에 한 번만 올리고 질문과 후보 본문만 전달한다."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys

POOL = 30
HERE = Path(__file__).resolve().parent
PYTHON = HERE.parents[1] / "storage" / "kure_env" / "Scripts" / "python.exe"


class Reranker:
    def __init__(self):
        if not PYTHON.is_file():
            raise RuntimeError("README의 KURE 전용 환경 설치 절차를 확인하세요.")
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
               "TOKENIZERS_PARALLELISM": "false", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
        env.pop("NOTION_CAMPUS_TOKEN", None)
        self.process = subprocess.Popen(
            [str(PYTHON), "-X", "utf8", "-u", __file__],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env,
        )
        self.info = self._read()

    def _read(self):
        line = self.process.stdout.readline()
        if not line:
            self.close()
            raise RuntimeError("KURE 작업이 중단됐습니다. 전용 환경과 모델 파일을 확인하세요.")
        return json.loads(line)

    def rerank(self, question, keys, documents):
        head = keys[:POOL]
        payload = [question, [documents[key] for key in head]]
        self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        scores = self._read()
        if len(scores) != len(head) or not all(map(math.isfinite, scores)):
            raise RuntimeError("KURE 점수를 확인하세요.")
        values = dict(zip(head, scores, strict=True))
        # 동점은 기존 순위로 결정하고, 나머지는 실습 코드 탐색을 위해 유지한다.
        return sorted(head, key=values.get, reverse=True) + keys[POOL:], values

    def close(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait()
        self.process.stdout.close()


def worker():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    from download_model import MODEL_DIR, REVISION

    if not (MODEL_DIR / "model.safetensors").is_file():
        raise RuntimeError("download_model.py로 모델 파일을 먼저 준비하세요.")
    gpu = torch.cuda.is_available()
    device = "cuda" if gpu else "cpu"
    if not gpu:
        torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_DIR, local_files_only=True, use_safetensors=True, attn_implementation="sdpa",
        dtype=torch.float16 if gpu else torch.float32,
    ).eval().to(device)
    if gpu:
        torch.cuda.synchronize()
    print(json.dumps({"device": torch.cuda.get_device_name(0) if gpu else "CPU",
                      "dtype": str(model.dtype), "revision": REVISION, "torch": str(torch.__version__)}), flush=True)
    with torch.inference_mode():
        for line in sys.stdin:
            question, passages = json.loads(line)
            inputs = tokenizer([question] * len(passages), passages, truncation=True, max_length=8192)
            lengths = [len(ids) for ids in inputs["input_ids"]]
            order = sorted(range(len(lengths)), key=lengths.__getitem__)
            scores = [0.0] * len(passages)
            while order:
                # 비슷한 길이끼리 묶고 긴 조각이 있는 경우 배치의 메모리 사용량을 제한한다.
                n = min(8 if gpu else 4, len(order))
                while n > 1 and lengths[order[n-1]] * n > 4096:
                    n -= 1
                batch, order = order[:n], order[n:]
                rows = [{k: v[i] for k, v in inputs.items()} for i in batch]
                tokens = tokenizer.pad(rows, return_tensors="pt", verbose=False).to(device)
                logits = model(**tokens).logits.squeeze(-1).float().cpu().tolist()
                for i, score in zip(batch, logits, strict=True):
                    scores[i] = score
            print(json.dumps(scores), flush=True)


if __name__ == "__main__":
    worker()
