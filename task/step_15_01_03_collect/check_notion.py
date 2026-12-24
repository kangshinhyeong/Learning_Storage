"""STEP 15-2. 승인한 페이지의 메타데이터만 조회한다. 본문은 수집하지 않는다."""
import argparse
import getpass
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

BASE = Path(__file__).resolve().parents[2]
LIST = BASE / "data" / "notion" / "approved_pages.json"
REPORT = BASE / "storage" / "notion_access.json"
VERSION = "2026-12-01"


def load_scope(path=None):
    path = path or LIST
    if not path.is_file():
        raise ValueError("이 PC에 비공개 승인 목록이 없습니다. 먼저 승인 목록을 복원하세요.")
    data = json.loads(path.read_text(encoding="utf-8"))
    root = UUID(data["root_id"]).hex
    pages = {UUID(item["id"]).hex: item["title"] for item in data["pages"]}
    excluded = {UUID(key).hex for key in data.get("excluded_ids", [])}
    if not pages or len(pages) != len(data["pages"]) or root in pages:
        raise ValueError("승인 목록이 비었거나 중복 ID 또는 상위 페이지가 있습니다.")
    if excluded.intersection(pages):
        raise ValueError("제외한 페이지가 승인 목록에 포함되어 있습니다.")
    if data.get("approved_count") != len(pages):
        raise ValueError("승인 건수와 목록이 다릅니다. 최신 비공개 승인 목록을 확인하세요.")
    if any(not isinstance(t, str) or not t.strip() for t in pages.values()):
        raise ValueError("페이지 제목이 비어 있습니다.")
    return root, pages


def load_excluded():
    data = json.loads(LIST.read_text(encoding="utf-8"))
    return {UUID(key).hex for key in data.get("excluded_ids", [])}


def save_scope(pages):
    """상위 페이지와 제외 목록은 유지하고 수집할 페이지 목록만 한 번에 교체한다."""
    data = json.loads(LIST.read_text(encoding="utf-8"))
    data["pages"] = [{"id": key, **page} for key, page in pages.items()]
    data["approved_count"] = len(pages)
    temp = LIST.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    load_scope(temp)
    temp.replace(LIST)


def study_dates(title):
    """제목 앞의 날짜를 읽는다. 날짜가 없거나 잘못되면 주제 노트로 처리한다."""
    day = r"(?:(\d{4})년\s*)?(?:(\d{1,2})월\s*)?(\d{1,2})일\s*(?:\([^)]*\))?"
    match = re.match(r"\s*(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*(?:\([^)]*\))?(?:\s*[~∼-]\s*" + day + ")?", title)
    if not match:
        return []
    year, month, start, year2, month2, end = (int(v) if v else None for v in match.groups())
    try:
        days = [date(year, month, start)]
        if end:
            days.append(date(year2 or year, month2 or month, end))
    except ValueError:
        return []
    return [d.isoformat() for d in days] if days == sorted(days) else []


def read_token():
    token = os.getenv("NOTION_CAMPUS_TOKEN", "").strip()
    if not token and sys.stdin.isatty():
        token = getpass.getpass("Notion API 토큰을 입력하세요 (화면에 표시되지 않음) > ").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("토큰이 없습니다. VS Code 터미널에서 직접 실행해 주세요.")
    return token


def get_object(kind, object_id, token, cursor=None):
    """승인 목록 검사와 별도 수집 명령에서 공통으로 쓰는 읽기 전용 요청이다."""
    key = UUID(object_id).hex
    if kind in ("pages", "blocks"):
        path = f"/v1/{kind}/{key}"
    elif kind == "markdown":
        path = f"/v1/pages/{key}/markdown"
    elif kind == "children":
        path = f"/v1/blocks/{key}/children?page_size=100"
        if cursor:
            path += "&" + urlencode({"start_cursor": cursor})
    else:
        raise ValueError("허용하지 않은 요청입니다.")
    headers = {"Authorization": "Bearer " + token, "Notion-Version": VERSION,
               "Accept": "application/json"}
    for attempt in range(3):
        conn = HTTPSConnection("api.notion.com", timeout=20)
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            status = response.status
            if status == 200:
                return json.loads(response.read())
            if status == 401:
                raise RuntimeError("인증 실패(401). 토큰과 워크스페이스를 확인하세요.")
            if status in (403, 404):
                return None
            if status not in (429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"Notion API 응답 오류({status}). 점검을 중단했습니다.")
            wait = max(1, int(response.getheader("Retry-After", str(2 ** attempt))))
        finally:
            conn.close()
        time.sleep(wait)


def find_pages(root, token):
    """상위 페이지와 토글 안의 하위 페이지 ID와 제목만 찾는다. 하위 페이지 안은 조회하지 않는다."""
    found, seen, stack = {}, set(), [root]
    while stack:
        parent = stack.pop()
        if parent in seen:
            continue
        seen.add(parent)
        cursor = None
        while True:
            data = get_object("children", parent, token, cursor)
            if data is None and parent != root:
                print("하위 블록 접근 불가 | 이 안의 새 필기는 찾지 못합니다.")
                break
            if data is None:
                raise ValueError("상위 페이지의 하위 목록에 접근할 수 없습니다. 연결 권한을 확인하세요.")
            for block in data["results"]:
                if block.get("in_trash") or block.get("archived"):
                    continue
                key = UUID(block["id"]).hex
                if block.get("type") == "child_page":
                    if block["child_page"]["title"].strip():
                        found[key] = block["child_page"]["title"]
                elif block.get("has_children") and block.get("type") != "child_database":
                    stack.append(key)
            time.sleep(0.35)
            if not data["has_more"]:
                break
            cursor = data["next_cursor"]
    return found


def check_parent(parent, root, token, cache):
    """토글 등 중간 블록을 거쳐 처음 만나는 페이지가 승인한 루트인지 확인한다."""
    seen = set()
    while parent.get("type") == "block_id":
        key = UUID(parent["block_id"]).hex
        if key in seen or len(seen) >= 32:
            return "상위 블록 경로 확인 필요"
        seen.add(key)
        if key not in cache:
            time.sleep(0.35)
            block = get_object("blocks", key, token)
            if block is None:
                return "상위 블록 접근 불가"
            if block.get("object") != "block" or UUID(block["id"]).hex != key:
                return "상위 블록 ID 불일치"
            if block.get("in_trash") or block.get("archived"):
                return "상위 블록 휴지통"
            # 같은 토글은 한 번만 조회하고, 응답 중 상위 경로만 보관한다.
            cache[key] = block.get("parent") or {}
        parent = cache[key]

    if parent.get("type") != "page_id":
        return "상위 유형 확인 필요"
    if UUID(parent["page_id"]).hex != root:
        return "상위 페이지 불일치"
    return "확인"


def verify(page, key, root, title, token, cache):
    if page is None:
        return "접근 불가"
    if page.get("object") != "page" or UUID(page["id"]).hex != key:
        return "ID 불일치"
    if page.get("in_trash") or page.get("archived"):
        return "휴지통"
    items = page["properties"]["title"]["title"]
    current = "".join(item["plain_text"] for item in items)
    if " ".join(current.split()) != " ".join(title.split()):
        return "제목 확인 필요"
    return check_parent(page.get("parent") or {}, root, token, cache)


def check_access(root, pages, token):
    rows = []
    cache = {}
    for i, (key, title) in enumerate(pages.items(), 1):
        page = get_object("pages", key, token)
        status = verify(page, key, root, title, token, cache)
        row = {"id": key, "status": status, "readable": page is not None}
        if status == "확인":
            row["last_edited_time"] = page["last_edited_time"]
        else:
            print(f"{i}번 | {status} | {title}")
        rows.append(row)
        time.sleep(0.35)
    return rows


def main():
    parser = argparse.ArgumentParser(description="승인한 Notion 페이지 연결 확인")
    parser.add_argument("--offline", action="store_true", help="네트워크 없이 승인 목록만 검증")
    args = parser.parse_args()
    root, pages = load_scope()
    print(f"로컬 승인 목록 {len(pages)}개 | 중복 없음")
    if args.offline:
        return

    rows = check_access(root, pages, read_token())
    counts = Counter(row["status"] for row in rows)
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "pages": rows}
    REPORT.parent.mkdir(exist_ok=True)
    temp = REPORT.with_suffix(".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(REPORT)
    readable = sum(row["readable"] for row in rows)
    pending = len(rows) - counts["확인"] - counts["휴지통"]
    print(f"페이지 조회 성공 {readable}/{len(rows)} | 본문 수집 0개")
    print(f"수집 가능 {counts['확인']}개 | 휴지통 제외 {counts['휴지통']}개 | 재확인 {pending}개")
    if pending or not counts["확인"]:
        raise SystemExit("수집 가능 상태와 위 항목을 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, HTTPException, KeyError, TypeError, AttributeError):
        raise SystemExit("연결, 응답 형식 또는 파일을 확인하세요. 점검을 중단했습니다.") from None
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("연결 확인을 취소했습니다.") from None
