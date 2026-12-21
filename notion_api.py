"""직접 API로 다시 수집할 때만 사용한다. 링크된 다른 페이지를 따라가지 않는다."""
import html
import re
import time
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urlsplit
from uuid import UUID

from check_notion import get_object, load_scope, read_token, verify
from notion_markdown import media_refs


def download(ref):
    """Notion 파일 저장소로만 요청한다. API 토큰과 쿠키를 첨부하지 않는다."""
    url = urlsplit(html.unescape(ref))
    host = url.hostname or ""
    allowed = host == "file.notion.so" or re.fullmatch(
        r"(?:prod-files-secure|s3-us-west-2|s3|notion-secure)(?:\.s3)?(?:[.-]us-west-2)?\.amazonaws\.com",
        host,
    )
    if not allowed or url.scheme != "https" or url.netloc != host:
        raise ValueError("첨부 주소가 허용 범위 밖입니다. 외부 링크는 자동 다운로드하지 않습니다.")
    conn = HTTPSConnection(host, timeout=45)
    try:
        conn.request("GET", url.path + ("?" + url.query if url.query else ""))
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"첨부파일 응답 오류({response.status})")
        return response.read()
    finally:
        conn.close()


def live_pages():
    root, pages = load_scope()
    token = read_token()
    parents = {}
    for i, (key, title) in enumerate(pages.items(), 1):
        print(f"수집 중 {i}/{len(pages)}", flush=True)
        try:
            page = get_object("pages", key, token)
            status = verify(page, key, root, title, token, parents)
            if status != "확인":
                raise RuntimeError(f"{i}번 페이지 | {status} | 수집 중단")
            time.sleep(0.35)
            result = get_object("markdown", key, token)
            if not result or result.get("object") != "page_markdown" or UUID(result["id"]).hex != key:
                raise RuntimeError("페이지 본문 응답을 확인하세요.")
            if result.get("truncated") is not False:
                raise RuntimeError("본문이 잘려서 저장을 중단했습니다.")
            body = result["markdown"]
            blobs = {ref: download(ref) for ref in media_refs(body)}
            if "x-amz-signature=" in body.lower():
                rest = body
                for ref in blobs:
                    rest = rest.replace(ref, "")
                if "x-amz-signature=" in rest.lower():
                    raise ValueError("처리되지 않은 임시 링크가 있습니다.")
            yield key, body, blobs, {
                "last_edited_time": page["last_edited_time"],
                "unknown_blocks": len(result.get("unknown_block_ids", [])),
            }
            time.sleep(0.35)
        except (OSError, HTTPException, KeyError, TypeError, AttributeError, ValueError):
            raise RuntimeError(f"{i}번 페이지 본문 또는 첨부 응답을 확인하세요.") from None
