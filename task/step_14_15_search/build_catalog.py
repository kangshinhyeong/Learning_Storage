"""STEP 15. 원본 Markdown, 검색 레코드, ChromaDB를 대조해 로컬 카탈로그를 만든다."""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import BASE, STORAGE, VERSION
import chromadb
from chromadb.errors import NotFoundError


def open_notes():
    """기존 DB만 연다. 카탈로그를 만드는 동안 벡터는 수정하지 않는다."""
    path = STORAGE / "Vector Database"
    if not (path / "chroma.sqlite3").is_file():
        raise RuntimeError("저장소가 없습니다. embed_records.py를 먼저 실행하세요.")
    client = chromadb.PersistentClient(path=str(path))
    try:
        notes = client.get_collection("learning_notes", embedding_function=None)
    except NotFoundError as exc:
        raise RuntimeError("컬렉션이 없습니다. embed_records.py를 먼저 실행하세요.") from exc
    return client, notes


def locate(markdown, body):
    """줄 단위로 정확히 일치하는 유일한 위치를 찾는다. 첫 줄은 1이다."""
    text, target = "\n" + markdown + "\n", "\n" + body + "\n"
    pos = text.find(target)
    if not body.strip() or pos < 0 or text.find(target, pos + 1) >= 0:
        raise ValueError("원문 위치를 하나로 확정할 수 없습니다. 원본과 전처리 결과를 확인하세요.")
    start = text.count("\n", 0, pos) + 1
    return start, start + body.count("\n")


def build_catalog(records, raw, saved):
    """본문은 복사하지 않고 원본 위치와 실제 저장 여부만 기록한다."""
    sources = {}
    for source, text in raw.items():
        sources[source] = {
            "date": Path(source).parent.name,
            "sha256": sha256(text.encode("utf-8")).hexdigest(),
            "record_ids": [],
        }

    entries = {}
    for record in records:
        key, meta = record["id"], record["metadata"]
        source = meta["source"]
        if not key or key in entries:
            raise ValueError("비어 있거나 중복된 레코드 ID가 있습니다.")
        if source not in raw or sources[source]["date"] != meta["date"]:
            raise ValueError("원본 경로 또는 학습 날짜가 일치하지 않습니다.")

        document = record["embedding_text"]
        body = document.partition("\n\n")[2]
        start, end = locate(raw[source], body)
        stored = key in saved
        if stored != (meta["group"] == "기본"):
            raise ValueError("기본 필기와 DB의 저장 대상이 다릅니다. STEP 13을 확인하세요.")
        if stored and saved[key] != (document, {**meta, "embedding_version": VERSION}):
            raise ValueError("DB 본문, 출처 또는 모델 버전이 다릅니다. STEP 13을 확인하세요.")

        sources[source]["record_ids"].append(key)
        entries[key] = {**meta, "start_line": start, "end_line": end, "stored": stored}

    if not entries or any(not info["record_ids"] for info in sources.values()):
        raise ValueError("검색 레코드가 없는 원본이 있습니다. 전처리 결과를 확인하세요.")
    if saved.keys() - entries.keys():
        raise ValueError("현재 필기 목록에 없는 DB 레코드가 있습니다. 기존 DB를 보존합니다.")
    return {"embedding_version": VERSION, "sources": sources, "records": entries}


def sync_catalog(notes):
    """검증을 통과하면 변경된 카탈로그만 교체한다."""
    raw = {
        p.relative_to(BASE).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted((BASE / "data" / "raw").rglob("*.md"))
    }
    path = BASE / "data" / "processed" / "records.json"
    if not raw or not path.is_file():
        raise RuntimeError("원본 Markdown과 records.json이 필요합니다. STEP 11을 확인하세요.")
    records = json.loads(path.read_text(encoding="utf-8"))
    data = notes.get(include=["documents", "metadatas"])
    saved = dict(zip(data["ids"], zip(data["documents"], data["metadatas"])))
    catalog = build_catalog(records, raw, saved)

    output = STORAGE / "catalog.json"
    content = json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"
    if not output.exists() or output.read_text(encoding="utf-8") != content:
        with NamedTemporaryFile("w", dir=STORAGE, encoding="utf-8", delete=False) as f:
            f.write(content)
        Path(f.name).replace(output)
    return catalog


def main():
    client, notes = open_notes()
    catalog = sync_catalog(notes)
    rows = catalog["records"].values()
    counts = Counter(row["group"] for row in rows)
    print(f"원본 {len(catalog['sources'])}개 | 레코드 {len(rows)}건 | DB 저장 {sum(r['stored'] for r in rows)}건")
    print(f"기본 {counts['기본']}건 | 보충 {counts['보충']}건 | 보류 {counts['보류']}건")
    print("원문 위치 및 DB 검증 완료 | storage/catalog.json")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
