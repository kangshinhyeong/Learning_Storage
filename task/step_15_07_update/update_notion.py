"""STEP 15-7. 상위 페이지의 새 필기와 변경분을 수집하고 검증된 저장본을 사용한다."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from chromadb.api.shared_system_client import SharedSystemClient

from task.step_15_01_03_collect import check_notion as access
from task.step_15_01_03_collect import collect_notion as raw
from task.step_15_01_03_collect.notion_api import fetch_body
from task.step_15_04_clean import clean_notion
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


def explain(exc):
    """토큰, 서명 URL, 본문이 섞일 수 있는 예외는 종류만 표시한다."""
    return str(exc) if type(exc) in (RuntimeError, ValueError) else type(exc).__name__


def original(info):
    return {"title": info["title"], "dates": info["dates"]}


def plan(previous, token, held):
    root, titles = access.load_scope()
    saved = raw.scope()
    old = {p["id"]: p for p in raw.read(previous / "manifest.json")["pages"]}
    # 저장된 필기가 목록에서 빠지면 임의로 삭제하지 않는다.
    if not old.keys() <= titles.keys():
        raise ValueError("저장된 필기가 수집 목록에 없습니다. 목록을 확인하세요.")
    raw.verify(previous, {k: saved[k] for k in old})
    excluded = access.load_excluded()
    pages = dict(saved)
    for k, title in access.find_pages(root, token).items():
        if k in excluded:
            continue
        dates = access.study_dates(title)
        if k in saved:
            # 날짜를 고친 제목은 따라간다. 날짜가 사라진 제목은 아래 확인에서 보류된다.
            if " ".join(title.split()) != " ".join(saved[k]["title"].split()) and (dates or not saved[k]["dates"]):
                pages[k] = {"title": title, "dates": dates}
        elif dates:
            pages[k] = {"title": title, "dates": dates}
        else:
            # 템플릿이나 개인 페이지가 섞이지 않도록 날짜로 시작하는 필기만 추가한다.
            print("날짜 없는 페이지 제외 |", title)
    rows = access.check_access(root, {k: p["title"] for k, p in pages.items()}, token)
    if not any(r["status"] == "확인" for r in rows):
        raise ValueError("접근할 수 있는 필기가 없습니다. 연결 권한을 확인하세요.")
    edits = {}
    for r in rows:
        k = r["id"]
        if r["status"] == "확인" and r["last_edited_time"]:
            edits[k] = r["last_edited_time"]
        else:
            hold(k, r["status"], pages, old, held)
    # 최초 연결 도구의 접근 확인 시각은 실제 수집 시각을 보증하지 않는다.
    changed = [k for k in edits if k not in old or old[k].get("last_edited_time") != edits[k]
               or original(old[k]) != pages[k]]
    fresh = [k for k in changed if k not in old]
    print(f"기존 {len(old)}개 중 수정 {len(changed)-len(fresh)}개 | 새 필기 {len(fresh)}개")
    for k in fresh:
        print("새 필기 |", pages[k]["title"])
    return root, saved, pages, old, edits, changed


def hold(key, reason, pages, old, held):
    """문제가 있는 필기만 이번 갱신에서 뺀다. 기존 필기는 이전 저장본을 계속 쓴다."""
    held.append(f"{pages[key]['title']} | {reason}")
    if key in old:
        pages[key] = original(old[key])
    else:
        del pages[key]


def collect_page(stage, key, page, info, edited, token, root, tokenizer):
    """한 페이지를 임시 폴더에 받고 정제까지 확인한다. 비어 있는 새 페이지는 None을 돌려준다."""
    body, blobs, metadata = fetch_body(key, token, {"last_edited_time": edited})
    if not info and not body.strip():
        print("빈 페이지 보류 |", page["title"])
        return None
    time.sleep(0.35)
    current = access.get_object("pages", key, token)
    status = access.verify(current, key, root, page["title"], token, {})
    if status != "확인" or current["last_edited_time"] != edited:
        raise ValueError("수집 중 페이지가 변경됐습니다. 다음 실행에서 다시 시도합니다.")
    if info and metadata["unknown_blocks"] > info.get("unknown_blocks", info.get("aliases", 0)):
        raise ValueError("지원하지 않는 블록이 늘었습니다. 원본을 확인하세요.")
    folder = stage / key
    folder.mkdir()
    row = raw.save_page(folder, key, page, body, blobs, metadata)
    doc, chunks, records = clean_notion.process(folder, row, tokenizer)
    if records:
        clean_notion.check([doc], chunks, records)
    return row


def collect_changes(stage, token, root, pages, old, edits, changed, held):
    tokenizer = clean_notion.Tokenizer.from_file(str(clean_notion.TOKENIZER)).compile()
    rows = {}
    for key in changed:
        try:
            row = collect_page(stage, key, pages[key], old.get(key), edits[key], token, root, tokenizer)
        except (OSError, HTTPException, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as exc:
            hold(key, explain(exc), pages, old, held)
        else:
            if row:
                rows[key] = row
            else:
                del pages[key]
        time.sleep(0.35)
    return rows


def reopen(path, name, count):
    """새 프로세스에서 열어 디스크에 남은 자료만으로 검색되는지 확인한다."""
    code = ("import sys, chromadb; c = chromadb.PersistentClient(path=sys.argv[1])"
            ".get_collection(sys.argv[2], embedding_function=None); "
            "v = c.get(include=['embeddings'])['embeddings']; "
            "r = c.query(query_embeddings=[v[0].tolist()], n_results=1); "
            "sys.exit(len(v) != int(sys.argv[3]) or not r['ids'][0])")
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(path), name, str(count)],
                            capture_output=True)
    if result.returncode:
        raise RuntimeError("새 컬렉션을 다시 열 수 없습니다. 이전 저장본을 유지합니다.")


def index(previous, candidate, old_pages, pages):
    """텍스트와 모델이 같은 벡터만 재사용하고 출처는 새 저장본으로 지정한다."""
    old_name, before = db.load_records(previous, old_pages)
    name, selected = db.load_records(candidate, pages)
    client = db.chromadb.PersistentClient(path=str(db.STORAGE / "Vector Database"))
    prior = client.get_collection(old_name, embedding_function=None)
    if db.inspect_saved(prior, before) != before.keys():
        raise ValueError("이전 벡터와 검색 대상이 일치하지 않습니다.")
    result = prior.get(include=["embeddings"])
    vectors = dict(zip(result["ids"], result["embeddings"], strict=True))
    reuse = [k for k, (text, _) in selected.items() if k in before and before[k][0] == text]
    remaining = selected.keys() - set(reuse)
    notes = client.create_collection(
        name, embedding_function=None, configuration={"hnsw": db.HNSW}
    )
    for i in range(0, len(reuse), db.BATCH_SIZE):
        keys = reuse[i:i + db.BATCH_SIZE]
        notes.add(ids=keys, documents=[selected[k][0] for k in keys],
                  metadatas=[selected[k][1] for k in keys], embeddings=[vectors[k].tolist() for k in keys])
    if remaining:
        db.add_missing(notes, selected, [k for k in selected if k in remaining])
    if db.inspect_saved(notes, selected) != selected.keys():
        raise ValueError("새 컬렉션의 저장 건수가 다릅니다.")
    reopen(db.STORAGE / "Vector Database", name, len(selected))
    print(f"벡터 재사용 {len(reuse)}건 | 새 임베딩 {len(remaining)}건")
    return len(reuse), len(remaining)


def update(token, *, preview=False, held=None):
    """held에는 이번에 반영하지 못한 필기와 이유를 담는다."""
    held = [] if held is None else held
    with lock():
        # 반복 실행 중 이전 실행의 인덱스 캐시 때문에 저장본을 못 읽는 경우가 있어 새로 연결한다.
        SharedSystemClient.clear_system_cache()
        folders = raw.snapshots()
        if not folders:
            raise ValueError("검증된 기존 저장본이 필요합니다.")
        previous = folders[-1]
        root, saved, pages, old, edits, changed = plan(previous, token, held)
        if preview or not changed:
            return None
        old_pages = {k: saved[k] for k in old}
        sync(previous, verify_only=True, pages=old_pages)
        with TemporaryDirectory(dir=raw.SNAPSHOTS, prefix=".staging-") as directory:
            stage = Path(directory)
            updated = collect_changes(stage, token, root, pages, old, edits, changed, held)
            if not updated:
                return None
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            if stamp <= previous.name:
                raise RuntimeError("시스템 시각과 저장본 순서를 확인하세요.")
            candidate = raw.SNAPSHOTS / stamp
            candidate.mkdir()
            marker = candidate.with_suffix(".pending")
            marker.touch()
            for k, info in old.items():
                if k not in updated:
                    shutil.copytree(previous / info["folder"], candidate / info["folder"])
            for k, row in updated.items():
                source = stage / k / row["folder"]
                if (candidate / row["folder"]).exists():
                    row["folder"] += "-" + k[:8]
                shutil.copytree(source, candidate / row["folder"])
        rows = [updated.get(k) or old[k] for k in pages]
        raw.write(candidate / "manifest.json", {
            "created_utc": stamp, "provider": "Notion REST API", "previous": previous.name,
            "pages": rows,
        })
        raw.verify(candidate, pages)
        clean_notion.clean(candidate, pages)
        counts = index(previous, candidate, old_pages, pages)
        sync(candidate, pages=pages)
        sync(candidate, verify_only=True, pages=pages)
        if raw.snapshots()[-1] != previous or raw.scope() != saved or access.load_scope()[0] != root:
            raise RuntimeError("실행 중 수집 목록 또는 기존 저장본이 바뀌었습니다.")
        # 목록을 먼저 바꾼다. 직후 중단되면 다음 실행에서 달라진 페이지를 다시 수집한다.
        if pages != saved:
            access.save_scope(pages)
        marker.unlink()
        print("새 저장본 검증 완료", stamp, flush=True)
        return counts


def run(token, *, minutes=None, preview=False):
    """종료 코드 0은 성공, 1은 갱신 중단, 3은 일부 필기 보류를 뜻한다."""
    while True:
        held, code = [], 0
        try:
            update(token, preview=preview, held=held)
        except Exception as exc:
            print("[!] 갱신 중단 |", explain(exc), file=sys.stderr, flush=True)
            code = 1
        # 예약 스크립트는 [!]로 시작하는 줄만 기록하고 알린다.
        for line in held:
            print("[!] 보류 |", line, file=sys.stderr, flush=True)
        if not minutes:
            return code or (3 if held else 0)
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
