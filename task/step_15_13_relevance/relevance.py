"""통합 검색의 질문 의도와 근거 범위를 판정한다. 원본 필기와 벡터는 수정하지 않는다."""
import re

from task.step_15_12_decomposition.decompose import plan, split_query

# 별도 점검 질문에서 관측한 상위 로짓 두 구간의 중간값을 반올림했다.
# 확률이 아니며 모델, 자료, 언어가 달라지면 별도 검증이 필요하다.
MIN_TOP = 1.6
LABELS = {"sufficient": "근거 충분 추정", "partial": "일부 근거", "none": "근거 미발견"}
INTENTS = {"concept": "개념", "practice": "구현", "compound": "복합 구현"}
ACTION = re.compile(
    r"구현|작성|코딩|예제|예시\s*코드|코드(?:로|를|가|만|\s*(?:짜|보여|알려|줘))|"
    r"만들|그려|출력해|보여줘|짜\s*줘|실습|실행해|변환해|설정해|제한해|집계해|"
    r"해\s*줘|넣어줘|추가해|나눠줘|저장해|수정해|분리해|바꿔|고쳐|처리해"
)
EXPLAIN = re.compile(r"차이|원리|무엇|어떤\s*(?:개념|관계|의미|역할)|설명|뜻|왜|궁금|개념|이유|어떻게\s*달라|정리해")
NO_CODE = re.compile(r"코드(?:는|를)?\s*(?:없이|말고|빼고|제외|필요\s*없)|개념만|설명만")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*")
FENCE = re.compile(r"~~~[\s\S]*?(?:~~~|\Z)|\x60{3}[\s\S]*?(?:\x60{3}|\Z)")


def intent_of(question, parts):
    if NO_CODE.search(question):
        return "concept"
    explicit = re.search(r"코드(?:로|를|\s*(?:짜|보여|작성|줘))|구현해|작성해|만들어|짜\s*줘", question)
    if not explicit and (EXPLAIN.search(question) or not ACTION.search(question)):
        return "concept"
    return "compound" if parts else "practice"


def normalize(word):
    return re.sub("[-_]", "", word).lower()


def vocabulary(documents):
    return {normalize(w) for text in documents.values() for w in WORD.findall(text)}


def missing_terms(question, known):
    """미등록 기술명의 보수적인 대조. 일반 변수, 확장자와 숫자 단독 표기는 제외한다."""
    missing = []
    for match in WORD.finditer(question):
        term = match.group()
        if len(term) < 3 or normalize(term) in known:
            continue
        if match.start() and question[match.start()-1] in "._/":
            continue
        if term[0].isupper() or re.match("에서|으로|로|의", question[match.end():]):
            missing.append(term)
    return list(dict.fromkeys(missing))


def prose(body):
    return FENCE.sub("", body).strip()


def prepare(question, known, decompose):
    parts = split_query(question) if decompose else []
    intent = intent_of(question, parts)
    missing = {p: missing_terms(p, known) for p in (parts or [question])}
    usable = [p for p, terms in missing.items() if not terms]
    blocked = {p: terms for p, terms in missing.items() if terms}
    query = " ".join(usable) if blocked else question
    return intent, query, usable, blocked


def select(notes, code, intent, usable, blocked, bm25):
    """상위 점수로 전체 근거를 검사하고 작업별 누락은 별도로 표시한다."""
    best = max((h["rerank_score"] for h in notes + code), default=None)
    if best is None or best < MIN_TOP or not usable:
        notes, code = [], []
    else:
        notes = [h for h in notes if h["rerank_score"] >= 0]
        if intent == "concept":
            notes = [h for h in notes if prose(h["document"].partition("\n\n")[2])]
    gaps = list(blocked)
    if not notes and not code:
        gaps.extend(usable)
        status = "none"
    else:
        if intent == "compound" and len(usable) > 1:
            for part, _, match in plan(usable, code, bm25):
                if not match and not any(part in h.get("matched_parts", []) for h in code):
                    gaps.append(part)
        elif intent != "concept" and not code:
            gaps.extend(usable)
        status = "partial" if gaps else "sufficient"
    return notes, code, {"intent": intent, "support": status, "missing": gaps,
                         "unknown_terms": list(dict.fromkeys(t for terms in blocked.values() for t in terms)),
                         "top_score": best}
