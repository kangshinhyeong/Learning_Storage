"""STEP 15. 관련 필기와 실습 코드를 출처와 연결해 한 번에 검색한다."""
import argparse

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_14_15_search.build_catalog import open_notes, sync_catalog
from task.step_12_13_vectors.embed_records import LocalE5, VERSION
from task.step_14_15_search.retrieval import BM25, fuse, practice_ids

MODES = ("hybrid", "vector", "bm25", "practice")


class NoteSearch:
    def __init__(self):
        self.client, self.notes = open_notes()
        self.catalog = None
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

    def build_context(self, question):
        """향후 LLM에 전달할 검색 자료. 로컬 경로와 노션 주소는 카탈로그에 둔다."""
        if self.catalog is None:
            self.catalog = sync_catalog(self.notes)

        # 질문은 한 번만 임베딩한다. 실습 후보도 같은 하이브리드 순위를 이용한다.
        hits = self.search(question, top_k=self.count, mode="hybrid")
        ranking = [hit["id"] for hit in hits]
        hybrid = ranking[:3]
        practice = list(practice_ids(ranking, self.metadata))[:3]
        evidence = {}
        for key in dict.fromkeys(hybrid + practice):
            entry = self.catalog["records"][key]
            evidence[key] = {
                "date": entry["date"],
                "section": entry["section"],
                "subtitle": entry["subtitle"],
                "part": entry["part"],
                "has_code": entry["has_code"],
                "body": self.documents[key].partition("\n\n")[2],
            }
        return {
            "question": question.strip(),
            "hybrid_ids": hybrid,
            "practice_ids": practice,
            "evidence": evidence,
        }


def show_context(context, catalog, full=False):
    hybrid, practice = context["hybrid_ids"], context["practice_ids"]
    print(f"관련 필기 {len(hybrid)}건 | 실습 코드 {len(practice)}건 | 중복 제외 {len(context['evidence'])}건")
    if not practice:
        print("관련 단원에서 코드 블록을 찾지 못했습니다.")
    for key, item in context["evidence"].items():
        source = catalog["records"][key]
        labels = []
        if key in hybrid:
            labels.append(f"필기 {hybrid.index(key) + 1}위")
        if key in practice:
            labels.append(f"실습 {practice.index(key) + 1}위")
        title = " > ".join(filter(None, [item["section"], item["subtitle"]]))
        print(f"\n[{' · '.join(labels)}] {item['date']} | {title.replace('**', '')} | 조각 {item['part']}")
        print_body(item["body"], full)
        print(f"원본  {source['source']} ({source['start_line']}~{source['end_line']}행)")
        if source["notion_url"]:
            print(f"출처  {source['notion_url']}")


def print_body(body, full):
    preview = " ".join(body.split())
    print(body if full else preview[:180] + ("…" if len(preview) > 180 else ""))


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
        print_body(body, full)
        print(f"출처  {meta.get('notion_url') or meta['source']}")


def main():
    parser = argparse.ArgumentParser(description="노션 필기 유사도 검색")
    parser.add_argument("question", nargs="?", help="생략하면 연속 검색")
    parser.add_argument("--mode", choices=("context", *MODES), default="context", help="기본값은 context")
    parser.add_argument("--full", action="store_true", help="검색된 조각의 본문 전체 표시")
    args = parser.parse_args()

    try:
        engine = NoteSearch()
        def run(question):
            if args.mode == "context":
                context = engine.build_context(question)
                show_context(context, engine.catalog, args.full)
            else:
                show_results(engine.search(question, mode=args.mode), args.full)

        if args.question is not None:
            run(args.question)
            return

        print(f"[{args.mode}] 빈 줄을 입력하면 종료합니다.")
        while question := input("\n질문 > ").strip():
            run(question)
    except (EOFError, KeyboardInterrupt):
        print()
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
