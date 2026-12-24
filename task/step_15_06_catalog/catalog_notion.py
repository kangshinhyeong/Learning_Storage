"""STEP 15-6. Notion 저장본, 정제 결과, Chroma를 대조하고 출처 카탈로그를 만든다."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import chromadb
import numpy as np
from tokenizers import Tokenizer

import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_15_04_clean.clean_notion import OUTPUT, TOKENIZER, process
from task.step_15_01_03_collect.collect_notion import BASE, SNAPSHOTS, read
from task.step_15_05_embed.embed_notion import DIMENSION, inspect_saved, load_records
from task.step_12_13_vectors.embed_records import STORAGE, VERSION
from task.step_15_01_03_collect.notion_markdown import digest


def relative(path):
    return path.relative_to(BASE).as_posix()


def check_vectors(name, selected):
    """저장된 본문과 메타데이터를 확인하고 ID별 벡터 지문을 남긴다."""
    db = STORAGE / "Vector Database"
    if not (db / "chroma.sqlite3").is_file():
        raise FileNotFoundError("STEP 15-5 저장소가 필요합니다.")
    client = chromadb.PersistentClient(path=str(db))
    notes = client.get_collection(name, embedding_function=None)
    if inspect_saved(notes, selected) != selected.keys():
        raise ValueError("기본 레코드와 DB의 ID가 다릅니다.")
    saved = notes.get(include=["embeddings"])
    return {key: digest(np.asarray(vector, dtype="<f4").tobytes())
            for key, vector in zip(saved["ids"], saved["embeddings"], strict=True)}


def check_sources(snapshot, pages, folder):
    """같은 원본을 메모리에서 다시 정제해 줄 범위와 제외 사유까지 대조한다."""
    tokenizer = Tokenizer.from_file(str(TOKENIZER)).compile()
    docs = read(folder / "documents.json")
    chunks, records = [], []
    files = {snapshot / "manifest.json"}
    for page, doc in zip(pages, docs, strict=True):
        rebuilt, parts, rows = process(snapshot, page, tokenizer)
        if rebuilt != doc:
            raise ValueError("정제 문서가 원본과 다릅니다.")
        chunks.extend(parts)
        records.extend(rows)
        path = BASE / doc["source"]
        files.update((path, path.with_name("source.txt")))
        for asset in page["attachments"]:
            image = path.with_name(asset["name"])
            if image.stat().st_size != asset["bytes"]:
                raise ValueError("첨부파일 크기가 다릅니다.")
            files.add(image)
    if files != {p for p in snapshot.rglob("*") if p.is_file()}:
        raise ValueError("원본 폴더와 manifest의 파일 목록이 다릅니다.")
    if chunks != read(folder / "chunks.json") or records != read(folder / "records.json"):
        raise ValueError("원본에서 다시 만든 조각 또는 검색 레코드가 다릅니다.")
    return docs, records


def build(snapshot, name, pages, docs, records, vectors):
    sources, entries = {}, {}
    for page, doc in zip(pages, docs, strict=True):
        path = BASE / doc["source"]
        sources[doc["page_id"]] = {
            "title": doc["title"], "dates": doc["dates"], "source": doc["source"],
            "markdown_sha256": doc["markdown_sha256"], "raw": relative(path.with_name("source.txt")),
            "source_sha256": page["source_sha256"], "references": doc["references"],
            "record_ids": [], "attachments": [],
        }
    for row in records:
        key, meta = row["id"], row["metadata"]
        stored = key in vectors
        if stored != (meta["group"] == "기본") or not meta["reason"]:
            raise ValueError("저장 여부 또는 분류 사유를 확인하세요.")
        source = sources[meta["page_id"]]
        source["record_ids"].append(key)
        entries[key] = {
            **meta, "stored": stored, "vector_sha256": vectors.get(key),
            "text_sha256": digest(row["embedding_text"].encode()), "image_lines": [],
        }
    if set(vectors) - entries.keys():
        raise ValueError("원본이 없는 벡터가 있습니다.")

    for page, doc in zip(pages, docs, strict=True):
        source = sources[doc["page_id"]]
        ids = source["record_ids"]
        source["stored_count"] = sum(entries[k]["stored"] for k in ids)
        if not ids:
            source["status"] = "학습 본문 없음"
        elif not source["stored_count"]:
            source["status"] = "기본 조각 없음"
        else:
            source["status"] = "검색 대상"
        assets = {a["name"]: a for a in page["attachments"]}
        for image in doc["images"]:
            line = image["line"]
            matches = [k for k in ids if entries[k]["start_line"] <= line <= entries[k]["end_line"]]
            if len(matches) > 1:
                raise ValueError("이미지 위치에 해당하는 조각이 겹칩니다.")
            # 줄 범위 밖의 이미지는 원본에만 연결한다.
            owner = matches[0] if matches else None
            if owner:
                entries[owner]["image_lines"].append(line)
            path = Path(doc["source"]).with_name(image["name"])
            source["attachments"].append({
                **assets[image["name"]], "path": path.as_posix(), "line": line, "record_id": owner,
            })
    return {
        "snapshot": snapshot.name, "collection": name, "embedding_version": VERSION,
        "dimension": DIMENSION, "space": "cosine", "sources": sources, "records": entries,
    }


def summarize(catalog):
    sources = catalog["sources"].values()
    rows = catalog["records"].values()
    images = [a for src in sources for a in src["attachments"]]
    linked = sum(a["record_id"] is not None for a in images)
    groups = Counter(r["group"] for r in rows)
    stored = sum(r["stored"] for r in rows)
    lines = [
        "# STEP 15-6 스토리지 통합 점검", "",
        f"저장본 {catalog['snapshot']} · 컬렉션 {catalog['collection']}", "",
        f"- 원본 {len(sources)}개와 이미지 참조 {len(images)}개를 확인했습니다.",
        f"- 조각 범위 안에 이미지 {linked}개가 있고 나머지 {len(images) - linked}개는 원본 줄에만 연결했습니다.",
        f"- 전체 {len(rows)}건 중 기본 {groups['기본']}건을 저장했습니다. "
        f"보충 {groups['보충']}건과 보류 {groups['보류']}건은 카탈로그에 사유를 남겼습니다.",
        f"- {sum(s['stored_count'] > 0 for s in sources)}개 문서의 {stored}개 벡터를 대조했습니다. "
        f"벡터 차원은 {catalog['dimension']}입니다.", "",
        "줄 번호는 각 Markdown 파일의 첫 줄을 1로 세며 끝 줄을 포함합니다. "
        "원본과 정제 결과를 대조하고 DB의 ID, 본문, 메타데이터, 벡터 차원과 길이를 확인했습니다.",
        "", "| 날짜 또는 주제 | 조각 | DB 저장 | 이미지 | 상태 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for s in sources:
        label = " ~ ".join(s["dates"]) or s["title"]
        lines.append(f"| {label} | {len(s['record_ids'])} | {s['stored_count']} | "
                     f"{len(s['attachments'])} | {s['status']} |")
    return "\n".join(lines) + "\n"


def save(path, content, verify_only):
    if path.is_file() and path.read_bytes() == content:
        return
    if verify_only:
        raise ValueError(f"{path.name} 파일이 없거나 현재 대조 결과와 다릅니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
    Path(temp.name).replace(path)


def sync(snapshot=None, verify_only=False, pages=None):
    name, selected = load_records(snapshot, pages)
    snapshot = SNAPSHOTS / name.removeprefix("learning_notes_notion_")
    pages = read(snapshot / "manifest.json")["pages"]
    docs, records = check_sources(snapshot, pages, OUTPUT / snapshot.name)
    vectors = check_vectors(name, selected)
    catalog = build(snapshot, name, pages, docs, records, vectors)
    folder = STORAGE / "Data Catalog" / snapshot.name
    summary = summarize(catalog)
    content = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode()
    save(folder / "catalog.json", content, verify_only)
    save(folder / "report.md", summary.encode(), verify_only)
    if read(folder / "catalog.json") != catalog:
        raise RuntimeError("저장 후 카탈로그 대조 실패")
    return folder, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="저장된 카탈로그와 보고서만 대조")
    args = parser.parse_args()
    folder, summary = sync(verify_only=args.verify)
    print("\n".join(summary.splitlines()[4:8]))
    print("통합 점검 완료 |", relative(folder))


if __name__ == "__main__":
    main()
