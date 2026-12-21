"""STEP 15-10. 동일한 필기 순위에서 단원 기반 코드 선택과 독립 검색을 비교한다."""
from datetime import datetime
import json
from pathlib import Path
import sys
from statistics import median
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import LocalE5
from task.step_14_15_search.compare_search import remap
from task.step_14_15_search.evaluate_search import FOLDER, coverage_rank
from task.step_14_15_search.search_notes import NoteSearch
from task.step_15_09_rerank.benchmark import REPEATS, load, summarize
from task.step_15_09_rerank.kure import POOL
from task.step_15_10_practice.practice import CODE_POOL

MODES = ("section", "independent")


def measure(engine, question, mode):
    engine.independent = mode == "independent"
    start = perf_counter()
    context = engine.build_context(question)
    elapsed = (perf_counter() - start) * 1000
    notes, code = context["hybrid_ids"], context["practice_ids"]
    if list(context["evidence"]) != list(dict.fromkeys(notes + code)):
        raise ValueError("통합 근거의 중복 또는 누락")
    if len(code) > 3 or len(set(code)) != len(code):
        raise ValueError("실습 코드 개수 오류")
    for key in code:
        item = context["evidence"][key]
        if not item["has_code"] or item["body"] != engine.documents[key].partition("\n\n")[2]:
            raise ValueError("코드가 없는 자료 또는 원문 불일치")
    return notes, code, elapsed


def run(engine, cases, previous):
    rows = [{"question": c["question"], **{m: {"ms": []} for m in MODES}} for c in cases]
    for iteration in range(REPEATS):
        for i, case in enumerate(cases):
            order = MODES if (i + iteration) % 2 == 0 else MODES[::-1]
            for mode in order:
                notes, code, elapsed = measure(engine, case["question"], mode)
                ref = previous["rows"][i]
                if ref["question"] != case["question"] or notes != ref["kure"]["notes"]:
                    raise RuntimeError(f"{i+1}번의 질문 또는 필기 기준 순위가 바뀌었습니다.")
                if mode == "section" and code != ref["kure"]["code"]:
                    raise RuntimeError(f"{i+1}번의 기존 실습 순위가 바뀌었습니다.")
                item = rows[i][mode]
                if item.setdefault("notes", notes) != notes or item.setdefault("code", code) != code:
                    raise RuntimeError("반복 측정 간 결과가 달라졌습니다.")
                item["ms"].append(elapsed)
                item["notes_hit"] = coverage_rank(notes, case["groups"]) is not None
                groups = case["code_groups"]
                item["code_rank"] = coverage_rank(code, groups) if groups else None
                item["code_hit"] = item["code_rank"] is not None if groups else None
            print(f"{iteration+1}회 {i+1}번", *(round(rows[i][m]["ms"][-1]) for m in MODES), flush=True)
    return rows


def report(data):
    a, b = [data["summary"][m] for m in MODES]
    rows = data["rows"]
    count = sum(row["section"]["code_hit"] is not None for row in rows)
    lines = [
        "# STEP 15-10 · 실습 코드 검색 비교", "",
        f"필기 {data['total']}건 · 코드 후보 {data['codes']}건 · {data['model']['device']}",
        "", "모든 문항에 KURE를 사용했습니다. 필기 후보는 두 방식 모두 상위 "
        f"{POOL}건이고 새 방식에서는 코드 후보 {CODE_POOL}건을 별도 재정렬했습니다.",
        "", "| 항목 | 상위 필기 단원에서 선택 | 코드 독립 검색 |", "| --- | ---: | ---: |",
        f"| 필기 상위 3건 충족 | {a['notes']}/{len(rows)} | {b['notes']}/{len(rows)} |",
        f"| 실습 상위 3건 충족 | {a['code']}/{count} | {b['code']}/{count} |",
    ]
    for field, title in (("mean", "평균"), ("median", "중앙값"), ("p95", "95백분위")):
        lines.append(f"| {title} | {a[field]:.1f} ms | {b[field]:.1f} ms |")
    lines.extend([
        "", "## 문항별 결과", "",
        "필기 순위는 두 방식이 같습니다. 실습 순위는 필요한 코드 근거를 모두 찾은 시점입니다. "
        "‘미충족’은 상위 3건 안에서 찾지 못한 경우이고 ‘–’는 실습 채점 대상이 아닌 문항입니다.",
        "", "| 번호 | 필기 충족 | 실습 순위 전 → 후 | 코드 반환 수 전 → 후 | 검색 시간 중앙값 전 → 후(ms) |",
        "| ---: | :---: | :---: | :---: | ---: |",
    ])
    for i, row in enumerate(rows, 1):
        note = "O" if row["section"]["notes_hit"] else "X"
        rank = "–" if row["section"]["code_hit"] is None else " → ".join(
            str(row[m]["code_rank"] or "미충족") for m in MODES)
        amounts = " → ".join(str(len(row[m]["code"])) for m in MODES)
        times = " → ".join(f"{median(row[m]['ms']):.1f}" for m in MODES)
        lines.append(f"| {i} | {note} | {rank} | {amounts} | {times} |")
    cold = data["load_seconds"]
    lines.extend([
        "", "## 해석 범위", "",
        f"- 각 방식 예열 후 같은 질문을 {REPEATS}회씩 교차 실행했습니다. 질문 임베딩부터 중복 제거까지 측정했습니다.",
        f"- 별도 준비 시간은 검색 인덱스 {cold['search']:.2f}초, E5 {cold['e5']:.2f}초, "
        f"KURE {cold['kure']:.2f}초입니다. LLM 생성과 화면 출력은 측정하지 않았습니다.",
        "- 새 방식은 함수명과 제어문에 한국어 설명을 붙여 후보를 검색하고, 재정렬 점수 0 미만은 제외합니다.",
        "- 기존 문항을 검토하면서 검색용 설명을 보완했습니다. 같은 문항에 대한 재검증이며 새 질문의 성능은 별도 평가가 필요합니다.",
        "- 필기와 코드의 공통 ID는 통합 근거에 한 번만 포함합니다. 정답 코드의 실행 여부는 채점하지 않았습니다.",
        "", "## 질문", "", *[r["question"] for r in rows],
    ])
    return "\n".join(lines) + "\n"


def main():
    start = perf_counter()
    engine = NoteSearch(rerank=True, relevance=False, decompose=False)
    init = {"search": perf_counter() - start}
    try:
        previous = load("kure_benchmark.json")
        if previous["snapshot"] != engine.catalog["snapshot"]:
            raise ValueError("저장본이 바뀌었습니다. STEP 15-9 평가 기준을 갱신하세요.")
        cases = remap(load("step14_1.json")["cases"], load("notion_targets.json"), engine)
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = [measure(engine, cases[0]["question"], m)[2] for m in MODES]
        rows = run(engine, cases, previous)
        data = {
            "measured": datetime.now().astimezone().isoformat(), "snapshot": engine.catalog["snapshot"],
            "total": engine.count, "codes": len(engine.practice.documents), "model": info,
            "load_seconds": init, "warmup_ms": warmup, "rows": rows,
            "summary": {mode: summarize(rows, mode) for mode in MODES},
        }
        text = report(data)
        (FOLDER / "practice_comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (FOLDER / "practice_comparison.md").write_text(text, encoding="utf-8")
        print(text.split("## 질문")[0])
    finally:
        engine.close()


if __name__ == "__main__":
    main()
