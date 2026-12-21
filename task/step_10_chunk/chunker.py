"""STEP 10. loader.py가 만든 documents.json을 검색 단위로 나눈다."""
import json
from pathlib import Path

folder = Path(__file__).resolve().parents[2] / "data" / "processed"
documents = json.loads((folder / "documents.json").read_text(encoding="utf-8"))
chunks = []


def split_body(lines):
    """코드 블록을 자르지 않고, 코드 바로 앞의 설명을 함께 묶는다."""
    fences = [i for i, line in enumerate(lines) if line.strip().startswith("```")]
    if len(fences) % 2:
        raise ValueError("닫히지 않은 코드 블록이 있습니다.")

    # 소단원의 첫 줄부터 시작한다. 코드가 없으면 전체가 한 묶음이다.
    starts = [0]
    previous_end = 0
    for opening, closing in zip(fences[::2], fences[1::2]):
        # 필기에서 다음 실습의 설명이 시작되는 목록 항목을 찾는다.
        candidates = []
        for i in range(previous_end, opening):
            line = lines[i].lstrip()
            if line.startswith(("- ", "1. ")):
                indent = len(lines[i]) - len(line)
                candidates.append((indent, i))

        if candidates:
            # 가장 바깥쪽 목록 중 코드에 가장 가까운 항목을 선택
            depth = min(indent for indent, i in candidates)
            label = max(i for indent, i in candidates if indent == depth)
            # 앞부분에 긴 개념 설명이 있다면 별도로 보관
            if previous_end or len("\n".join(lines[:label])) > 700:
                starts.append(label)
        previous_end = closing + 1

    starts.append(len(lines))
    for start, end in zip(starts, starts[1:]):
        text = "\n".join(lines[start:end]).strip("\n")
        if text.strip():
            yield text


def add_body(doc, section, subtitle, lines):
    for part, text in enumerate(split_body(lines), start=1):
        chunks.append({
            "date": doc["date"],
            "source": doc["source"],
            "section": section,
            "subtitle": subtitle,
            "part": part,
            "text": text,
            "has_code": any(s.strip().startswith("```") for s in text.splitlines())
        })


for doc in documents:
    before = len(chunks)

    # 이 세 필기의 수업 일정 뒤에는 복습 및 교재 정보가 있다.
    intro = doc["intro"]
    if "---" in intro:
        intro = intro[intro.index("---") + 1:]
    add_body(doc, "수업 도입", "복습 및 교재", intro)

    for section in doc["sections"]:
        title = section["title"]
        add_body(doc, title, "", section["body"])
        for sub in section["subtitles"]:
            add_body(doc, title, sub["title"], sub["body"])

    # 공지는 documents.json에만 남기고 공지 뒤의 추가 실습은 포함한다.
    add_body(doc, "추가 학습", "", doc["extras"])
    print(f"{doc['date']} | 청크 {len(chunks) - before}개")

output = folder / "chunks.json"
output.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"저장 완료 | 전체 {len(chunks)}개 | 코드 포함 {sum(c['has_code'] for c in chunks)}개")
