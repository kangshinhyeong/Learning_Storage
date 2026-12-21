"""STEP 15-11. 검색 규칙을 유지하고 별도로 준비한 실습 문항을 비교한다."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
from statistics import median
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import LocalE5
from task.step_14_15_search.evaluate_search import FOLDER, coverage_rank
from task.step_14_15_search.search_notes import NoteSearch
from task.step_15_09_rerank.benchmark import REPEATS, summarize
from task.step_15_10_practice.benchmark import MODES, measure

TARGETS = FOLDER / "unseen_targets.json"
RESULT = FOLDER / "unseen_comparison"


def validate(data, engine):
    if data["snapshot"] != engine.catalog["snapshot"]:
        raise ValueError("저장본이 달라졌습니다. 기존 기준을 덮어쓰지 말고 새 기준을 준비하세요.")
    cases = data["cases"]
    questions = [c["question"].strip() for c in cases]
    if not questions or not all(questions) or len(set(questions)) != len(questions):
        raise ValueError("문항 누락 또는 중복")
    for case in cases:
        for field, pool in (("groups", engine.documents), ("code_groups", engine.practice.documents)):
            groups = case[field]
            if not groups or any(not g or not set(g).issubset(pool) for g in groups):
                raise ValueError(f"{case['label']}의 {field} 근거를 확인하세요.")
    return cases


def run(engine, cases):
    rows = [{**case, **{m: {"ms": []} for m in MODES}} for case in cases]
    for repeat in range(REPEATS):
        for i, row in enumerate(rows):
            order = MODES if (i + repeat) % 2 == 0 else MODES[::-1]
            for mode in order:
                notes, code, elapsed = measure(engine, row["question"], mode)
                item = row[mode]
                if item.setdefault("notes", notes) != notes or item.setdefault("code", code) != code:
                    raise RuntimeError("반복 실행에서 검색 순위가 달라졌습니다.")
                item["ms"].append(elapsed)
                for field, groups in (("notes", row["groups"]), ("code", row["code_groups"])):
                    rank = coverage_rank(item[field], groups)
                    item[field + "_rank"] = rank
                    item[field + "_hit"] = rank is not None
                item["combined"] = coverage_rank(list(dict.fromkeys(notes + code)), row["code_groups"]) is not None
            if row["section"]["notes"] != row["independent"]["notes"]:
                raise RuntimeError("두 방식의 필기 순위가 다릅니다.")
            print(f"{repeat+1}회 {i+1}번", *(round(row[m]["ms"][-1]) for m in MODES), flush=True)
    return rows


def stats(rows, mode):
    items = [row[mode] for row in rows]
    return dict(summarize(rows, mode),
                first=sum(i["code_rank"] == 1 for i in items),
                combined=sum(i["combined"] for i in items),
                empty=sum(not i["code"] for i in items),
                within=sum(t <= 1000 for i in items for t in i["ms"]))


def report(data):
    a, b = [data["summary"][m] for m in MODES]
    rows = data["rows"]
    n, repeats = len(rows), data["repeats"]
    lines = [
        "# STEP 15-11 · 새 실습 질문 검색 평가", "",
        f"필기 {data['total']}건 · 코드 후보 {data['codes']}건 · {data['model']['device']}",
        "", "단원 방식은 필기 상위 단원에서 코드를 고릅니다. 독립 방식은 코드 후보를 따로 검색합니다. 두 방식 모두 KURE를 사용합니다.",
        "", "| 지표 | 단원 방식 | 독립 방식 |", "| --- | ---: | ---: |",
    ]
    for field, label in (("notes", "필기 상위 3건 충족"), ("first", "실습 1위로 충족"),
                         ("code", "실습 상위 3건 충족"), ("combined", "통합 근거에 필요한 코드 포함"),
                         ("empty", "실습 코드 미반환"), ("within", "1초 이내 검색")):
        total = n * repeats if field == "within" else n
        lines.append(f"| {label} | {a[field]}/{total} | {b[field]}/{total} |")
    for field, label in (("mean", "평균"), ("median", "중앙값"), ("p95", "95백분위")):
        lines.append(f"| {label} | {a[field]:.1f} ms | {b[field]:.1f} ms |")
    lines.extend([
        "", "## 문항별 결과", "",
        "화살표는 단원 방식 → 독립 방식입니다. 순위는 필요한 근거를 모두 확보한 시점이며 ×는 상위 3건 내 미충족입니다. "
        "통합은 필기와 실습을 합쳐 중복을 제거한 뒤 필요한 코드가 모두 있는지 표시합니다.",
        "", "| 번호 | 주제 | 필기 순위 | 실습 순위 | 반환 코드 수 | 통합 | 검색 중앙값(ms) |",
        "| ---: | --- | ---: | ---: | ---: | :---: | ---: |",
    ])
    def pair(row, value):
        return " → ".join(str(value(row[m])) for m in MODES)

    for i, r in enumerate(rows, 1):
        rank = pair(r, lambda d: d["code_rank"] or "×")
        count = pair(r, lambda d: len(d["code"]))
        combined = pair(r, lambda d: "O" if d["combined"] else "×")
        times = pair(r, lambda d: f"{median(d['ms']):.1f}")
        lines.append(f"| {i} | {r['label']} | {r['section']['notes_rank'] or '×'} | {rank} | {count} | {combined} | {times} |")
    lines.extend(["", "## 질문과 사전 채점 기준", ""])
    for i, r in enumerate(rows, 1):
        lines.extend([f"{i}. {r['question']}", f"   - {r['criterion']}", ""])
    lines.extend([
        "## 측정 범위", "",
        "- 저장된 필기에서 구현 근거를 확인해 문항을 구성하고 검색 전에 채점 기준을 고정했습니다. 질문 번호는 입력하지 않았습니다.",
        f"- 각 방식 예열 후 문항마다 {repeats}회씩 순서를 바꿔 측정했습니다. 질문 임베딩부터 통합 근거 구성까지 포함합니다.",
        f"- 초기 준비 {sum(data['load_seconds'].values()):.2f}초, 예열, 화면 출력, LLM 답변 생성은 제외했습니다.",
        "- 필기 검색에서도 코드가 있는 조각을 찾을 수 있습니다. 등록한 근거의 포함 여부를 평가하며 생성 코드의 정확성은 평가하지 않습니다.",
        "- 모든 질문이 실습용입니다. 코드가 필요 없는 질문이나 필기 범위 밖의 요청은 평가하지 않았습니다.",
        "", f"평가 시각 {data['measured']} · 기준 SHA-256 `{data['targets_sha256']}`", "",
    ])
    return "\n".join(lines)


def main():
    raw = TARGETS.read_bytes()
    start = perf_counter()
    engine = NoteSearch(rerank=True, relevance=False, decompose=False)
    init = {"search": perf_counter() - start}
    try:
        cases = validate(json.loads(raw), engine)
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = [measure(engine, cases[0]["question"], m)[2] for m in MODES]
        rows = run(engine, cases)
        if raw != TARGETS.read_bytes():
            raise RuntimeError("측정 중 기준이 변경됐습니다.")
        data = dict(measured=datetime.now().astimezone().isoformat(), snapshot=engine.catalog["snapshot"],
                    targets_sha256=sha256(raw).hexdigest(), total=engine.count, codes=len(engine.practice.documents),
                    model=info, load_seconds=init, warmup_ms=warmup, repeats=REPEATS, rows=rows,
                    summary={m: stats(rows, m) for m in MODES})
        RESULT.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        RESULT.with_suffix(".md").write_text(report(data), encoding="utf-8")
        print(data["summary"])
    finally:
        engine.close()


if __name__ == "__main__":
    main()
