"""STEP 15-7. 승인 목록의 변경분만 수집하고 검증된 저장본을 사용한다."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_15_01_03_collect import check_notion as access
from task.step_15_01_03_collect import collect_notion as raw
from task.step_15_01_03_collect.notion_api import fetch_body
from task.step_15_04_clean.clean_notion import clean
from task.step_15_05_embed import embed_notion as db
from task.step_15_06_catalog.catalog_notion import sync


@contextmanager
def lock():
    """프로세스가 종료되면 OS가 잠금을 해제한다."""
    path = db.STORAGE / "update.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("다른 업데이트가 진행 중입니다.") from None
        yield


def plan(previous, token):
    root, titles = access.load_scope()
    pages = raw.scope()
    old = {p["id"]: p for p in raw.read(previous / "manifest.json")["pages"]}
    # 승인 범위가 바뀌면 임의로 추가하거나 삭제하지 않는다.
    if old.keys() != titles.keys() or any(
        pages[k]["dates"] != old[k]["dates"] or old[k]["title"] != titles[k] for k in titles
    ):
        raise ValueError("승인 목록과 기존 저장본이 다릅니다. 신규·제외 후보를 확인하세요.")
    raw.verify(previous, pages)
    rows = access.check_access(root, titles, token)
    if any(r["status"] != "확인" for r in rows):
        raise ValueError("휴지통·접근권한·제목·상위 경로를 확인하세요. 이전 저장본을 유지합니다.")
    edits = {r["id"]: r["last_edited_time"] for r in rows}
    if edits.keys() != old.keys() or not all(edits.values()):
        raise ValueError("수정 시각 또는 페이지 ID 확인이 필요합니다.")
    # 최초 연결 도구의 접근 확인 시각은 실제 수집 시각을 보증하지 않는다.
    changed = [k for k in old if old[k].get("last_edited_time") != edits[k]]
    print(f"승인 {len(old)}개 | 수집 대상 {len(changed)}개 | 재사용 {len(old)-len(changed)}개")
    return root, pages, old, edits, changed


def collect_changes(previous, candidate, token, root, pages, old, edits, changed):
    rows = []
    for key, info in old.items():
        if key not in changed:
            continue
        body, blobs, metadata = fetch_body(key, token, {"last_edited_time": edits[key]})
        time.sleep(0.35)
        page = access.get_object("pages", key, token)
        status = access.verify(page, key, root, pages[key]["title"], token, {})
        if status != "확인" or page["last_edited_time"] != edits[key]:
            raise ValueError("수집 중 페이지가 변경됐습니다. 다음 실행에서 재시도하세요.")
        if metadata["unknown_blocks"] > info.get("unknown_blocks", info.get("aliases", 0)):
            raise ValueError("지원하지 않는 블록이 늘었습니다. 원본을 확인하세요.")
        rows.append(raw.save_page(candidate, key, pages[key], body, blobs, metadata))
        time.sleep(0.35)
    return {r["id"]: r for r in rows}


def index(previous, candidate):
    """텍스트와 모델이 같은 벡터만 재사용하고 출처는 새 저장본으로 지정한다."""
    old_name, before = db.load_records(previous)
    name, selected = db.load_records(candidate)
    client = db.chromadb.PersistentClient(path=str(db.STORAGE / "Vector Database"))
    prior = client.get_collection(old_name, embedding_function=None)
    if db.inspect_saved(prior, before) != before.keys():
        raise ValueError("이전 벡터와 검색 대상이 일치하지 않습니다.")
    result = prior.get(include=["embeddings"])
    vectors = dict(zip(result["ids"], result["embeddings"], strict=True))
    reuse = [k for k, (text, _) in selected.items() if k in before and before[k][0] == text]
    remaining = selected.keys() - set(reuse)
    notes = client.create_collection(
        name, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
    )
    for i in range(0, len(reuse), db.BATCH_SIZE):
        keys = reuse[i:i + db.BATCH_SIZE]
        notes.add(ids=keys, documents=[selected[k][0] for k in keys],
                  metadatas=[selected[k][1] for k in keys], embeddings=[vectors[k].tolist() for k in keys])
    if remaining:
        db.add_missing(notes, selected, [k for k in selected if k in remaining])
    if db.inspect_saved(notes, selected) != selected.keys():
        raise ValueError("새 컬렉션의 저장 건수가 다릅니다.")
    print(f"벡터 재사용 {len(reuse)}건 | 새 임베딩 {len(remaining)}건")
    return len(reuse), len(remaining)


def update(token, *, preview=False):
    with lock():
        folders = raw.snapshots()
        if not folders:
            raise ValueError("검증된 기존 저장본이 필요합니다.")
        previous = folders[-1]
        root, pages, old, edits, changed = plan(previous, token)
        if preview or not changed:
            return None
        sync(previous, verify_only=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        if stamp <= previous.name:
            raise RuntimeError("시스템 시각과 저장본 순서를 확인하세요.")
        candidate = raw.SNAPSHOTS / stamp
        candidate.mkdir()
        marker = candidate.with_suffix(".pending")
        marker.touch()
        for k, info in old.items():
            if k not in changed:
                shutil.copytree(previous / info["folder"], candidate / info["folder"])
        updated = collect_changes(previous, candidate, token, root, pages, old, edits, changed)
        rows = [updated.get(k, info) for k, info in old.items()]
        raw.write(candidate / "manifest.json", {
            "created_utc": stamp, "provider": "Notion REST API", "previous": previous.name,
            "pages": rows,
        })
        raw.verify(candidate, pages)
        clean(candidate)
        counts = index(previous, candidate)
        sync(candidate)
        sync(candidate, verify_only=True)
        if raw.snapshots()[-1] != previous or raw.scope() != pages or access.load_scope()[0] != root:
            raise RuntimeError("실행 중 승인 범위 또는 기존 저장본이 바뀌었습니다.")
        marker.unlink()
        print("새 저장본 검증 완료", stamp, flush=True)
        return counts


def run(token, *, minutes=None, preview=False):
    while True:
        try:
            update(token, preview=preview)
        except Exception as exc:
            # 토큰, 서명 URL, 본문을 예외 로그로 내보내지 않는다.
            reason = str(exc) if type(exc) in (RuntimeError, ValueError) else type(exc).__name__
            print("갱신 중단 |", reason, file=sys.stderr, flush=True)
            if not minutes:
                return 1
        if not minutes:
            return 0
        print(f"{minutes}분 후 다시 확인합니다. 종료 Ctrl+C", flush=True)
        time.sleep(minutes * 60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="수정 시각만 확인")
    mode.add_argument("--once", action="store_true", help="한 번 갱신")
    mode.add_argument("--watch", type=int, metavar="분", help="종료할 때까지 지정한 분 간격으로 갱신")
    args = parser.parse_args()
    if args.watch is not None and args.watch < 1:
        parser.error("분 단위 양수를 입력하세요.")
    try:
        return run(access.read_token(), minutes=args.watch, preview=args.plan)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except KeyboardInterrupt:
        print("자동 업데이트를 종료했습니다.")


if __name__ == "__main__":
    raise SystemExit(main())
