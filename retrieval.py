"""STEP 14-1. 필기 본문에서 BM25 점수를 구하고 순위로 검색 결과를 합친다."""
import math
import re
from collections import Counter


def tokenize(text):
    """한국어는 두 글자씩 겹쳐 읽고, 영문 식별자는 원형과 구성 단어를 함께 쓴다."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    tokens = []
    for word in re.findall(r"[가-힣]+|[a-zA-Z0-9_]+", text):
        if "가" <= word[0] <= "힣":
            if word in {"어떻게", "해야", "하는", "있어", "뭐야", "알려줘", "해줘"}:
                continue
            word = re.sub(r"(?<=[가-힣]{2})(에서|으로|을|를|와|과|는|은|이|가|에|의|로)$", "", word)
            tokens.extend(word[i:i + 2] for i in range(len(word) - 1))
        else:
            parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", word)
            terms = [word.lower(), *(part.lower() for part in parts)]
            tokens.extend(t for t in dict.fromkeys(terms) if len(t) > 1 and not t.isdigit())
    return tokens


class BM25:
    def __init__(self, documents):
        self.counts = {key: Counter(tokenize(doc)) for key, doc in documents.items()}
        self.lengths = {key: counts.total() for key, counts in self.counts.items()}
        n = len(documents)
        self.average = sum(self.lengths.values()) / max(n, 1) or 1
        df = Counter(term for counts in self.counts.values() for term in counts)
        self.idf = {
            term: math.log1p((n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def search(self, question, k1=1.5, b=0.75):
        # 코드와 라이브러리의 영문 표기를 강조한다. 이 가중치는 프로젝트 설정이다.
        weights = {t: 2 if t.isascii() else 1 for t in tokenize(question)}
        scores = {}
        for key, counts in self.counts.items():
            # 긴 문서의 길이를 보정하고, 같은 단어의 반복 효과를 제한한다.
            penalty = k1 * (1 - b + b * self.lengths[key] / self.average)
            score = sum(
                self.idf[t] * weight * counts[t] * (k1 + 1) / (counts[t] + penalty)
                for t, weight in weights.items() if t in counts
            )
            if score > 0:
                scores[key] = score
        return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))


def fuse(vector, keyword, k=10):
    """RRF. 서로 다른 단위의 점수를 더하는 대신 각 순위의 역수를 합산한다."""
    scores = Counter()
    for ranking in (vector, keyword):
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (k + rank)
    return dict(scores.most_common())


def practice_ids(ranking, metadata):
    """상위 3건과 같은 원본·단원의 코드만 남긴다. 도입부는 대단원 전체를 본다."""
    anchors = [metadata[key] for key in list(ranking)[:3]]
    for key in ranking:
        meta = metadata[key]
        if not meta["has_code"]:
            continue
        for anchor in anchors:
            if (meta["source"], meta["section"]) != (anchor["source"], anchor["section"]):
                continue
            if not anchor["subtitle"] or anchor["subtitle"] == meta["subtitle"]:
                yield key
                break
