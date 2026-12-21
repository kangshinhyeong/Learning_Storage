"""로컬 평가 문항의 근거 ID로 검색 방식을 비교한다. 결과는 PC에만 남긴다."""
import json
from hashlib import sha256
from pathlib import Path

import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_14_15_search.search_notes import NoteSearch

DATA = Path(__file__).resolve().parents[2] / "data"
FOLDER = DATA / "evaluation"
MODES = ("vector", "bm25", "hybrid", "practice")


def coverage_rank(ids, groups):
    """각 그룹에서 하나 이상을 찾는 데 필요한 최소 결과 수를 구한다."""
    ranks = {key: i for i, key in enumerate(ids, 1)}
    required = []
    for group in groups:
        found = [ranks[key] for key in group if key in ranks]
        if not found:
            return None
        required.append(min(found))
    return max(required, default=None)


def compare(engine, cases, *, check_baseline=True):
    rows = []
    for case in cases:
        row = {}
        for mode in MODES:
            hits = engine.search(case["question"], top_k=engine.count, mode=mode)
            ids = [hit["id"] for hit in hits]
            if check_baseline and mode == "vector" and ids[:3] != case["baseline_top3"]:
                raise ValueError("기존 벡터 순위가 달라졌습니다. 평가 기준을 확인하세요.")
            row[mode] = {
                "rank": coverage_rank(ids, case["groups"]),
                "code_rank": coverage_rank(ids, case["code_groups"]),
                "top3": ids[:3],
                "scores": [h["score"] for h in hits[:3]],
            }
        rows.append(row)
    return rows


def main():
    path = FOLDER / "step14_1.json"
    if not path.is_file():
        raise SystemExit("이 PC에 비공개 평가 문항과 근거 ID가 없습니다.")
    fixture = json.loads(path.read_text(encoding="utf-8"))
    records = (DATA / "processed" / "records.json").read_bytes()
    if sha256(records).hexdigest() != fixture["records_sha256"]:
        raise SystemExit("기준 필기가 변경됐습니다. 평가용 근거 ID를 다시 확인하세요.")

    cases = fixture["cases"]
    engine = NoteSearch(legacy=True)
    expected = {r["id"]: r["embedding_text"] for r in json.loads(records)
                if r["metadata"]["group"] == "기본"}
    if engine.documents != expected:
        raise SystemExit("현재 DB와 기준 필기가 일치하지 않습니다.")
    rows = compare(engine, cases)
    for title, field, modes in [("근거", "rank", MODES[:3]), ("실습 코드", "code_rank", MODES)]:
        selected = [i for i, case in enumerate(cases) if field == "rank" or case["code_groups"]]
        print(title, *modes, sep="\t")
        for i in selected:
            print(i + 1, *(rows[i][m][field] or "-" for m in modes), sep="\t")
        totals = [sum(0 < (rows[i][m][field] or 0) <= 3 for i in selected) for m in modes]
        print("상위 3건", *(f"{n}/{len(selected)}" for n in totals), sep="\t")

    report = FOLDER / "step14_1_results.json"
    report.write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
