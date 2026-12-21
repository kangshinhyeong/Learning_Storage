"""코드가 있는 레코드만 별도로 검색한다. 원본, 임베딩, 출력 본문은 변경하지 않는다."""
import re

from task.step_14_15_search.retrieval import BM25, fuse

CODE_POOL = 15
# 식별자와 제어 구조를 한국어 질의와 연결하는 검색용 용어다.
# 원문에서 찾은 표기만 사용하며 모델에 따라 달라질 수 있는 실행 결과는 추정하지 않는다.
TERMS = (
    (r"\b(?:tools_condition|should_continue)\b", "도구 호출 조건 분기 계속 실행 또는 종료"),
    (r"\badd_conditional_edges\b", "조건부 라우팅 다음 노드 결정"),
    (r"\btool_calls\b", "도구 호출 요청 확인"),
    (r"\bbind_tools\b", "모델에 도구 목록 연결"),
    (r"\b(?:recursion_limit|GraphRecursionError)\b", "그래프 반복 횟수 제한 종료 무한 반복 방지"),
    (r"\bhandle_tool_errors\b", "도구 실행 실패 예외 처리"),
    (r"\bexcept\b", "오류 예외 처리"),
    (r"\b(?:while|for)\b", "반복문"),
    (r"\b(?:if|elif)\b", "조건문 분기"),
    (r"\b(?:START|END|StateGraph)\b", "LangGraph 상태 그래프"),
    (r"\b(?:PyPDFLoader|PyMuPDFLoader|PDFPlumberLoader)\b", "PDF 문서 불러오기"),
    (r"\b(?:split_documents|split_text)\b", "문서 분할 청킹"),
    (r"\b(?:embeddings?|embed_documents|embed_query)\b", "임베딩 벡터 변환"),
    (r"\b(?:similarity_search|as_retriever)\b", "유사도 검색"),
    (r"\b(?:read_csv|read_excel)\b", "표 데이터 파일 읽기"),
    (r"\b(?:fit|backward|optimizer)\b", "모델 학습"),
    (r"\b(?:predict|inference_mode)\b", "예측 추론"),
)


def describe(text):
    code = "\n".join(text.split(chr(96) * 3)[1::2])
    tags = [tag for pattern, tag in TERMS if re.search(pattern, code)]
    return "구현 요소 · " + " / ".join(tags) + "\n" + text if tags else text


class PracticeIndex:
    def __init__(self, documents, metadata):
        self.documents = {k: describe(v) for k, v in documents.items() if metadata[k]["has_code"]}
        self.bm25 = BM25(self.documents)

    def candidates(self, question, vector):
        # 전체 벡터 결과가 이미 유사도순이다. 코드만 남긴 순위로 RRF를 다시 계산한다.
        scores = {k: score for k, score in vector.items() if k in self.documents}
        keywords = self.bm25.search(question)
        return fuse(scores, keywords), keywords

    def search(self, question, vector, ranker, documents, metadata, top_k, note_scores=None, pool=CODE_POOL):
        ranking, keywords = self.candidates(question, vector)
        keys = list(ranking)[:pool]
        if not keys:
            return []
        scores = {}
        if ranker is not None:
            # 같은 질문에서 이미 채점한 동일 본문만 재사용한다. 검색어가 추가된 코드는 다시 채점한다.
            if note_scores:
                scores = {k: note_scores[k] for k in keys
                          if k in note_scores and self.documents[k] == documents[k]}
            missing = [k for k in keys if k not in scores]
            if missing:
                _, extra = ranker.rerank(question, missing, self.documents)
                scores.update(extra)
            keys.sort(key=scores.get, reverse=True)
            # 로짓 0은 관련성이 낮은 결과를 줄이기 위한 임시 기준이며 확률이 아니다.
            keys = [k for k in keys if scores[k] >= 0]
        else:
            keys = [k for k in keys if k in keywords]
        return [
            {"id": k, "mode": "practice", "score": ranking[k], "rerank_score": scores.get(k),
             "similarity": vector[k], "bm25": keywords.get(k, 0.0),
             "document": documents[k], "metadata": metadata[k]}
            for k in keys[:top_k]
        ]
