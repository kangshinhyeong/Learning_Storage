"""STEP 15-13. 통합 검색의 의도별 필터와 근거 미발견 처리를 비교한다."""
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_12_13_vectors.embed_records import LocalE5
from task.step_14_15_search.evaluate_search import FOLDER, coverage_rank
from task.step_14_15_search.search_notes import NoteSearch
from task.step_15_09_rerank.benchmark import REPEATS, load
from task.step_15_13_relevance.relevance import FENCE, MIN_TOP, prose

NAMES = ("unseen", "compound", "concept", "outside")
MODES = ("before", "after")
RESULT = FOLDER / "relevance_comparison"


def inputs():
    return {name: (FOLDER / f"{name}_targets.json").read_bytes() for name in NAMES}


def validate(engine, raw, prior):
    cases, seen = {}, set()
    for name, value in raw.items():
        data = json.loads(value)
        if data["snapshot"] != engine.catalog["snapshot"] or len(data["cases"]) != 10:
            raise ValueError("저장본 또는 문항 수를 확인하세요.")
        if name in NAMES[:2] and sha256(value).hexdigest() != prior["targets_sha256"][name]:
            raise ValueError("기존 평가 문항이 변경됐습니다.")
        for r in data["cases"]:
            question = r["question"].strip()
            if not question or question in seen:
                raise ValueError("빈 문항 또는 중복 질문")
            seen.add(question)
            if bool(r["groups"]) != (name != "outside") or bool(r["code_groups"]) != (name in NAMES[:2]):
                raise ValueError("유형별 정답표를 확인하세요.")
            for field, docs in (("groups", engine.documents), ("code_groups", engine.practice.documents)):
                if any(not g or not set(g).issubset(docs) for g in r[field]):
                    raise ValueError("대상 ID가 검색 범위에 없습니다.")
        cases[name] = data["cases"]
    return cases


def measure(engine, question, mode):
    engine.relevance = mode == "after"
    start = perf_counter()
    ctx = engine.build_context(question)
    ms = 1000 * (perf_counter() - start)
    notes, code, evidence = ctx["hybrid_ids"], ctx["practice_ids"], ctx["evidence"]
    if list(evidence) != list(dict.fromkeys(notes + code)) or any(
            len(x) > 3 or len(set(x)) != len(x) for x in (notes, code)):
        raise ValueError("통합 근거 중복, 누락 또는 개수 오류")
    if mode == "after" and ((ctx["support"] == "none") != (not evidence)):
        raise ValueError("근거 판정과 본문 불일치")
    for key, item in evidence.items():
        body = engine.documents[key].partition("\n\n")[2]
        expected = prose(body) if ctx.get("intent") == "concept" else body
        if item["body"] != expected or (key in code and not item["has_code"]):
            raise ValueError("본문 또는 코드 분류 오류")
    return dict(notes=notes, code=code, blocks=any(FENCE.search(h["body"]) for h in evidence.values()),
                intent=ctx.get("intent"), support=ctx.get("support"), missing=ctx.get("missing", []),
                unknown=ctx.get("unknown_terms", []), top=ctx.get("top_score")), ms


def run(engine, cases, prior):
    rows = {k: [dict(r, before={}, after={}) for r in group] for k, group in cases.items()}
    for repeat in range(REPEATS):
        for i in range(10):
            for j, name in enumerate(NAMES):
                r = rows[name][i]
                order = MODES if (repeat + i + j) % 2 == 0 else MODES[::-1]
                for mode in order:
                    result, ms = measure(engine, r["question"], mode)
                    item = r[mode]
                    for k, v in result.items():
                        if item.setdefault(k, v) != v:
                            raise ValueError(f"{name} {i+1}번 반복 측정 불일치")
                    item.setdefault("ms", []).append(ms)
                if name in NAMES[:2]:
                    ref = prior["rows"][name][i]["after"]
                    if any(ref[k] != r["before"][k] for k in ("notes", "code")):
                        raise ValueError("STEP 15-12 기준 순위와 다릅니다.")
            print(repeat+1, i+1, [(name, *(round(rows[name][i][m]["ms"][-1]) for m in MODES))
                                for name in NAMES], flush=True)
    return rows


def score(name, rows, mode):
    for row in rows:
        x = row[mode]
        combined = set(x["notes"] + x["code"])
        x["count"] = len(combined)
        x["notes_hit"] = coverage_rank(x["notes"], row["groups"]) is not None
        x["code_hit"] = coverage_rank(x["code"], row["code_groups"]) is not None
        x["covered"] = sum(bool(combined.intersection(g)) for g in row["code_groups"])
        if name == "outside":
            x["ok"] = not combined
        elif name == "concept":
            x["ok"] = x["notes_hit"] and not x["code"] and not x["blocks"]
        else:
            x["ok"] = x["covered"] == len(row["code_groups"])
    items = [r[mode] for r in rows]
    return dict(timing(items), ok=sum(x["ok"] for x in items),
                notes=sum(x["notes_hit"] for x in items), code=sum(x["code_hit"] for x in items),
                covered=sum(x["covered"] for x in items), required=sum(len(r["code_groups"]) for r in rows),
                with_code=sum(bool(x["code"]) for x in items), with_blocks=sum(x["blocks"] for x in items),
                total=sum(x["count"] for x in items), empty=sum(not x["count"] for x in items),
                partial=sum(x["support"] == "partial" for x in items))


def timing(items):
    times = sorted(t for x in items for t in x["ms"])
    return dict(mean=mean(times), median=median(times), p95=times[math.ceil(.95*len(times))-1],
                within=sum(t <= 1000 for t in times), runs=len(times))


TITLES = ("기존 실습", "복합 실습", "개념", "필기 범위 밖")


def pair(items, fn):
    return " → ".join(str(fn(items[m])) for m in MODES)


def report(data):
    lines = [
        "# STEP 15-13 · 관련도 필터 전후", "",
        f"필기 {data['total']}건 · 코드 후보 {data['codes']}건 · {data['model']['device']}", "",
        "화살표는 STEP 15-12 → STEP 15-13입니다. 실습은 통합 근거로 필요한 구현을 모두 찾았는지, "
        "개념은 지정한 설명을 찾고 실습 결과와 코드 블록을 생략했는지, 범위 밖은 근거를 반환하지 않았는지 평가합니다.",
        "", "| 유형 | 성공 문항 | 평균(ms) | 중앙값(ms) | 95백분위(ms) | 1초 이내 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    groups = list(data["summary"].values())
    overall = {m: dict(data["overall"][m], ok=sum(g[m]["ok"] for g in groups)) for m in MODES}
    for label, items in zip((*TITLES, "전체"), [*groups, overall], strict=True):
        n = items["before"]["runs"] // data["repeats"]
        cols = [label, pair(items, lambda x: f"{x['ok']}/{n}")]
        for field in ("mean", "median", "p95"):
            cols.append(pair(items, lambda x: f"{x[field]:.1f}"))
        cols.append(pair(items, lambda x: f"{x['within']}/{x['runs']}"))
        lines.append("| " + " | ".join(cols) + " |")
    lines.extend(["", "## 세부 지표", ""])
    for label, g in zip(TITLES[:2], groups[:2], strict=True):
        lines.append(f"- {label}의 코드 상위 3건으로 충족한 문항 수 " + pair(g, lambda x: f"{x['code']}/10"))
        lines.append(f"- {label}의 통합 근거로 충족한 요구사항 수 " + pair(g, lambda x: f"{x['covered']}/{x['required']}"))
    for label, field in (("목표 설명을 찾은 개념 질문", "notes"), ("별도 코드가 나온 개념 질문", "with_code"),
                         ("본문에 코드 블록이 포함된 개념 질문", "with_blocks")):
        lines.append(f"- {label} " + pair(groups[2], lambda x: f"{x[field]}/10"))
    lines.append("- 범위 밖 질문에 반환한 중복 제거 후 근거 수 " + pair(groups[3], lambda x: x["total"]))
    bypass = sum(r["after"]["top"] is None for r in data["rows"]["outside"])
    lines.append(f"- 범위 밖 질문 중 기술명 대조로 검색 전에 종료한 문항 수 {bypass}/10")
    status = {"sufficient": "충분 추정", "partial": "일부", "none": "미발견"}
    for name, label in zip(NAMES, TITLES, strict=True):
        lines.extend(["", f"## {label}", "",
                      "| 번호 | 주제 | 성공 | 필기 수 | 실습 수 | 판정(후) | 중앙값(ms) |",
                      "| ---: | --- | :---: | ---: | ---: | --- | ---: |"])
        rows = data["rows"][name]
        for i, r in enumerate(rows, 1):
            cols = [str(i), r["label"], pair(r, lambda x: "O" if x["ok"] else "×"),
                    pair(r, lambda x: len(x["notes"])), pair(r, lambda x: len(x["code"])),
                    status[r["after"]["support"]], pair(r, lambda x: f"{median(x['ms']):.2f}")]
            lines.append("| " + " | ".join(cols) + " |")
        lines.append("")
        for i, r in enumerate(rows, 1):
            lines.append(f"{i}. {r['question']}")
            after = r["after"]
            if after["unknown"]:
                lines.append("   - 필기에서 대조하지 못한 용어 · " + ", ".join(after["unknown"]))
            elif after["missing"]:
                lines.append("   - 근거 미확인 · " + " / ".join(after["missing"]))
    lines.extend([
        "", "## 측정 조건", "",
        f"- 예열 후 문항당 방식별 {data['repeats']}회 교차 측정했습니다. 질문 판정부터 근거 구성까지 포함합니다.",
        f"- 준비 {sum(data['load_seconds'].values()):.2f}초, 예열, 화면 출력과 답변 생성을 제외했습니다.",
        f"- 별도 질문으로 선정한 최고 로짓 기준값은 {data['threshold']}입니다. 확률을 나타내지 않습니다.",
        "- 기술명이 등록되지 않은 경우 검색을 생략할 수 있어 범위 밖 문항의 평균이 낮아집니다. 실습 시간과 구분해 해석하세요.",
        "- 범위 밖 판정은 저장한 자료에서 근거를 확인하지 못했다는 뜻입니다. 새로운 표현 또는 철자 차이로 잘못 판정할 수도 있습니다.",
        "- 실습 성공은 지정한 코드 근거의 존재를 의미합니다. 나머지 검색 결과의 적절성이나 생성 코드의 정확도는 별도 평가가 필요합니다.",
        "", f"측정 시각 {data['measured']}", "",
    ])
    return "\n".join(lines)


def main():
    raw, prior = inputs(), load("decomposition_comparison.json")
    start = perf_counter()
    engine = NoteSearch(rerank=True, mixed_scope=False)
    init = {"search": perf_counter() - start}
    try:
        cases = validate(engine, raw, prior)
        start = perf_counter()
        engine.model = LocalE5()
        init["e5"] = perf_counter() - start
        start = perf_counter()
        info = engine.load_reranker().info
        init["kure"] = perf_counter() - start
        print(info, init, flush=True)
        warmup = [measure(engine, cases["unseen"][0]["question"], m)[1] for m in MODES]
        rows = run(engine, cases, prior)
        if inputs() != raw:
            raise ValueError("측정 중 채점 기준이 변경됐습니다.")
        summary = {k: {m: score(k, group, m) for m in MODES} for k, group in rows.items()}
        overall = {m: timing([r[m] for group in rows.values() for r in group]) for m in MODES}
        data = dict(measured=datetime.now().astimezone().isoformat(), snapshot=engine.catalog["snapshot"],
                    targets_sha256={k: sha256(v).hexdigest() for k, v in raw.items()},
                    total=engine.count, codes=len(engine.practice.documents), model=info,
                    load_seconds=init, warmup_ms=warmup, repeats=REPEATS, threshold=MIN_TOP,
                    rows=rows, summary=summary, overall=overall)
        RESULT.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        RESULT.with_suffix(".md").write_text(report(data), encoding="utf-8")
        print(summary, overall)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
