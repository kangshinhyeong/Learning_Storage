"""질문에 섞인 이름, 호출 경로, 비교 대상을 구분한다."""
from collections import Counter
import re

from task.step_15_12_decomposition.decompose import CALLS, split_query
from task.step_15_13_relevance.relevance import (
    WORD, NO_CODE, intent_of, missing_terms, normalize,
)

IDENT = r"[A-Za-z][A-Za-z0-9_]*"
PATH = re.compile(rf"(?<![A-Za-z0-9_]){IDENT}(?:\.{IDENT})+")
CALL = re.compile(rf"(?<![A-Za-z0-9_.])({IDENT})\s*\(")
PAIR = re.compile(rf"(?P<left>{WORD.pattern})(?:와|과)\s+(?P<right>{WORD.pattern})")
# 비교 문장에서 조사가 붙은 두 번째 한글 명사구만 검사한다.
KOREAN_PAIR = re.compile(
    r"(?P<left>[가-힣A-Za-z0-9-]+)(?:와|과)\s+"
    r"(?P<right>[가-힣]{2,}(?:\s+[가-힣]{2,})?)(?:은|는|의|이|가)(?=\s|[?.])"
)
ROLE = r"(?:변수|객체|배열|텐서|데이터프레임|인자|매개변수|함수명|열 이름|컬럼명)"
DECLARATION = re.compile(
    rf"(?:{ROLE})(?:\s*이름)?(?:이|은|는|을|를|으로|로|:)?\s*[\x60'\"]*({IDENT})"
    rf"|({IDENT})[\x60'\"]*(?:이?라는|이?란|은|는|을|를|이|가)?\s*(?:{ROLE})"
    r"|(?:실제값|예측값|입력값|출력값|결괏값|결과값)(?:은|는|:)\s*([A-Za-z][A-Za-z0-9_]*)"
)
ACTION = re.compile(r"(?:찾아|담아|구해|줄여|바꿔|나눠|적용해|추출해|계산해|보내|옮겨|합쳐|지워|불러와|저장해)\s*줘")
COMPARE = re.compile(r"어떻게|비교|차이|다른|다르|달라|방식|원리")


def compact(text):
    return re.sub(r"[\s_-]", "", text.lower())


class ScopeIndex:
    def __init__(self, documents, known):
        self.known = known
        # 문서 경계를 넘어 단어가 조합되지 않게 한다.
        self.text = "\n".join(compact(doc) for doc in documents.values())
        self.paths = {m.group().lower() for doc in documents.values() for m in PATH.finditer(doc)}
        self.roots = {p.partition(".")[0] for p in self.paths}
        # 한글로 요청한 연산의 영문 호출명은 필기의 코드 블록에서만 보충한다.
        self.calls = {}
        for doc in documents.values():
            for snippet in doc.split(chr(96) * 3)[1::2]:
                for match in PATH.finditer(snippet):
                    if snippet[match.end():].lstrip().startswith("("):
                        name = match.group()
                        self.calls.setdefault(name.rsplit(".", 1)[1].lower(), Counter())[name] += 1

    def variables(self, question):
        names = []
        for match in DECLARATION.finditer(question):
            value = next(v for v in match.groups() if v)
            if value.isascii() and normalize(value) not in self.known and value not in names:
                names.append(value)
        return names

    def unknown(self, text):
        terms = missing_terms(text, self.known)
        for m in PATH.finditer(text):
            name = m.group()
            lower = name.lower()
            if lower.partition(".")[0] in self.roots and lower not in self.paths:
                terms.append(name)
        for name in CALL.findall(text):
            if normalize(name) not in self.known:
                terms.append(name)
        return list(dict.fromkeys(terms))

    def separate(self, text, concept):
        """명시적으로 병렬 나열한 대상 중 한쪽만 미등록이면 나머지는 유지한다."""
        gaps = {}

        def keep_known(m):
            left, right = m.group("left", "right")
            a, b = (normalize(w) in self.known for w in (left, right))
            if a == b:
                return m.group()
            good, bad = (left, right) if a else (right, left)
            gaps[bad] = [bad]
            return good

        def keep_korean(m):
            left, right = m.group("left", "right")
            if compact(left) not in self.text and len(compact(left)) >= 4 and compact(right) in self.text:
                gaps[left] = [left]
                return right + " "
            if compact(left) not in self.text or compact(right) in self.text or len(compact(right)) < 4:
                return m.group()
            gaps[right] = [right]
            return left + " "

        result = PAIR.sub(keep_known, text)
        if concept and COMPARE.search(text):
            result = KOREAN_PAIR.sub(keep_korean, result)
        if gaps and concept:
            result = re.sub(r"차이점?([을를])", "개념을", result)
            result = result.replace("비교해", "설명해").replace("차이가 있어", "특징이 있어")
        return result.strip(), gaps

    def prepare(self, question, decompose):
        names = self.variables(question)
        text = WORD.sub(lambda m: "변수" if m.group() in names else m.group(), question)
        if names:
            text = re.sub(r"변수(?:이?라는|이?란)\s*변수", "변수", text)
        if decompose and self.unknown(text):
            text = re.sub(r"해서\s+", "하고 ", text)
        parts = split_query(text) if decompose else []
        intent = intent_of(text, parts)
        if intent == "concept" and ACTION.search(text) and not NO_CODE.search(text):
            intent = "compound" if parts else "practice"
        blocked, usable = {}, []
        for part in parts or [text]:
            keep, gaps = self.separate(part, intent == "concept") if decompose else (part, {})
            blocked.update(gaps)
            unknown = self.unknown(keep)
            if unknown:
                blocked[keep] = unknown
            elif keep:
                usable.append(keep)
        query = " ".join(usable) if blocked else text
        if blocked and query and intent != "concept":
            tags = [v for k, v in CALLS.items() if k in query and v.lower() not in query.lower()]
            if tags:
                calls = [self.calls[t.lower()].most_common(1)[0][0] if t.lower() in self.calls else t
                         for t in tags]
                query = " ".join([query, *calls, "코드 예시"])
        return intent, query, usable, blocked, names
