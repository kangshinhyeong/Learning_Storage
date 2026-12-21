"""STEP 15-14. 같은 검색 세션에서 기존 필터와 혼합 요청 처리를 교차 측정한다."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import LocalE5
from task.step_14_15_search.evaluate_search import FOLDER, coverage_rank
from task.step_14_15_search.search_notes import NoteSearch
from task.step_15_09_rerank.benchmark import REPEATS, load
from task.step_15_13_relevance.benchmark import (
    MODES, NAMES, TITLES, inputs, measure, score, timing, validate,
)
from task.step_15_14_scope.scope import compact

KINDS = ("technology", "method", "variable", "similar")
RESULT = FOLDER / "mixed_comparison"


def read_all():
    return {**inputs(), "mixed": (FOLDER / "mixed_targets.json").read_bytes()}


def check(engine, raw, prior):
    original = {k: raw[k] for k in NAMES}
    cases = validate(engine, original, load("decomposition_comparison.json"))
    if any(sha256(original[k]).hexdigest() != prior["targets_sha256"][k] for k in NAMES):
        raise ValueError("이전 40문항 기준이 바뀌었습니다.")
    new = json.loads(raw["mixed"])
    if engine.catalog["snapshot"] != new["snapshot"] or len(new["cases"]) != 20:
        raise ValueError("혼합 평가 자료의 저장본과 문항 수를 확인하세요.")
    items = new["cases"]
    for r in items:
        concept = r["kind"] == "similar"
        expected = "sufficient" if r["kind"] == "variable" else "partial"
        docs = engine.documents if concept else engine.practice.documents
        if (r["expected"] != expected or not r["groups"] or
                any(not g or not set(g).issubset(docs) for g in r["groups"]) or
                r["code_groups"] != ([] if concept else r["groups"])):
            raise ValueError("대상 근거 또는 기대 판정을 확인하세요.")
        q = compact(r["question"])
        if not all(compact(r[key]) in q for key in ("anchor", "marker")):
            raise ValueError("채점에 필요한 표현이 질문에 없습니다.")
    for kind in KINDS:
        cases[kind] = [r for r in items if r["kind"] == kind]
        if len(cases[kind]) != 5:
            raise ValueError("신규 유형별 문항 수 오류")
    if len({r["question"] for group in cases.values() for r in group}) != 60:
        raise ValueError("중복 질문")
    return cases


def mixed_score(rows, mode):
    items = []
    for r in rows:
        x = r[mode]
        keys = x["notes"] + x["code"]
        concept = r["kind"] == "similar"
        x["hit"] = coverage_rank(x["notes"] if concept else keys, r["groups"]) is not None
        x["empty"] = not keys
        x["correct_state"] = x["support"] == r["expected"]
        if r["expected"] == "partial":
            gap = compact(" ".join(x["missing"]))
            x["separated"] = (compact(r["marker"]) in gap and compact(r["anchor"]) not in gap
                              and x["support"] == "partial")
        else:
            x["separated"] = not x["missing"] and not x["unknown"] and x["correct_state"]
        x["ok"] = x["hit"] and x["separated"] and not (concept and (x["blocks"] or x["code"]))
        items.append(x)
    return dict(timing(items), **{k: sum(x[k] for x in items)
                                  for k in ("hit", "empty", "correct_state", "separated", "ok")})


def run(engine, cases, prior):
    rows = {k: [dict(r, before={}, after={}) for r in group] for k, group in cases.items()}
    schedule = []
    for i in range(10):
        schedule.extend((k, i) for k in NAMES)
        schedule.extend((k, i // 2) for k in KINDS[i % 2::2])
    if len(set(schedule)) != 60:
        raise ValueError("측정 순서 오류")
    for repeat in range(REPEATS):
        for j, (name, i) in enumerate(schedule):
            r = rows[name][i]
            order = MODES if (repeat + j + i) % 2 == 0 else MODES[::-1]
            for mode in order:
                engine.mixed_scope = mode == "after"
                result, ms = measure(engine, r["question"], "after")
                item = r[mode]
                for k, v in result.items():
                    if item.setdefault(k, v) != v:
                        raise ValueError(f"{name} {i+1}번 반복 측정 불일치")
                item.setdefault("ms", []).append(ms)
            if name in NAMES:
                ref = prior["rows"][name][i]
                if ref["question"] != r["question"] or any(
                        ref["after"][k] != r["before"][k] for k in ("notes", "code", "support", "missing")):
                    raise ValueError("STEP 15-13 기준과 다릅니다.")
            if (j+1) % 6 == 0:
                print(repeat+1, j+1, flush=True)
    return rows


def aggregate(rows, names, mode):
    items = [r[mode] for k in names for r in rows[k]]
    return dict(timing(items), ok=sum(x["ok"] for x in items), n=len(items))


NEW_TITLES = ("외부 기술", "새 구현 방식", "사용자 지정 변수", "유사 개념 비교")
SUPPORT = {"none": "미발견", "partial": "일부", "sufficient": "충분 추정"}


def pair(row, fmt):
    return " → ".join(str(fmt(row[m])) for m in MODES)


def report(data):
    rows, totals = data["rows"], data["totals"]
    lines = [
        "# STEP 15-14 · 혼합 요청 검색 평가", "",
        f"필기 {data['total']}건 · 실습 후보 {data['codes']}건 · {data['model']['device']}", "",
        "화살표는 STEP 15-13 → STEP 15-14입니다. 시간은 밀리초 단위입니다.", "",
        "## 성능과 시간", "",
        "| 유형 | 성공 문항 | 평균 | 중앙값 | 95백분위 | 1초 이내 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    def table_row(title, group, n):
        cells = [title, pair(group, lambda x: f"{x['ok']}/{n}")]
        for field in ("mean", "median", "p95"):
            cells.append(pair(group, lambda x: f"{x[field]:.1f}"))
        cells.append(pair(group, lambda x: f"{x['within']}/{x['runs']}"))
        lines.append("| " + " | ".join(cells) + " |")

    for name, title in zip(NAMES + KINDS, TITLES + NEW_TITLES, strict=True):
        table_row(title, data["summary"][name], len(rows[name]))
    for name, title in (("old", "기존 전체"), ("new", "신규 전체"), ("all", "전체")):
        table_row(title, totals[name], totals[name]["before"]["n"])

    mixed = [r for k in KINDS if k != "variable" for r in rows[k]]
    new = mixed + rows["variable"]
    metrics = (
        ("학습 근거 확보", new, "hit"),
        ("부분 근거 판정", mixed, "correct_state"),
        ("미확인 부분만 구분", mixed, "separated"),
        ("근거를 모두 누락한 질문", new, "empty"),
        ("변수명 포함 질문에서 전부 반환 생략", rows["variable"], "empty"),
    )
    lines.extend(["", "## 신규 질문 세부 지표", ""])
    for title, subset, field in metrics:
        text = " → ".join(f"{sum(r[m][field] for r in subset)}/{len(subset)}" for m in MODES)
        lines.append(f"- {title} {text}")
    lines.extend([
        "", "## 채점 기준", "",
        "- 기존 실습은 필요한 구현 근거를 모두 찾았는지 확인합니다. 개념 질문은 목표 설명을 찾고 실습 결과와 코드 블록을 생략해야 합니다. 범위 밖은 빈 결과가 기준입니다.",
        "- 혼합 15문항은 목표 근거를 찾고 일부 근거로 판정해야 합니다. 확인이 필요한 목록에 미등록 대상이 있고 배운 쪽의 기준 표현이 없어야 합니다. 유사 개념 비교에서는 별도 코드와 코드 블록도 제외합니다.",
        "- 나머지 5문항은 변수명만 새롭습니다. 지정한 구현 근거를 찾고 미확인 항목 없이 충분 추정으로 판정해야 합니다.",
        "- 일부 근거 판정은 상태 표시를, 미확인 부분 구분은 누락 목록까지 확인합니다. 전부 반환 생략은 신규 질문 중 근거가 하나도 반환되지 않은 경우입니다.",
    ])
    for name, title in zip(KINDS + NAMES, NEW_TITLES + TITLES, strict=True):
        group = rows[name]
        lines.extend(["", "## " + title, "",
                      "| 번호 | 주제 | 성공 | 근거 수 | 판정 | 중앙값(ms) |",
                      "| ---: | --- | :---: | ---: | --- | ---: |"])
        for i, row in enumerate(group, 1):
            cells = [str(i), row["label"], pair(row, lambda x: "O" if x["ok"] else "×"),
                     pair(row, lambda x: len(set(x["notes"] + x["code"]))),
                     pair(row, lambda x: SUPPORT[x["support"]]),
                     pair(row, lambda x: f"{median(x['ms']):.2f}")]
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
        for i, row in enumerate(group, 1):
            lines.append(f"{i}. {row['question']}")
            if name in KINDS:
                for m, label in zip(MODES, ("이전", "이후"), strict=True):
                    missing = " / ".join(row[m]["missing"]) or "없음"
                    lines.append(f"   - {label} 확인 필요 · {missing}")
    lines.extend([
        "", "## 해석 범위", "",
        f"- 문항당 방식별 {data['repeats']}회씩 순서를 바꾸며 측정했습니다. 초기 준비 {sum(data['load_seconds'].values()):.2f}초, 예열, 화면 출력, LLM 생성 시간은 제외했습니다.",
        "- 필기 범위는 현재 검색 대상에 한정합니다. 특정 표현이 없다고 해서 실제로 학습하지 않았다고 단정할 수 없습니다.",
        "- 신규 문항을 먼저 채점한 뒤 오류를 보고 규칙을 조정했습니다. 같은 문항으로 다시 검증했으며 처음 보는 문장에 대한 성공률은 별도 검증이 필요합니다.",
        "- 범위 밖 부분을 제외해도 기존 근거를 검색하면 시간이 더 걸릴 수 있습니다. 판정과 목표 근거 포함 여부를 측정했으며 생성 코드의 실행 정확성은 평가하지 않았습니다.",
        "", f"측정 시각 {data['measured']}", "",
    ])
    return "\n".join(lines)


def main():
    raw, prior = read_all(), load("relevance_comparison.json")
    start = perf_counter()
    engine = NoteSearch(rerank=True)
    init = {"search": perf_counter() - start}
    try:
        cases = check(engine, raw, prior)
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = []
        for mode in MODES:
            engine.mixed_scope = mode == "after"
            warmup.append(measure(engine, cases["unseen"][0]["question"], "after")[1])
        rows = run(engine, cases, prior)
        if raw != read_all():
            raise ValueError("측정 중 평가 자료가 변경됐습니다.")
        summary = {k: {m: score(k, group, m) if k in NAMES else mixed_score(group, m)
                       for m in MODES} for k, group in rows.items()}
        totals = {key: {m: aggregate(rows, names, m) for m in MODES} for key, names in
                  (("old", NAMES), ("new", KINDS), ("all", NAMES + KINDS))}
        data = dict(measured=datetime.now().astimezone().isoformat(), snapshot=engine.catalog["snapshot"],
                    targets_sha256={k: sha256(v).hexdigest() for k, v in raw.items()},
                    total=engine.count, codes=len(engine.practice.documents), model=info,
                    load_seconds=init, warmup_ms=warmup, repeats=REPEATS, rows=rows,
                    summary=summary, totals=totals)
        RESULT.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        RESULT.with_suffix(".md").write_text(report(data), encoding="utf-8")
        print(totals)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
