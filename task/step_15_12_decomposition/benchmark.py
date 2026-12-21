"""STEP 15-12. 한 세션에서 분해 전후를 교차 측정하고 기존 결과도 대조한다."""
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
from task.step_15_09_rerank.benchmark import REPEATS, load
from task.step_15_11_evaluation.benchmark import stats, validate

MODES = ("before", "after")
FILES = ("unseen", "compound")
RESULT = FOLDER / "decomposition_comparison"


def measure(engine, question, mode):
    engine.decompose = mode == "after"
    start = perf_counter()
    context = engine.build_context(question)
    ms = 1000 * (perf_counter() - start)
    notes, code = context["hybrid_ids"], context["practice_ids"]
    if any(len(keys) > 3 or len(keys) != len(set(keys)) for keys in (notes, code)):
        raise ValueError("상위 3건 제한 또는 중복 오류")
    if list(context["evidence"]) != list(dict.fromkeys(notes + code)):
        raise ValueError("통합 근거 누락 또는 중복")
    for key, item in context["evidence"].items():
        if item["body"] != engine.documents[key].partition("\n\n")[2] or (key in code and not item["has_code"]):
            raise ValueError("필기 원문 또는 코드 구분 오류")
    return dict(notes=notes, code=code, parts=context["subqueries"], extra=context["extra_queries"]), ms


def run(engine, sets, prior):
    rows = {name: [dict(case, before={}, after={}) for case in cases] for name, cases in sets.items()}
    for repeat in range(REPEATS):
        for i, pair in enumerate(zip(*rows.values(), strict=True)):
            for j, row in enumerate(pair):
                order = MODES if (repeat + i + j) % 2 == 0 else MODES[::-1]
                for mode in order:
                    item = row[mode]
                    result, elapsed = measure(engine, row["question"], mode)
                    for key, value in result.items():
                        if item.setdefault(key, value) != value:
                            raise ValueError("반복 측정 간 순위 또는 질문 분해가 달라졌습니다.")
                    item.setdefault("ms", []).append(elapsed)
                before, after = row["before"], row["after"]
                if before["notes"] != after["notes"]:
                    raise ValueError("기본 필기 순위가 바뀌었습니다.")
                if not after["extra"] and any(before[k] != after[k] for k in ("notes", "code")):
                    raise ValueError("분해하지 않은 질문의 순위가 변했습니다.")
                if j == 0:
                    ref = prior["rows"][i]
                    if ref["question"] != row["question"] or any(
                            ref["independent"][k] != before[k] for k in ("notes", "code")):
                        raise ValueError("STEP 15-11 기준과 다릅니다.")
                print(repeat + 1, FILES[j], i + 1, *(round(row[m]["ms"][-1]) for m in MODES), flush=True)
    return rows


def score(rows, mode):
    for row in rows:
        item = row[mode]
        for key, groups in (("notes", row["groups"]), ("code", row["code_groups"])):
            rank = coverage_rank(item[key], groups)
            item[key + "_rank"] = rank
            item[key + "_hit"] = rank is not None
        combined = set(item["notes"] + item["code"])
        item["covered"] = [bool(combined.intersection(g)) for g in row["code_groups"]]
        item["combined"] = all(item["covered"])
    return dict(stats(rows, mode), extra=sum(len(r[mode]["extra"]) for r in rows),
                split=sum(bool(r[mode]["parts"]) for r in rows),
                covered=sum(sum(r[mode]["covered"]) for r in rows),
                required=sum(len(r["code_groups"]) for r in rows))


def inputs():
    return {name: (FOLDER / f"{name}_targets.json").read_bytes() for name in FILES}


def report(data):
    lines = [
        "# STEP 15-12 · 질문 분해 전후 비교", "",
        f"필기 {data['total']}건 · 코드 후보 {data['codes']}건 · {data['model']['device']}", "",
        "통합은 필기와 실습 코드 각각 상위 3건을 합친 뒤 중복을 제거한 결과입니다. "
        "통합 결과에 필요한 구현 근거가 모두 있으면 문항 성공으로 판정합니다. "
        "같은 조각이 여러 요구사항을 충족할 수 있습니다.", "",
        "기존 문항은 STEP 15-11의 기준 그룹을 그대로 씁니다. 새 문항은 각 요구사항에 대응하는 구현 코드를 필기와 실습 양쪽의 목표로 삼았습니다.", "",
    ]
    for name, title in zip(FILES, ("기존 실습", "새 복합 실습"), strict=True):
        rows = data["rows"][name]
        a, b = [data["summary"][name][m] for m in MODES]
        n = len(rows)
        lines.extend([f"## {title} {n}개", "",
                      "| 기준 | 분해 전 | 분해 후 |", "| --- | ---: | ---: |"])
        for field, label, total in (("combined", "통합 결과로 전부 충족", n),
                                    ("covered", "통합 결과가 충족한 근거 그룹", a["required"]),
                                    ("code", "실습 상위 3건으로 전부 충족", n),
                                    ("notes", "필기 상위 3건으로 전부 충족", n),
                                    ("split", "분해한 질문", n),
                                    ("within", "1초 이내 검색", n * data["repeats"])):
            lines.append(f"| {label} | {a[field]}/{total} | {b[field]}/{total} |")
        for field, label in (("mean", "평균"), ("median", "중앙값"), ("p95", "95백분위")):
            lines.append(f"| {label} | {a[field]:.1f} ms | {b[field]:.1f} ms |")
        lines.extend(["", "화살표는 분해 전 → 후입니다. 실습 순위는 필요한 근거를 모두 확보한 시점이며 ×는 상위 3건 내 미충족입니다.", "",
                      "| 번호 | 주제 | 분해 수 / 추가 검색 수 | 실습 순위 | 통합 충족 수 | 중앙값(ms) |",
                      "| ---: | --- | ---: | :---: | :---: | ---: |"])
        for i, row in enumerate(rows, 1):
            pair = [row[m] for m in MODES]
            rank = " → ".join(str(x["code_rank"] or "×") for x in pair)
            total = len(row["code_groups"])
            counts = " → ".join(f"{sum(x['covered'])}/{total}" for x in pair)
            times = " → ".join(f"{median(x['ms']):.1f}" for x in pair)
            lines.append(f"| {i} | {row['label']} | {len(pair[1]['parts'])} / {len(pair[1]['extra'])} | {rank} | {counts} | {times} |")
        lines.extend(["", "### 질문과 채점 기준", ""])
        for i, row in enumerate(rows, 1):
            lines.extend([f"{i}. {row['question']}", f"   - 기준 · {row['criterion']}"])
            if row["after"]["parts"]:
                lines.append("   - 질문 분해 · " + " / ".join(row["after"]["parts"]))
            for mode, label in zip(MODES, ("이전", "이후"), strict=True):
                if "requirements" in row:
                    missing = [r for r, ok in zip(row["requirements"], row[mode]["covered"], strict=True) if not ok]
                    if missing:
                        lines.append(f"   - {label} 누락 · " + ", ".join(missing))
            lines.append("")
    lines.extend([
        "## 측정 범위", "",
        f"- 예열 후 각 문항을 방식별로 {data['repeats']}회씩 교차 측정했습니다. 질문 처리에서 통합 근거 구성까지 포함합니다.",
        f"- 준비 {sum(data['load_seconds'].values()):.2f}초와 예열, 출력, LLM 생성은 제외했습니다.",
        "- 저장된 실습을 보고 새 문항과 기준을 정했습니다. 실제 사용자 질문 전체의 성능이나 생성 코드의 실행 정확성을 의미하지 않습니다.",
        "- 첫 실험에서 확인한 누락을 바탕으로 원래 필기 순위를 유지하고, 코드 단서가 약한 작업만 추가 검색하도록 보완했습니다. 같은 문항의 재검증입니다.",
        "- 최대 세 작업으로 나눕니다. 한국어 연결 표현을 기준으로 삼아 불필요하게 나누거나 놓칠 수 있습니다.",
        "", f"측정 시각 {data['measured']}", "",
    ])
    return "\n".join(lines)


def main():
    raw = inputs()
    prior = load("unseen_comparison.json")
    hashes = {name: sha256(value).hexdigest() for name, value in raw.items()}
    if hashes["unseen"] != prior["targets_sha256"]:
        raise ValueError("이전 실습 정답표가 변경됐습니다.")
    start = perf_counter()
    engine = NoteSearch(rerank=True, relevance=False)
    init = {"search": perf_counter() - start}
    try:
        sets = {name: validate(json.loads(value), engine) for name, value in raw.items()}
        questions = [r["question"] for cases in sets.values() for r in cases]
        if len(set(questions)) != len(questions) or any(len(cases) != 10 for cases in sets.values()):
            raise ValueError("문항 수 또는 중복을 확인하세요.")
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = [measure(engine, sets["compound"][0]["question"], m)[1] for m in MODES]
        rows = run(engine, sets, prior)
        if raw != inputs():
            raise RuntimeError("측정 중 문항이 변경됐습니다.")
        summary = {name: {m: score(group, m) for m in MODES} for name, group in rows.items()}
        data = dict(measured=datetime.now().astimezone().isoformat(), snapshot=engine.catalog["snapshot"],
                    targets_sha256=hashes, total=engine.count, codes=len(engine.practice.documents),
                    model=info, load_seconds=init, warmup_ms=warmup, repeats=REPEATS, rows=rows, summary=summary)
        RESULT.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        RESULT.with_suffix(".md").write_text(report(data), encoding="utf-8")
        print(summary)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
