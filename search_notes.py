"""STEP 14-1. 벡터와 BM25로 기본 필기와 관련 실습 코드를 검색한다."""
import argparse

from embed_records import LocalE5, STORAGE, VERSION
import chromadb
from chromadb.errors import NotFoundError
from retrieval import BM25, fuse, practice_ids

MODES = ("hybrid", "vector", "bm25", "practice")


class NoteSearch:
    def __init__(self):
        # 검색할 때는 기존 DB만 연다. 비어 있으면 STEP 13으로 안내한다.
        db_path = STORAGE / "chroma_db"
        if not (db_path / "chroma.sqlite3").is_file():
            raise RuntimeError("저장소가 없습니다. embed_records.py를 먼저 실행하세요.")
        self.client = chromadb.PersistentClient(path=str(db_path))
        try:
            self.notes = self.client.get_collection("learning_notes", embedding_function=None)
        except NotFoundError as exc:
            raise RuntimeError("컬렉션이 없습니다. embed_records.py를 먼저 실행하세요.") from exc

        self.where = {"$and": [{"group": "기본"}, {"embedding_version": VERSION}]}
        data = self.notes.get(where=self.where, include=["documents", "metadatas"])
        self.documents = dict(zip(data["ids"], data["documents"]))
        self.metadata = dict(zip(data["ids"], data["metadatas"]))
        self.count = len(self.documents)
        if not self.count:
            raise RuntimeError("같은 모델로 저장한 기본 필기가 없습니다. STEP 13을 확인하세요.")
        self.bm25 = BM25(self.documents)
        self.model = None

    def vector_search(self, question):
        if self.notes.configuration["hnsw"]["space"] != "l2":
            raise RuntimeError("STEP 13의 L2 거리 설정을 확인하세요.")
        if self.model is None:
            self.model = LocalE5()
        vector, _ = self.model.embed(question, query=True)
        result = self.notes.query(
            query_embeddings=[vector], n_results=self.count,
            where=self.where, include=["distances"],
        )
        # 단위 벡터에서는 제곱 L2 거리 = 2 - 2 * 코사인 유사도
        return {key: 1 - distance / 2 for key, distance in
                zip(result["ids"][0], result["distances"][0])}

    def search(self, question, top_k=3, mode="hybrid"):
        """검색 모드별 순위와 점수, 전체 본문, 출처를 반환한다."""
        question = question.strip()
        if not question or top_k < 1 or mode not in MODES:
            raise ValueError("질문, 검색 건수, 검색 모드를 확인하세요.")

        vector = {} if mode == "bm25" else self.vector_search(question)
        keyword = {} if mode == "vector" else self.bm25.search(question)
        if mode == "vector":
            ranking = vector
        elif mode == "bm25":
            ranking = keyword
        else:
            ranking = fuse(vector, keyword)

        keys = practice_ids(ranking, self.metadata) if mode == "practice" else ranking
        return [
            {
                "id": key, "mode": mode, "score": ranking[key],
                "similarity": vector.get(key), "bm25": keyword.get(key, 0.0),
                "document": self.documents[key], "metadata": self.metadata[key],
            }
            for key in list(keys)[:top_k]
        ]


def show_results(hits, full=False):
    if not hits:
        print("조건에 맞는 결과가 없습니다. 질문을 바꾸거나 hybrid 모드를 사용하세요.")
    for rank, hit in enumerate(hits, start=1):
        meta = hit["metadata"]
        title = " > ".join(filter(None, [meta["section"], meta["subtitle"]]))
        label = {"vector": "코사인 유사도", "bm25": "BM25"}.get(hit["mode"], "RRF")
        kind = "코드 포함" if meta["has_code"] else "설명"
        print(f"\n{rank}위 | {label} {hit['score']:.4f} | {meta['date']} | {kind}")
        print(f"{title.replace('**', '')} | 조각 {meta['part']}")
        # STEP 11에서 붙인 단원명은 위에서 표시했으므로 본문에서 한 번만 뺀다.
        _, _, body = hit["document"].partition("\n\n")
        body = body or hit["document"]
        preview = " ".join(body.split())
        print(body if full else preview[:180] + ("…" if len(preview) > 180 else ""))
        print(f"출처  {meta.get('notion_url') or meta['source']}")


def main():
    parser = argparse.ArgumentParser(description="노션 필기 유사도 검색")
    parser.add_argument("question", nargs="?", help="생략하면 연속 검색")
    parser.add_argument("--mode", choices=MODES, default="hybrid", help="기본값은 hybrid")
    parser.add_argument("--full", action="store_true", help="검색된 조각의 본문 전체 표시")
    args = parser.parse_args()

    try:
        engine = NoteSearch()
        if args.question is not None:
            show_results(engine.search(args.question, mode=args.mode), args.full)
            return

        print(f"[{args.mode}] 관련 필기를 최대 3건 표시합니다. 빈 줄을 입력하면 종료합니다.")
        while question := input("\n질문 > ").strip():
            show_results(engine.search(question, mode=args.mode), args.full)
    except (EOFError, KeyboardInterrupt):
        print()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
