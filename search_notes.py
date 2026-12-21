"""STEP 14. 질문과 의미가 가까운 기본 필기를 로컬 ChromaDB에서 찾는다."""
import argparse

from embed_records import LocalE5, STORAGE, VERSION
import chromadb
from chromadb.errors import NotFoundError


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

        self.count = self.notes.count()
        if not self.count:
            raise RuntimeError("저장된 필기가 없습니다. embed_records.py를 먼저 실행하세요.")
        if self.notes.configuration["hnsw"]["space"] != "l2":
            raise RuntimeError("STEP 13의 L2 거리 설정을 확인하세요.")
        self.model = LocalE5()

    def search(self, question, top_k=3):
        """순위별로 유사도, 전체 검색용 본문, 출처 메타데이터를 반환한다."""
        if not question.strip() or top_k < 1:
            raise ValueError("질문을 입력하고 검색 건수는 1 이상으로 지정하세요.")

        # 필기와 같은 모델을 쓰되, 질문에는 query 접두어를 붙인다.
        vector, _ = self.model.embed(question.strip(), query=True)
        result = self.notes.query(
            query_embeddings=[vector],
            n_results=min(top_k, self.count),
            where={"$and": [{"group": "기본"}, {"embedding_version": VERSION}]},
            include=["documents", "metadatas", "distances"],
        )

        # 질문이 한 개여서 각 결과의 첫 번째 목록을 사용한다.
        hits = []
        for i, key in enumerate(result["ids"][0]):
            # 단위 벡터에서는 제곱 L2 거리 = 2 - 2 * 코사인 유사도
            distance = result["distances"][0][i]
            hits.append({
                "id": key,
                "similarity": 1 - distance / 2,
                "document": result["documents"][0][i],
                "metadata": result["metadatas"][0][i],
            })
        return hits


def show_results(hits, full=False):
    if not hits:
        print("현재 모델과 일치하는 기본 필기가 없습니다. STEP 13을 확인하세요.")
    for rank, hit in enumerate(hits, start=1):
        meta = hit["metadata"]
        title = " > ".join(filter(None, [meta["section"], meta["subtitle"]]))
        print(f"\n{rank}위 | 코사인 유사도 {hit['similarity']:.4f} | {meta['date']}")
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
    parser.add_argument("--full", action="store_true", help="검색된 조각의 본문 전체 표시")
    args = parser.parse_args()

    try:
        engine = NoteSearch()
        if args.question is not None:
            show_results(engine.search(args.question), args.full)
            return

        print("관련 필기 상위 3건을 표시합니다. 빈 줄을 입력하면 종료합니다.")
        while question := input("\n질문 > ").strip():
            show_results(engine.search(question), args.full)
    except (EOFError, KeyboardInterrupt):
        print()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
