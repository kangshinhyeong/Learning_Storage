"""동일한 비공개 문항과 대조한 근거로 두 검색 범위를 비교한다."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_14_15_search.evaluate_search import DATA, FOLDER, MODES, compare
from task.step_14_15_search.search_notes import NoteSearch


def remap(cases, targets, engine):
    for item in targets.values():
        text = engine.documents.get(item["id"])
        if not text or sha256(text.encode()).hexdigest() != item["sha256"]:
            raise ValueError("평가 대상의 본문이 바뀌었습니다. 비공개 근거 대응표를 확인하세요.")
    return [{**case, **{
        field: [[targets[k]["id"] for k in group] for group in case[field]]
        for field in ("groups", "code_groups")
    }} for case in cases]


def table(cases, old, new, field, modes):
    selected = [i for i, c in enumerate(cases) if field == "rank" or c["code_groups"]]
    lines = ["| 문항 | " + " | ".join(modes) + " |", "| --- |" + " --- |" * len(modes)]
    for i in selected:
        ranks = []
        for mode in modes:
            a, b = (rows[i][mode][field] for rows in (old, new))
            ranks.append(f"{a or '–'} → {b or '–'}")
        lines.append(f"| {i+1} | " + " | ".join(ranks) + " |")
    hits = []
    for mode in modes:
        a, b = (sum(0 < (rows[i][mode][field] or 0) <= 3 for i in selected) for rows in (old, new))
        hits.append(f"{a}/{len(selected)} → {b}/{len(selected)}")
    lines.append("| 상위 3건 | " + " | ".join(hits) + " |")
    return lines


def main():
    fixture = json.loads((FOLDER / "step14_1.json").read_text(encoding="utf-8"))
    targets = json.loads((FOLDER / "notion_targets.json").read_text(encoding="utf-8"))
    original = (DATA / "processed" / "records.json").read_bytes()
    if sha256(original).hexdigest() != fixture["records_sha256"]:
        raise ValueError("이전 평가 자료가 변경됐습니다.")
    legacy, current = NoteSearch(legacy=True), NoteSearch(independent=False)
    if legacy.documents != {r["id"]: r["embedding_text"] for r in json.loads(original)
                            if r["metadata"]["group"] == "기본"}:
        raise ValueError("기존 DB의 검색 본문이 다릅니다.")
    report = ["# 검색 범위 비교", "", f"Markdown {legacy.count}건 → Notion {current.count}건",
              "", "각 숫자는 필요한 근거를 모두 확보한 순위입니다. 대시는 해당 근거가 검색되지 않은 경우입니다.",
              "추가 필기에서 찾은 다른 답은 채점하지 않습니다. 검색 범위와 정제 방식이 함께 바뀌었습니다."]
    details = {"snapshot": current.catalog["snapshot"]}
    for numbered, label in [(True, "기존 질문 그대로"), (False, "질문 번호 제외")]:
        cases = fixture["cases"]
        if not numbered:
            cases = [{**c, "question": re.sub(r"^\s*\d+\.\s*", "", c["question"])} for c in cases]
        before = compare(legacy, cases, check_baseline=numbered)
        after = compare(current, remap(cases, targets, current), check_baseline=False)
        details[label] = {"legacy": before, "notion": after}
        report.extend(["", "## " + label, "", "### 필기 근거", ""])
        report.extend(table(cases, before, after, "rank", MODES[:3]))
        report.extend(["", "### 구현 코드", ""])
        report.extend(table(cases, before, after, "code_rank", MODES))
    report.extend(["", "## 문항", ""] + [c["question"] for c in fixture["cases"]])
    (FOLDER / "notion_comparison.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    (FOLDER / "notion_comparison.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(line for line in report if line.startswith(("##", "|"))))


if __name__ == "__main__":
    main()
