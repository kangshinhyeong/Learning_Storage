"""STEP 15-2. 승인한 페이지의 메타데이터만 조회한다. 본문은 수집하지 않는다."""
import argparse
import getpass
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from uuid import UUID

BASE = Path(__file__).resolve().parent
LIST = BASE / "data" / "notion" / "approved_pages.json"
REPORT = BASE / "storage" / "notion_access.json"
VERSION = "2026-12-01"


def load_scope(path=LIST):
    if not path.is_file():
        raise ValueError("이 PC에 비공개 승인 목록이 없습니다. 먼저 승인 목록을 복원하세요.")
    data = json.loads(path.read_text(encoding="utf-8"))
    root = UUID(data["root_id"]).hex
    pages = {UUID(item["id"]).hex: item["title"] for item in data["pages"]}
    if len(pages) != 36 or len(pages) != len(data["pages"]) or root in pages:
        raise ValueError("승인한 36개 페이지와 목록이 다르거나 중복됩니다.")
    if any(not isinstance(t, str) or not t.strip() for t in pages.values()):
        raise ValueError("페이지 제목이 비어 있습니다.")
    return root, pages


def read_token():
    token = os.getenv("NOTION_CAMPUS_TOKEN", "").strip()
    if not token and sys.stdin.isatty():
        token = getpass.getpass("Notion API 토큰을 입력하세요 (화면에 표시되지 않음) > ").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("토큰이 없습니다. VS Code 터미널에서 직접 실행해 주세요.")
    return token


def get_page(page_id, token):
    """정해진 API 주소만 호출하고 리디렉션, 본문 블록 조회, 검색은 하지 않는다."""
    headers = {"Authorization": "Bearer " + token, "Notion-Version": VERSION,
               "Accept": "application/json"}
    for attempt in range(3):
        conn = HTTPSConnection("api.notion.com", timeout=20)
        try:
            conn.request("GET", "/v1/pages/" + UUID(page_id).hex, headers=headers)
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


def verify(page, key, root, title):
    if page is None:
        return "접근 불가"
    if page.get("object") != "page" or UUID(page["id"]).hex != key:
        return "ID 불일치"
    if page.get("in_trash") or page.get("archived"):
        return "휴지통"
    parent = page.get("parent", {})
    if parent.get("type") != "page_id" or UUID(parent["page_id"]).hex != root:
        return "상위 페이지 확인 필요"
    items = page["properties"]["title"]["title"]
    current = "".join(item["plain_text"] for item in items)
    if " ".join(current.split()) != " ".join(title.split()):
        return "제목 확인 필요"
    return "확인"


def check_access(root, pages, token):
    rows = []
    for i, (key, title) in enumerate(pages.items(), 1):
        page = get_page(key, token)
        status = verify(page, key, root, title)
        row = {"id": key, "status": status}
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
    print(f"API 연결 확인 {counts['확인']}/{len(pages)} | 본문 수집 0개")
    if counts["확인"] != len(pages):
        raise SystemExit("미확인 항목이 있습니다. 접근 권한과 페이지 위치를 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, HTTPException, KeyError, TypeError, AttributeError):
        raise SystemExit("연결, 응답 형식 또는 파일을 확인하세요. 점검을 중단했습니다.") from None
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("연결 확인을 취소했습니다.") from None
