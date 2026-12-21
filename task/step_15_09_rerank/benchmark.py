"""동일한 세션과 질문에서 통합 검색의 KURE 적용 전후를 교차 측정한다."""
from datetime import datetime
import json
import math
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import LocalE5
from task.step_14_15_search.compare_search import remap
from task.step_14_15_search.evaluate_search import FOLDER, coverage_rank
from task.step_14_15_search.search_notes import NoteSearch
from task.step_15_09_rerank.kure import POOL

REPEATS = 3
MODES = ("hybrid", "kure")


def load(file):
    return json.loads((FOLDER / file).read_text(encoding="utf-8"))


def timed_search(engine, question, enabled):
    engine.rerank = enabled
    start = perf_counter()
    result = engine.build_context(question)
    elapsed = 1000 * (perf_counter() - start)
    return {
        "notes": result["hybrid_ids"], "code": result["practice_ids"],
        "elapsed_ms": elapsed,
    }


def summarize(rows, mode):
    times = sorted(t for row in rows for t in row[mode]["ms"])
    return {
        "notes": sum(r[mode]["notes_hit"] for r in rows),
        "code": sum(bool(r[mode]["code_hit"]) for r in rows),
        "mean": mean(times), "median": median(times),
        "p95": times[math.ceil(len(times) * .95) - 1],
    }


def report(data):
    a, b = [data["summary"][k] for k in MODES]
    rows = data["rows"]
    codes = sum(r["hybrid"]["code_hit"] is not None for r in rows)
    cold = data["load_seconds"]
    lines = [
        "# STEP 15-9 · KURE 재정렬 비교", "",
        f"검색 대상 {data['count']}건 · 후보 {POOL}건 · {data['model']['device']} · {data['model']['dtype']}",
        f"질문 번호를 포함해 기존 {len(rows)}문항을 유지했습니다. "
        f"방식별 예열 후 문항마다 {REPEATS}회씩 순서를 바꿔 측정했습니다.", "",
        "| 지표 | 하이브리드 | 하이브리드 + KURE |",
        "| --- | ---: | ---: |",
        f"| 필기 상위 3건 충족 | {a['notes']}/{len(rows)} | {b['notes']}/{len(rows)} |",
        f"| 실습 상위 3건 충족 | {a['code']}/{codes} | {b['code']}/{codes} |",
    ]
    for key, label in (("mean", "평균"), ("median", "중앙값"), ("p95", "95백분위")):
        lines.append(f"| {label} | {a[key]:.1f} ms | {b[key]:.1f} ms |")
    lines.extend([
        "", "## 문항별 결과", "",
        "각 문항에서 사전에 지정한 근거를 모두 찾으면 O로 표시합니다. "
        "화살표는 재정렬 전후를 나타내며, 시간은 문항별 중앙값입니다.", "",
        "| 번호 | 필기 | 실습 | 검색 시간(ms) |", "| ---: | :---: | :---: | ---: |",
    ])
    for i, row in enumerate(rows, 1):
        def change(field):
            return " → ".join("O" if row[m][field] else "X" for m in MODES)
        notes = change("notes_hit")
        code = change("code_hit") if row["hybrid"]["code_hit"] is not None else "–"
        times = " → ".join(f"{median(row[m]['ms']):.1f}" for m in MODES)
        lines.append(f"| {i} | {notes} | {code} | {times} |")
    lines.extend([
        "", "## 측정 범위", "",
        f"- 별도 초기화 시간은 검색 준비 {cold['search']:.2f}초, E5 {cold['e5']:.2f}초, "
        f"KURE 전용 프로세스와 모델 준비 {cold['kure']:.2f}초입니다.",
        "- 검색 시간은 질문 임베딩, 벡터와 BM25 검색, 순위 결합, 실습 코드 선택, "
        "중복 제거와 근거 구성까지입니다. KURE는 프로세스 간 전달과 추론 시간도 포함합니다.",
        "- 모델 다운로드, 초기화, 예열, 화면 출력, LLM 답변 생성은 제외했습니다.",
        "- 상위 후보만 재정렬하고 그 뒤 순위는 유지했습니다. 실습 코드는 양쪽 모두 상위 필기와 같은 단원에서 고릅니다.",
        "- 기존 근거 ID로 평가해 새 필기의 다른 유효한 답은 반영하지 않습니다. 10문항은 소규모 비교입니다.",
        "", "## 질문", "",
        *[r["question"] for r in rows],
    ])
    return "\n".join(lines) + "\n"


def main():
    start = perf_counter()
    engine = NoteSearch(independent=False)
    init = {"search": perf_counter() - start}
    try:
        cases = remap(load("step14_1.json")["cases"], load("notion_targets.json"), engine)
        previous = load("notion_comparison.json")
        if previous["snapshot"] != engine.catalog["snapshot"]:
            raise ValueError("저장본이 바뀌었습니다. 기준 근거를 검토하고 compare_search.py를 먼저 실행하세요.")
        reference = previous["기존 질문 그대로"]["notion"]
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = [timed_search(engine, cases[0]["question"], flag)["elapsed_ms"] for flag in (False, True)]
        print("예열 완료", warmup, flush=True)
        rows = [{"question": c["question"], **{m: {"ms": []} for m in MODES}} for c in cases]
        for repeat in range(REPEATS):
            for i, case in enumerate(cases):
                order = MODES if (repeat + i) % 2 == 0 else MODES[::-1]
                for mode in order:
                    result = timed_search(engine, case["question"], mode == "kure")
                    target = rows[i][mode]
                    if mode == "hybrid" and (result["notes"] != reference[i]["hybrid"]["top3"]
                                            or result["code"] != reference[i]["practice"]["top3"]):
                        raise RuntimeError(f"기존 검색 순위 변경 {i+1}번")
                    for field in ("notes", "code"):
                        if target.setdefault(field, result[field]) != result[field]:
                            raise RuntimeError(f"반복 측정 순위 불일치 {i+1}번")
                    target["ms"].append(result["elapsed_ms"])
                    target["notes_hit"] = coverage_rank(result["notes"], case["groups"]) is not None
                    target["code_hit"] = (coverage_rank(result["code"], case["code_groups"]) is not None
                                          if case["code_groups"] else None)
                print(f"{repeat+1}회 {i+1}번", *(round(rows[i][m]["ms"][-1]) for m in MODES), flush=True)
        data = {
            "measured": datetime.now().astimezone().isoformat(), "snapshot": engine.catalog["snapshot"],
            "count": engine.count, "model": info, "pool": POOL, "load_seconds": init,
            "warmup_ms": warmup, "rows": rows, "summary": {m: summarize(rows, m) for m in MODES},
        }
        text = report(data)
        (FOLDER / "kure_benchmark.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        (FOLDER / "kure_benchmark.md").write_text(text, encoding="utf-8")
        print(text.split("## 질문")[0])
    finally:
        engine.close()


if __name__ == "__main__":
    main()
