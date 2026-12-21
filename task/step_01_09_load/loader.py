import json
from pathlib import Path

base_dir = Path(__file__).resolve().parents[2]
raw_dir = base_dir / "data" / "raw"
md_files = sorted(raw_dir.rglob("*.md"))
if not md_files:
    raise FileNotFoundError(f"Markdown 파일이 없습니다. {raw_dir}")

documents = []

for md_file in md_files:
    lines = md_file.read_text(encoding="utf-8").splitlines()
    sections = []
    intro, notices, extras = [], [], []
    current_body = intro
    in_code = False
    code_count = 0

    for i, line in enumerate(lines):
        # 코드 블록은 시작과 끝 표시까지 보존
        if line.strip().startswith("```"):
            in_code = not in_code
            if in_code:
                code_count += 1
            current_body.append(line)
            continue

        if in_code:
            current_body.append(line)
            continue

        # 공지와 추가 실습은 마지막 소단원에서 분리
        if line == "<aside>":
            labels = []
            for j in range(i + 1, len(lines)):
                if lines[j] == "</aside>":
                    break
                labels.append(lines[j].strip().strip("*"))

            if "오늘의 공지 사항" in labels or "공지 및 취업지원 관련 이야기" in labels:
                current_body = notices
            elif "오늘 중요한 세팅" in labels:
                current_body = extras

        # 제목을 만나면 본문을 담을 새 리스트로 전환
        if line.startswith("### "):
            current_body = []
            sections.append({
                "title": line[4:].strip(),
                "body": current_body,
                "subtitles": []
            })
        elif line.startswith("#### ") and sections:
            current_body = []
            sections[-1]["subtitles"].append({
                "title": line[5:].strip(),
                "body": current_body
            })
        else:
            current_body.append(line)

    documents.append({
        "date": md_file.parent.name,
        "source": md_file.relative_to(base_dir).as_posix(),
        "intro": intro,
        "sections": sections,
        "notices": notices,
        "extras": extras
    })

    sub_count = sum(len(s["subtitles"]) for s in sections)
    print(f"{md_file.parent.name} | 대단원 {len(sections)}개 | 소단원 {sub_count}개 | 코드 블록 {code_count}개")

# 모든 날짜를 처리한 뒤 한 번만 저장
output_dir = base_dir / "data" / "processed"
output_dir.mkdir(parents=True, exist_ok=True)
json_path = output_dir / "documents.json"

with json_path.open("w", encoding="utf-8") as f:
    json.dump(documents, f, ensure_ascii=False, indent=2)

# 저장한 내용을 다시 읽어 메모리의 데이터와 비교
with json_path.open("r", encoding="utf-8") as f:
    saved = json.load(f)

if saved != documents:
    raise ValueError("저장 전후 데이터가 다릅니다.")

print(f"저장 및 검증 완료 | {len(saved)}개 문서 | {json_path.name}")
