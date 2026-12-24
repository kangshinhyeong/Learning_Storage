"""STEP 15-4. 검증한 로컬 Notion 저장본으로 검색 후보를 만든다."""
from collections import Counter
import json
import re

from tokenizers import Tokenizer

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_15_01_03_collect.collect_notion import BASE, snapshots, read, scope, verify, write
from task.step_15_01_03_collect.notion_markdown import code_blocks, digest

OUTPUT = BASE / "data" / "processed_notion"
TOKENIZER = BASE / "storage" / "e5" / "onnx" / "tokenizer.json"
FENCE = chr(96) * 3
GROUPS = ("기본", "보충", "보류")
ADMIN = {
    "수업 진행", "일정 진행", "오늘의 Agenda", "오늘의 아젠다", "향후 강의 계획",
    "오늘의 공지 사항", "공지 및 취업지원 관련 이야기", "내일 배울 것",
    "다음 주 월요일에 학습할 것",
}
TAG = re.compile(
    r"</?(?:aside|p|ul|ol|li|blockquote|quote|u|colgroup|col|table|tr|td|br|"
    r"table-of-contents|file|unknown|h4)(?:\s[^>]*)?/?>"
)
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
GIT_NAME = re.compile(r"(?im)^([^\n]*?git\s+config\b[^\n]*?\buser\.name[ \t]+)[^\n]+")


def mask(text):
    return GIT_NAME.sub(r"\1[NAME]", EMAIL.sub("[EMAIL]", text))


def clean_line(line):
    """코드 외부의 표시용 태그만 정리하고 모델의 특수 토큰은 유지한다."""
    line = IMAGE.sub("", line)
    line = re.sub(r"<page\b.*?</page>", "", line)
    line = re.sub(r"\[([^\]]*)\]\(https://(?:[\w-]+\.)?notion\.(?:so|com)/[^)]*\)", r"\1", line)
    line = re.sub(r"https://(?:[\w-]+\.)?notion\.(?:so|com)/[^\s)>]+", "", line)
    line = re.sub(r"</td>\s*<td[^>]*>", " | ", line)
    line = re.sub(r"<br\s*/?>", " ", line)
    line = TAG.sub("", line)
    line = re.sub(r"\\([_*\[\]~])", r"\1", line).strip()
    if line in {"---", "***", "___", "💡", "⏰", "❗", "📒", "⚠️", ">", "-", "•"}:
        return ""
    return line


def parse(body):
    """대단원과 소단원별로 행 번호를 붙인다. 코드 내부는 제목으로 해석하지 않는다."""
    lines = body.splitlines()
    sections, excluded = [], []
    title, sub = "강의 개요", ""
    current = admin = None
    h4 = False
    i = 0
    while i < len(lines):
        start = i + 1
        raw = lines[i].strip()
        i += 1
        if raw.startswith(FENCE):
            while i < len(lines) and not lines[i].strip().startswith(FENCE):
                i += 1
            if i == len(lines):
                raise ValueError(f"닫히지 않은 코드 블록 {start}행")
            i += 1
            text = "\n".join(lines[start - 1:i])
            code = True
        else:
            if raw == "<aside>":
                admin = None
                current = None
                continue
            if raw.startswith("<page ") and "</page>" not in raw and not raw.endswith("/>"):
                while i < len(lines) and "</page>" not in lines[i]:
                    i += 1
                if i == len(lines):
                    raise ValueError(f"닫히지 않은 하위 페이지 {start}행")
                i += 1
                continue
            if raw == "<h4>":
                h4 = True
                continue
            if raw == "<tr>":
                # 행 전체를 한 단위로 묶어 열 이름과 값이 섞이지 않도록 한다.
                while i < len(lines) and lines[i].strip() != "</tr>":
                    i += 1
                if i == len(lines):
                    raise ValueError(f"닫히지 않은 표 행 {start}행")
                i += 1
                cells = re.findall(r"<td\b[^>]*>(.*?)</td>", "\n".join(lines[start - 1:i]), re.S)
                if not cells:
                    raise ValueError(f"표의 셀 확인 필요 {start}행")
                values = [" ".join(filter(None, map(clean_line, cell.splitlines()))) for cell in cells]
                text = " | ".join(values) if any(values) else ""
            else:
                text = clean_line(raw)
            if not text or start == 1 and text.startswith("# "):
                continue
            label = text.replace("**", "").strip()
            if label in ADMIN or label.startswith("내일은 "):
                admin = {"label": label, "start_line": start, "end_line": i}
                excluded.append(admin)
                current = None
                continue
            if label in {"지난 강의 복습", "오늘의 강의", "오늘 중요한 세팅"}:
                title, sub = label, ""
                current = admin = None
                continue
            heading = re.match(r"^(#{1,4})(?:\s+|$)(.*)", label)
            if heading or h4:
                depth, name = (len(heading[1]), heading[2].strip()) if heading else (4, label)
                current = admin = None
                h4 = False
                if depth == 4:
                    sub = name
                else:
                    title, sub = name, ""
                continue
            if admin:
                admin["end_line"] = i
                continue
            if re.match(r"^- (?:핵심 개념\s*:\s*$|교재\s*/\s*주제\s*:)", label):
                continue
            code = False

        if current is None:
            current = {"section": title, "subtitle": sub, "units": []}
            sections.append(current)
        current["units"].append({"start_line": start, "end_line": i, "code": code, "text": text})
    return sections, excluded


def block_kind(text):
    """울타리 안의 형식만 판별한다. 실제 실행 여부는 알 수 없다."""
    blocks = code_blocks(text)
    if not blocks:
        return "본문"
    block = blocks[0].strip()
    if re.match(r"^---\s*\n\s*name:", block):
        return "설정"
    if re.search(r"(?m)^\s*(?:from \w+.* import |import \w|(?:async )?def \w|class \w|"
                 r"for \w+ in |if .+:|@[\w.]+|[a-zA-Z_][\w.]*(?:,\s*\w+)*\s*=\s*[^=]|"
                 r"[a-zA-Z_][\w.]*\s*[\[(]|[!%>]?\s*(?:python|pip|git)\s)", block):
        return "코드·명령"
    return "기타 블록"


def classify(section, text, extra):
    heading = section["section"] + " " + section["subtitle"]
    content = heading + "\n" + text
    for term in ("미학습", "강의 설명에서 skip", "언급만", "별도 강의 진행하지 않음"):
        if term in content:
            return "보류", term
    if ".ipynb" in text and "함께 진행" in text and "\n" not in text:
        return "보류", "실습 파일 안내"
    if len(text.splitlines()) == 1 and "교육 공지" in text:
        return "보류", "프로젝트 공지 안내"
    if "\n" not in text:
        if re.fullmatch(r"~~.+~~", text):
            return "보류", "취소선만 있는 본문"
        if re.search(r"교재\s*(?:기반|[:\d]|.*넘어감)|^- 핵심 개념\s*:", text):
            return "보류", "교재·복습 안내"
        if re.fullmatch(r"(?:.*진행\.?|.*정리 타임|.*부터는 내일|- .{1,12}(?:파일|제출))", text):
            return "보류", "진행 안내"
    if not re.search(r"\w", text):
        return "보류", "표시 기호만 있음"
    for term in ("개인 정리", "개인적으로 정리한", "부분학습", "보충학습"):
        if term in content:
            return "보충", term
    if extra:
        return "보충", extra
    return "기본", "필기 본문"


def pack(units, heading, tokenizer):
    """설명 뒤의 코드를 묶고 한 조각에 코드 블록을 두 개 이상 넣지 않는다."""
    def size(text):
        return len(tokenizer.encode("passage: " + heading + "\n\n" + text, truncation=None).ids)

    batch = []
    for unit in units:
        if batch and size("\n".join(u["text"] for u in batch + [unit])) > 512:
            # 코드 직전의 설명 한 줄은 가능한 경우 코드와 같이 둔다.
            cut = len(batch)
            if unit["code"] and len(batch[-1]["text"]) <= 160:
                cut -= 1
            if cut:
                yield batch[:cut]
                batch = batch[cut:]
        batch.append(unit)
        if unit["code"]:
            yield batch
            batch = []
    if batch:
        yield batch


def process(snapshot, page, tokenizer):
    path = snapshot / page["folder"] / page["file"]
    raw = path.read_text(encoding="utf-8")
    body = mask(raw)
    sections, excluded = parse(body)
    dates = page["dates"]
    extra = "주제 노트" if not dates else ""
    if "병결" in body and "확인하지 못함" in body:
        extra = "수업 내용 미확인"
    source = path.relative_to(BASE).as_posix()
    common = {
        "page_id": page["id"], "source": source, "markdown_sha256": page["markdown_sha256"],
        "date": dates[0] if dates else "", "date_end": dates[-1] if dates else "",
    }
    assets = [{"line": n, "name": m[1]} for n, line in enumerate(body.splitlines(), 1)
              for m in IMAGE.finditer(line)]
    if {a["name"] for a in assets} != {a["name"] for a in page["attachments"]}:
        raise ValueError("첨부파일 대조 실패")
    doc = {
        **common, "title": page["title"], "dates": dates, "sections": sections,
        "excluded": excluded, "images": assets, "previous": "comparison" in page,
        "masked_lines": [n for n, (a, b) in enumerate(zip(raw.splitlines(), body.splitlines()), 1)
                         if a != b],
        "references": {k: page[k] for k in ("empty_files", "aliases", "linked_pages")},
    }
    parts = Counter()
    chunks, records = [], []
    for section in sections:
        title, sub = section["section"], section["subtitle"]
        heading = " > ".join(t for t in (title, sub) if t)
        for batch in pack(section["units"], heading, tokenizer):
            parts[title, sub] += 1
            part = parts[title, sub]
            key = digest(json.dumps([page["id"], title, sub, part]).encode())
            text = "\n".join(unit["text"] for unit in batch)
            embedding = heading + "\n\n" + text
            kind = block_kind(text)
            group, reason = classify(section, text, extra)
            meta = {
                **common, "section": title, "subtitle": sub, "part": part,
                "start_line": batch[0]["start_line"], "end_line": batch[-1]["end_line"],
                "has_code": kind == "코드·명령", "block_kind": kind, "group": group, "reason": reason,
                "notion_url": "https://www.notion.so/" + page["id"],
                "tokens": len(tokenizer.encode("passage: " + embedding, truncation=None).ids),
            }
            chunks.append({"id": key, **meta, "text": text})
            records.append({"id": key, "embedding_text": embedding, "metadata": meta})
    if [block for c in chunks for block in code_blocks(c["text"])] != code_blocks(body):
        raise ValueError("코드가 변경되거나 누락되었습니다.")
    return doc, chunks, records


def check(documents, chunks, records):
    if len(records) != len({r["id"] for r in records}) or not records:
        raise ValueError("레코드가 비어 있거나 ID가 중복되었습니다.")
    if len({d["page_id"] for d in documents}) != len(documents):
        raise ValueError("페이지 ID 중복")
    for doc in documents:
        raw = (BASE / doc["source"]).read_bytes()
        if digest(raw) != doc["markdown_sha256"]:
            raise ValueError("원본 변경 감지")
        body = mask(raw.decode())
        lines = body.splitlines()
        page = [c for c in chunks if c["page_id"] == doc["page_id"]]
        units = [u for section in doc["sections"] for u in section["units"]]
        if "\n".join(u["text"] for u in units) != "\n".join(c["text"] for c in page):
            raise ValueError("청크 분할 중 본문이 변경되었습니다.")
        previous = 0
        for c in page:
            start, end = c["start_line"], c["end_line"]
            if not previous < start <= end <= len(lines):
                raise ValueError("원문 줄 범위 오류")
            if code_blocks(c["text"]) != code_blocks("\n".join(lines[start - 1:end])):
                raise ValueError("코드 출처 오류")
            previous = end
        if sum(len(code_blocks(c["text"])) for c in page) != len(code_blocks(body)):
            raise ValueError("코드 누락")
    for chunk, record in zip(chunks, records, strict=True):
        meta = record["metadata"]
        text = record["embedding_text"]
        heading = " > ".join(t for t in (meta["section"], meta["subtitle"]) if t)
        if (text != heading + "\n\n" + chunk["text"] or record["id"] != chunk["id"]
                or any(chunk[k] != v for k, v in meta.items()) or EMAIL.search(text)
                or not chunk["text"].strip() or meta["group"] not in GROUPS):
            raise ValueError("검색 후보 검증 실패")


def report(docs, chunks, pages):
    groups = Counter(c["group"] for c in chunks)
    kinds = Counter(c["block_kind"] for c in chunks)
    old = sum(d["previous"] for d in docs)
    total = len(docs)
    lines = [
        "# STEP 15-4 정제 결과", "",
        f"원본 {total}개 중 {sum(bool(d['sections']) for d in docs)}개에 본문이 있습니다. "
        f"기존 {old}개와 신규 {total - old}개를 페이지 ID별로 한 번씩 처리했습니다.",
        f"검색 후보 {len(chunks)}건 중 기본 {groups['기본']}건, 보충 {groups['보충']}건, "
        f"보류 {groups['보류']}건입니다. 현재 검색 DB는 그대로입니다.", "",
        f"- 울타리 블록 {sum(p['code_blocks'] for p in pages)}개를 원문 순서대로 대조했습니다. "
        f"코드·명령 추정 {kinds['코드·명령']}개, 설정 {kinds['설정']}개, "
        f"나머지 {kinds['기타 블록']}개입니다. 실행 여부는 판단하지 않습니다.",
        f"- 이미지 참조 {sum(len(d['images']) for d in docs)}개는 문서에 남겼습니다. "
        "이미지 내용은 검색 본문에 포함하지 않았습니다.",
        f"- 일정·공지 등 {sum(len(d['excluded']) for d in docs)}구간을 분리했습니다. "
        f"이메일과 Git 이름이 포함된 {sum(len(d['masked_lines']) for d in docs)}줄을 가렸습니다.",
        f"- 빈 파일 {sum(p['empty_files'] for p in pages)}개, 별칭 등 {sum(p['aliases'] for p in pages)}개, "
        f"하위 페이지 {sum(p['linked_pages'] for p in pages)}개는 따라가지 않았습니다.",
        f"- 512토큰 초과 {sum(c['tokens'] > 512 for c in chunks)}건은 자르지 않았습니다. "
        "임베딩 단계에서 분할 처리가 필요합니다.", "",
        "## 문서별 대조", "",
        "| 날짜 또는 주제 | 기본 | 보충 | 보류 | 울타리 블록 | 이미지 | 비고 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for d, p in zip(docs, pages, strict=True):
        label = " ~ ".join(d["dates"]) or d["title"]
        counts = Counter(c["group"] for c in chunks if c["page_id"] == d["page_id"])
        note = ""
        if not counts:
            note = "학습 본문 없음"
        elif not counts["기본"]:
            note = "기본 검색 대상 없음"
        if d["previous"]:
            info = p["comparison"]
            note = (f"기존 코드 {info['matching_code']}/{info['old_code']} 일치, "
                    f"기존 이미지 {info['matching_images']}/{info['old_images']} 일치")
        lines.append(f"| {label} | {counts['기본']} | {counts['보충']} | {counts['보류']} | "
                     f"{p['code_blocks']} | {len(d['images'])} | {note} |")
    lines.extend(["", "## 보충·보류 사유", ""])
    reasons = Counter((c["group"], c["reason"]) for c in chunks if c["group"] != "기본")
    for (group, reason), count in sorted(reasons.items()):
        lines.append(f"- {group} · {reason} {count}건")
    return "\n".join(lines) + "\n"


def clean(snapshot, pages=None):
    """지정한 저장본만 정제한다. 새 페이지를 추가할 때는 확정 전 목록을 받는다."""
    verify(snapshot, pages or scope())
    pages = read(snapshot / "manifest.json")["pages"]
    tokenizer = Tokenizer.from_file(str(TOKENIZER)).compile()
    docs, chunks, records = [], [], []
    for page in pages:
        doc, parts, candidates = process(snapshot, page, tokenizer)
        docs.append(doc)
        chunks.extend(parts)
        records.extend(candidates)
    check(docs, chunks, records)
    summary = report(docs, chunks, pages)
    out = OUTPUT / snapshot.name
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / f"{name}.json" for name in ("documents", "chunks", "records")]
    for path, data in zip(paths, (docs, chunks, records), strict=True):
        write(path, data)
    check(*(read(path) for path in paths))
    (out / "report.md").write_text(summary, encoding="utf-8")
    return out, summary


def main():
    folders = snapshots()
    if not folders:
        raise FileNotFoundError("STEP 15-3 저장본이 필요합니다.")
    out, summary = clean(folders[-1])
    print(summary)
    print("저장 및 재검증 완료 |", out.relative_to(BASE))


if __name__ == "__main__":
    main()
