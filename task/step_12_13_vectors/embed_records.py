"""STEP 13. 기본 필기를 로컬 E5로 임베딩하고 ChromaDB에 저장한다."""
import json
import os
from pathlib import Path

os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import chromadb
import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

BASE = Path(__file__).resolve().parents[2]
STORAGE = BASE / "storage"
MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
VERSION = f"{MODEL}@{REVISION}:mean-v1"


def model_file(name):
    """모델 파일이 없는 경우에만 내려받는다. 필기 데이터는 전달하지 않는다."""
    folder = STORAGE / "e5"
    path = folder / "onnx" / name
    if not path.is_file():
        hf_hub_download(MODEL, f"onnx/{name}", revision=REVISION,
                        local_dir=folder, token=False)
    return str(path)


class LocalE5:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(model_file("tokenizer.json")).compile()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2  # 실습 중 다른 작업을 할 수 있게 CPU 사용 제한
        self.session = ort.InferenceSession(
            model_file("model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )

    def embed(self, text, *, query=False):
        """필기는 passage, 질문은 query로 구분한다. 벡터와 분할 수를 반환한다."""
        prefix = "query:" if query else "passage:"
        start = self.tokenizer.encode(prefix).ids[:-1]  # 마지막 종료 토큰 제외
        ids = self.tokenizer.encode(prefix + " " + text, truncation=None).ids
        if ids[:len(start)] != start or not text.strip():
            raise ValueError("입력 본문과 E5 접두어를 확인하세요.")
        body = ids[len(start):-1]
        limit = 512 - len(start) - 1  # 접두어와 종료 토큰 공간 확보

        # 긴 필기는 비슷한 길이로 나눠 뒷부분까지 처리한다.
        count = (len(body) + limit - 1) // limit
        parts = np.array_split(body, count)
        vectors = []
        for part in parts:
            tokens = np.array([start + part.tolist() + [ids[-1]]], dtype=np.int64)
            inputs = {
                "input_ids": tokens,
                "attention_mask": np.ones_like(tokens),
                "token_type_ids": np.zeros_like(tokens),
            }
            # 한 번에 한 조각씩 입력하므로 패딩 없이 전체 토큰을 평균 낸다.
            hidden = self.session.run(["last_hidden_state"], inputs)[0]
            vectors.append(hidden[0].mean(axis=0))

        vector = np.average(vectors, axis=0, weights=[len(p) for p in parts])
        norm = np.linalg.norm(vector)
        if vector.shape != (384,) or not np.isfinite(norm) or norm == 0:
            raise ValueError("임베딩 결과를 확인하세요.")
        return (vector / norm).astype(np.float32).tolist(), count


def main():
    path = BASE / "data" / "processed" / "records.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    selected = [r for r in records if r["metadata"]["group"] == "기본"]
    ids = {r["id"] for r in selected}
    if not selected or len(ids) != len(selected):
        raise ValueError("기본 필기가 없거나 ID가 중복됐습니다.")

    client = chromadb.PersistentClient(path=str(STORAGE / "Vector Database"))
    notes = client.get_or_create_collection("learning_notes", embedding_function=None)
    saved = notes.get(include=["documents", "metadatas"])
    existing = {}
    for key, doc, meta in zip(saved["ids"], saved["documents"], saved["metadatas"]):
        if not meta or meta.get("embedding_version") != VERSION:
            raise ValueError("다른 모델의 벡터가 있습니다. 컬렉션을 확인하세요.")
        existing[key] = (doc, meta)
    if existing.keys() - ids:
        raise ValueError("현재 기본 필기에서 빠진 ID가 있습니다. 기존 DB를 보존하고 중단합니다.")

    # 같은 ID와 내용은 건너뛰고 변경된 필기만 같은 ID로 갱신한다.
    pending = []
    for record in selected:
        key, text = record["id"], record["embedding_text"]
        meta = {**record["metadata"], "embedding_version": VERSION}
        if existing.get(key) != (text, meta):
            pending.append((key, text, meta))

    if pending:
        model = LocalE5()
        results = [model.embed(text) for _, text, _ in pending]
        notes.upsert(
            ids=[key for key, _, _ in pending],
            documents=[text for _, text, _ in pending],
            metadatas=[meta for _, _, meta in pending],
            embeddings=[vector for vector, _ in results],
        )
        print(f"이번에 나눠 처리한 긴 필기 {sum(n > 1 for _, n in results)}건")

    if set(notes.get(include=[])["ids"]) != ids:
        raise RuntimeError("저장된 ID와 기본 필기 ID가 일치하지 않습니다.")
    print(f"기본 {len(ids)}건 | 생성·갱신 {len(pending)}건 | 저장 {notes.count()}건")


if __name__ == "__main__":
    main()
