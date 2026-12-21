"""STEP 15-3. 승인된 필기만 날짜별로 저장한다. 기존 원본과 DB는 변경하지 않는다."""
import argparse
import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_15_01_03_collect.check_notion import BASE, LIST, REPORT, load_scope
from task.step_15_01_03_collect.notion_markdown import code_blocks, compare_original, digest, media_refs, render

SNAPSHOTS = BASE / "data" / "Object Store"


def snapshots():
    """수집과 통합 검증을 마치지 않은 후보는 기본 명령에서 제외한다."""
    return sorted(p.parent for p in SNAPSHOTS.glob("20*Z/manifest.json")
                  if not p.parent.with_suffix(".pending").exists())


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scope():
    _, titles = load_scope()
    return {UUID(p["id"]).hex: {"title": titles[UUID(p["id"]).hex], "dates": p["dates"]}
            for p in read(LIST)["pages"]}


def from_connector(stage, pages):
    """이미 연결된 Notion에서 받은 본문과 파일을 승인 목록 및 접속 보고서와 대조한다."""
    allowed = {p["id"]: p["last_edited_time"] for p in read(REPORT)["pages"]
               if p["status"] == "확인" and p.get("readable")}
    rows = read(stage / "pages.json")
    if len(rows) != len(pages) or {r["id"] for r in rows} != set(pages):
        raise ValueError("승인 목록과 입력 페이지가 다릅니다.")
    for i, row in enumerate(rows):
        key, body = row["id"], row["body"]
        if not allowed.get(key) or allowed[key] != row["access_last_edited_time"]:
            raise ValueError("접근 보고서와 입력 정보가 다릅니다.")
        if row["refs"] != list(media_refs(body)):
            raise ValueError("본문과 첨부파일 목록이 다릅니다.")
        blobs = {}
        for j, ref in enumerate(row["refs"]):
            payload = (stage / f"img_{i}_{j}.b64").read_bytes().strip()
            blobs[ref] = base64.b64decode(payload, validate=True)
        yield key, body, blobs, {"access_last_edited_time": allowed[key]}


def save_page(folder, key, page, body, blobs, info):
    if not body.strip() or not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("잘못된 본문 또는 ID입니다.")
    dates = page["dates"]
    if not all(re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in dates):
        raise ValueError("학습 날짜를 확인하세요.")
    day = dates[0] if dates else "topics"
    if (folder / day).exists():
        day += "-" + key[:8]
    dest = folder / day
    dest.mkdir()
    raw = body
    refs = media_refs(body)
    if set(refs) != set(blobs):
        raise ValueError("본문에서 참조한 첨부파일이 누락됐습니다.")
    assets, local = [], {}
    for j, (ref, kind) in enumerate(refs.items(), 1):
        blob = blobs[ref]
        if blob.startswith(b"\x89PNG\r\n\x1a\n") and blob.endswith(b"IEND\xaeB\x60\x82"):
            ext = "png"
        elif blob.startswith(b"\xff\xd8") and blob.endswith(b"\xff\xd9"):
            ext = "jpg"
        elif blob.startswith((b"GIF87a", b"GIF89a")):
            ext = "gif"
        elif blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
            ext = "webp"
        elif kind != "image" and blob and not blob.lstrip().lower().startswith(b"<html"):
            ext = "pdf" if blob.startswith(b"%PDF") else "bin"
        else:
            raise ValueError("첨부파일 형식이 올바르지 않습니다.")
        name = f"{kind}-{j:03d}.{ext}"
        (dest / name).write_bytes(blob)
        assets.append({"name": name, "kind": kind, "bytes": len(blob), "sha256": digest(blob)})
        local[ref] = name
        # 직접 API의 임시 서명 링크는 보관하지 않는다.
        if ref.startswith("https://"):
            raw = raw.replace(ref, name)

    title = page["title"]
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:55]
    filename = f"{label} {key}.md"
    md = render(title, body, local)
    (dest / filename).write_bytes(md.encode("utf-8"))
    (dest / "source.txt").write_bytes(raw.encode("utf-8"))
    record = {
        "id": key, **page, **info, "folder": day, "file": filename,
        "source_sha256": digest(raw.encode()), "markdown_sha256": digest(md.encode()),
        "code_blocks": len(code_blocks(body)), "attachments": assets,
        "empty_files": body.count("<file />"), "aliases": body.count("<unknown "),
        "linked_pages": body.count("<page url="),
    }
    old = list((BASE / "data" / "raw").rglob(f"*{key}.md"))
    if len(old) > 1:
        raise ValueError("동일한 원본 ID가 중복됐습니다.")
    if old:
        record["comparison"] = compare_original(old[0], md, assets)
    return record


def verify(folder, pages):
    records = read(folder / "manifest.json")["pages"]
    if len(records) != len(pages) or {r["id"] for r in records} != set(pages):
        raise ValueError("저장된 페이지와 현재 승인 목록이 다릅니다.")
    for row in records:
        dest = folder / row["folder"]
        raw = (dest / "source.txt").read_bytes()
        md = (dest / row["file"]).read_bytes()
        if digest(raw) != row["source_sha256"] or digest(md) != row["markdown_sha256"]:
            raise ValueError("원본 또는 Markdown이 변경되었습니다.")
        blocks = code_blocks(md.decode())
        if blocks != code_blocks(raw.decode()) or len(blocks) != row["code_blocks"]:
            raise ValueError("코드 블록이 일치하지 않습니다.")
        for item in row["attachments"]:
            name = item["name"]
            data = (dest / name).read_bytes()
            if digest(data) != item["sha256"] or f"]({name})" not in md.decode():
                raise ValueError("첨부파일 또는 링크가 일치하지 않습니다.")
    print(f"검증 완료 | 문서 {len(records)}개 | 코드 블록 {sum(r['code_blocks'] for r in records)}개"
          f" | 첨부파일 {sum(len(r['attachments']) for r in records)}개")
    print(f"기존 원본 대조 {sum('comparison' in r for r in records)}개"
          f" | 빈 파일 블록 {sum(r['empty_files'] for r in records)}개"
          f" | 별칭 등 미지원 블록 {sum(r['aliases'] for r in records)}개")


def collect(pages, source, provider):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    tmp = SNAPSHOTS / (".pending-" + stamp)
    tmp.mkdir(parents=True)
    rows = []
    for key, body, blobs, info in source:
        rows.append(save_page(tmp, key, pages[key], body, blobs, info))
    write(tmp / "manifest.json", {"created_utc": stamp, "provider": provider, "pages": rows})
    verify(tmp, pages)
    tmp.rename(SNAPSHOTS / stamp)
    print(f"저장 완료 | data/Object Store/{stamp}")


def main():
    parser = argparse.ArgumentParser(description="승인된 Notion 필기 수집 및 검증")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true", help="최근 저장본만 검증")
    mode.add_argument("--connector", type=Path, help="비공개 Notion 수집 자료 폴더")
    mode.add_argument("--api", action="store_true", help="승인된 페이지를 API로 새로 수집")
    args = parser.parse_args()
    pages = scope()
    if args.verify:
        folders = snapshots()
        if not folders:
            raise ValueError("검증할 저장본이 없습니다.")
        verify(folders[-1], pages)
    elif args.connector:
        collect(pages, from_connector(args.connector, pages), "Notion connector")
    else:
        from task.step_15_01_03_collect.notion_api import live_pages
        collect(pages, live_pages(), "Notion REST API")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        raise SystemExit(f"수집 또는 검증 중단 | {exc}") from None
