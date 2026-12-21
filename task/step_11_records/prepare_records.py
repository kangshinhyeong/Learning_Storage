"""STEP 11. 필기 원문과 검색용 텍스트, 출처 정보를 구분한다. API 호출은 없다."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

folder = Path(__file__).resolve().parents[2] / "data" / "processed"
chunks = json.loads((folder / "chunks.json").read_text(encoding="utf-8"))


def classify(chunk):
    """현재 세 날짜의 명시적인 필기 표시를 이용한다. 실제 실행 여부는 추정하지 않는다."""
    text = chunk["text"].strip()
    if "강의 설명에서 skip" in text:
        return "보류", "강의에서 건너뜀"
    if "언급만" in text:
        return "보류", "언급만"
    if ".ipynb" in text and "와 함께 진행" in text and len(text.splitlines()) == 1:
        return "보류", "실습 파일 안내"
    if "개인 정리" in chunk["subtitle"]:
        return "보충", "개인 정리"
    return "기본", "필기 본문"


def make_record(chunk):
    source = chunk["source"]
    section = chunk["section"]
    subtitle = chunk["subtitle"]
    part = chunk["part"]
    group, reason = classify(chunk)

    # 파일명 끝의 Notion 페이지 ID가 있으면 출처 링크로도 사용한다.
    match = re.search(r"([a-fA-F0-9]{32})$", Path(source).stem)
    page_id = match.group(1) if match else ""
    key = [page_id or source, section, subtitle, part]
    record_id = hashlib.sha256(json.dumps(key).encode("utf-8")).hexdigest()

    # 짧은 본문도 어떤 단원에 속하는지 알 수 있게 제목을 붙인다.
    # 코드의 공백, 들여쓰기, 기호는 원본 그대로 유지한다.
    heading = " > ".join(t.replace("**", "") for t in [section, subtitle] if t)
    return {
        "id": record_id,
        "embedding_text": heading + "\n\n" + chunk["text"],
        "metadata": {
            "date": chunk["date"],
            "source": source,
            "notion_url": "https://www.notion.so/" + page_id if page_id else "",
            "section": section,
            "subtitle": subtitle,
            "part": part,
            "has_code": chunk["has_code"],
            "group": group,
            "reason": reason
        }
    }


records = [make_record(chunk) for chunk in chunks]
if len({r["id"] for r in records}) != len(records):
    raise ValueError("중복 ID가 있습니다. 파일과 단원 제목을 확인하세요.")

# 보류 자료도 지우지 않고 남긴다. 다음 단계에서는 기본 자료부터 선택한다.
output = folder / "records.json"
output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

counts = Counter(r["metadata"]["group"] for r in records)
print(f"전체 {len(records)}개 | 기본 {counts['기본']}개 | 보충 {counts['보충']}개 | 보류 {counts['보류']}개")
print(f"저장 완료 | {output.name}")
