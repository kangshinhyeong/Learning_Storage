"""한국어 요청을 작업 단위로 나누고 각 작업의 최상위 근거를 보존한다."""
import re

from task.step_14_15_search.retrieval import tokenize

# 문장 단위 연결, 순차 표현, 동사 연결 어미. 나열된 명사나 쉼표만으로 나누지 않는다.
BOUNDARY = re.compile(
    r"[.!?]?\s+(?:그리고|그\s*다음(?:에)?|이어서|이후에)\s+"
    r"|(?<=[가-힣])\s+(?:뒤|후|다음)(?:에)?[,.]?\s+"
    r"|(?<=[가-힣])(?<!말)(?<!라)(?<!다)(?<!보)(?<!참)(?<!재)(?<!사)(?<!오)고(?:,?\s+나서)?[,]?\s+(?!싶|있|나면)"
)
PREFIX = re.compile(r"^([a-zA-Z][a-zA-Z0-9_.+-]*|[가-힣]{2,10}?)(?:에서|으로|로|의)\s+")
GENERIC = re.compile(r"^(?:파이썬\s*)?(?:예시\s*)?(?:코드|결과|방법|예제|설명)(?:를|을|도|으로|로)?\s*"
                     r"(?:알려|보여|작성|출력|정리|짜|설명|만들)")
SUB_POOL = 10


def split_query(question):
    """최대 세 작업. 경계가 모호하거나 짧은 조각은 원래 문맥에 남긴다."""
    parts = []
    start = 0
    for match in BOUNDARY.finditer(question):
        left = question[start:match.start()].strip(" ,.")
        right = question[match.end():].strip()
        if not left or len(set(tokenize(left))) < 2 or len(set(tokenize(right))) < 2:
            continue
        if GENERIC.match(right) or right.startswith(("싶", "있", "해줘")):
            continue
        parts.append(left + "기" if match.group().startswith("고") else left)
        start = match.end()
        if len(parts) == 2:
            break
    if not parts:
        return []
    parts.append(question[start:].strip())
    prefix = PREFIX.match(parts[0])
    if prefix:
        subject = prefix.group(1)
        for i in range(1, len(parts)):
            other = PREFIX.match(parts[i])
            if subject.lower() not in parts[i].lower() and not (other and other.group(1).isascii()):
                parts[i] = f"{subject} {parts[i]}"
    return list(dict.fromkeys(parts)) if len(set(parts)) > 1 else []


def merge_hits(original, branches, limit):
    """서로 다른 질문의 로짓을 비교하지 않고 각 작업에 한 자리씩 먼저 배정한다."""
    if not branches:
        return original[:limit]
    first = [hits[0] for hits in branches if hits]
    selected = {hit["id"] for hit in first}
    # 여유가 있으면 전체 문맥의 1위를 우선한다. 동점은 원문, 작업 순으로 유지한다.
    order = original[:1] if len(selected) < limit or limit < len(branches) else []
    order = order + first + original + [h for hits in branches for h in hits[1:]]
    unique = {}
    for hit in order:
        unique.setdefault(hit["id"], hit)
    return list(unique.values())[:limit]

# 한글로 질문해도 코드 블록의 실제 호출을 구별한다. 본문이나 저장된 벡터는 바꾸지 않는다.
CALLS = {
    "드롭아웃": "Dropout", "드랍아웃": "Dropout", "렐루": "ReLU",
    "시그모이드": "Sigmoid", "소프트맥스": "Softmax", "배치 정규화": "BatchNorm",
    "히스토그램": "hist", "박스플롯": "boxplot", "산점도": "scatter",
    "혼동 행렬": "confusion_matrix", "분류 리포트": "classification_report",
}


def calls_in(text, names):
    code = "\n".join(text.split(chr(96) * 3)[1::2])
    return all(re.search(r"\b" + name + r"\w*\s*\(", code, re.I) for name in names)


def plan(parts, original, bm25):
    """공통 주제어를 빼고, 기존 코드에서 작업을 구별할 단서가 있는지 본다."""
    terms = [set(tokenize(p)) for p in parts]
    bodies = [set(tokenize(h["document"].partition("\n\n")[2])) for h in original]
    for i, part in enumerate(parts):
        names = [name for key, name in CALLS.items() if key in part]
        specific = terms[i].difference(*(terms[:i] + terms[i+1:]))
        match = None
        for hit, tokens in zip(original, bodies):
            if names:
                found = calls_in(hit["document"], names)
            else:
                # 희귀한 단서 하나 또는 여러 단서가 있으면 기존 결과를 우선한다.
                values = [bm25.idf.get(t, 0) for t in specific & tokens]
                found = max(values, default=0) >= 3.5 or sum(v for v in values if v >= 2) >= 5
            if found:
                match = hit
                break
        yield part, names, match
