"""STEP 15-5. 승인된 Notion 저장본의 기본 자료만 별도 Chroma 컬렉션에 저장한다."""
import argparse
from collections import Counter

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import STORAGE, VERSION, LocalE5, chromadb, np
from task.step_15_01_03_collect.collect_notion import snapshots, read, scope, verify
from task.step_15_04_clean.clean_notion import OUTPUT, check, report

BATCH_SIZE = 32
DIMENSION = 384
# Windows의 한글 경로에서는 Chroma가 인덱스 파일(.bin)을 저장하지 못해 다시 열 수 없다.
# 저장 기준을 높여 파일을 만들지 않고, 열 때마다 SQLite의 벡터로 인덱스를 구성한다.
HNSW = {"space": "cosine", "sync_threshold": 1_000_000}


def load_records(snapshot=None, pages=None):
    if snapshot is None:
        folders = snapshots()
        if not folders:
            raise FileNotFoundError("STEP 15-3 저장본이 필요합니다.")
        snapshot = folders[-1]
    verify(snapshot, pages or scope())
    pages = read(snapshot / "manifest.json")["pages"]
    folder = OUTPUT / snapshot.name
    docs, chunks, records = [read(folder / name) for name in
                             ("documents.json", "chunks.json", "records.json")]
    expected = {p["id"]: p["markdown_sha256"] for p in pages}
    if {d["page_id"]: d["markdown_sha256"] for d in docs} != expected:
        raise ValueError("승인된 저장본과 정제 문서가 다릅니다.")
    check(docs, chunks, records)
    if (folder / "report.md").read_text(encoding="utf-8") != report(docs, chunks, pages):
        raise ValueError("정제 보고서와 입력이 다릅니다. STEP 15-4를 확인하세요.")

    selected = {}
    for record in records:
        meta = record["metadata"]
        if expected.get(meta["page_id"]) != meta["markdown_sha256"]:
            raise ValueError("레코드의 원본 정보를 확인하세요.")
        if meta["group"] == "기본":
            selected[record["id"]] = (record["embedding_text"], {**meta, "embedding_version": VERSION})
    if not selected:
        raise ValueError("저장할 기본 자료가 없습니다.")
    counts = Counter(r["metadata"]["group"] for r in records)
    print(f"기본 {len(selected)}건 | 보충 {counts['보충']}건과 보류 {counts['보류']}건 제외")
    return "learning_notes_notion_" + snapshot.name, selected


def inspect_saved(collection, selected):
    """기존 자료에 차이가 있으면 덮어쓰거나 삭제하지 않는다."""
    if collection.configuration["hnsw"]["space"] != "cosine":
        raise ValueError("새 컬렉션의 거리 설정이 다릅니다.")
    data = collection.get(include=["documents", "metadatas", "embeddings"])
    seen = set()
    for key, text, meta, vector in zip(data["ids"], data["documents"], data["metadatas"],
                                       data["embeddings"], strict=True):
        if key in seen or selected.get(key) != (text, meta):
            raise ValueError("저장된 ID, 본문 또는 메타데이터가 다릅니다. 기존 DB를 보존합니다.")
        if np.shape(vector) != (DIMENSION,) or not np.isclose(np.linalg.norm(vector), 1, atol=1e-5):
            raise ValueError("벡터의 차원 또는 정규화 상태가 다릅니다.")
        seen.add(key)
    if len(seen) != collection.count():
        raise ValueError("컬렉션 건수와 조회 건수가 다릅니다.")
    return seen


def add_missing(collection, selected, pending):
    model = LocalE5()
    split_count = 0
    for start in range(0, len(pending), BATCH_SIZE):
        keys = pending[start:start + BATCH_SIZE]
        texts, metas = zip(*(selected[k] for k in keys))
        vectors = []
        for text, meta in zip(texts, metas, strict=True):
            vector, parts = model.embed(text)
            if (parts > 1) != (meta["tokens"] > 512):
                raise ValueError("토큰 수와 모델 분할 결과가 다릅니다.")
            split_count += parts > 1
            vectors.append(vector)
        collection.add(ids=keys, documents=list(texts), metadatas=list(metas), embeddings=vectors)
        # ID별로 방금 계산한 벡터와 저장값을 직접 대조한다.
        saved = collection.get(ids=keys, include=["embeddings"])
        by_id = dict(zip(saved["ids"], saved["embeddings"], strict=True))
        if set(keys) != by_id.keys() or not np.allclose([by_id[k] for k in keys], vectors, atol=1e-6):
            raise RuntimeError("저장된 벡터가 계산 결과와 다릅니다.")
        print(f"신규 저장 {start + len(keys)}/{len(pending)}건", flush=True)
    return split_count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="추가 저장 없이 기존 컬렉션만 확인")
    args = parser.parse_args()
    name, selected = load_records()
    client = chromadb.PersistentClient(path=str(STORAGE / "Vector Database"))
    if args.verify:
        collection = client.get_collection(name, embedding_function=None)
    else:
        collection = client.get_or_create_collection(
            name, embedding_function=None, configuration={"hnsw": HNSW}
        )
    print(f"컬렉션 {name}", flush=True)
    seen = inspect_saved(collection, selected)
    pending = [k for k in selected if k not in seen]
    if args.verify and pending:
        raise RuntimeError(f"미저장 {len(pending)}건이 있습니다.")
    split_count = 0
    if pending:
        split_count = add_missing(collection, selected, pending)
        seen = inspect_saved(collection, selected)
    if seen != selected.keys():
        raise RuntimeError("기본 자료와 저장된 ID가 일치하지 않습니다.")
    print(f"검증 완료 | 저장 {len(seen)}건 | {DIMENSION}차원 | 신규 {len(pending)}건"
          f" | 이번 실행에서 분할 {split_count}건")


if __name__ == "__main__":
    main()
