"""STEP 15. 관련 필기와 실습 코드를 출처와 연결해 한 번에 검색한다."""
import argparse
import json
from hashlib import sha256

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_14_15_search.build_catalog import open_notes, sync_catalog
from task.step_12_13_vectors.embed_records import LocalE5, STORAGE, VERSION, chromadb
from task.step_15_01_03_collect.collect_notion import snapshots, scope, verify
from task.step_14_15_search.retrieval import BM25, fuse, practice_ids
from task.step_15_10_practice.practice import CODE_POOL, PracticeIndex
from task.step_15_12_decomposition.decompose import SUB_POOL, calls_in, merge_hits, plan, split_query
from task.step_15_13_relevance import relevance as policy
from task.step_15_14_scope.scope import ScopeIndex

MODES = ("hybrid", "vector", "bm25", "practice")


def open_notion():
    """최신 검증본으로 고정해 세션 안에서 검색과 출처가 섞이지 않게 한다."""
    directory = STORAGE / "Data Catalog"
    for folder in reversed(snapshots()):
        path = directory / folder.name / "catalog.json"
        if path.is_file() and (path.parent / "report.md").is_file():
            break
    else:
        raise RuntimeError("검증된 Notion 카탈로그가 없습니다. STEP 15-6 또는 --legacy를 확인하세요.")
    verify(folder, scope())
    catalog = json.loads(path.read_text(encoding="utf-8"))
    name = "learning_notes_notion_" + folder.name
    if (catalog["snapshot"] != folder.name or catalog["collection"] != name
            or catalog["embedding_version"] != VERSION or catalog["space"] != "cosine"):
        raise ValueError("저장본과 카탈로그 설정이 일치하지 않습니다.")
    db = STORAGE / "Vector Database"
    if not (db / "chroma.sqlite3").is_file():
        raise RuntimeError("STEP 15-5의 로컬 DB를 먼저 준비하세요.")
    client = chromadb.PersistentClient(path=str(db))
    return client, client.get_collection(name, embedding_function=None), catalog


class NoteSearch:
    def __init__(self, *, legacy=False, rerank=False, independent=True, decompose=True, relevance=True, mixed_scope=True):
        if legacy:
            self.client, self.notes = open_notes()
            self.catalog = None
        else:
            self.client, self.notes, self.catalog = open_notion()
        self.space = self.notes.configuration["hnsw"]["space"]
        if self.space != ("l2" if legacy else "cosine"):
            raise ValueError("컬렉션의 거리 설정을 확인하세요.")
        self.where = {"$and": [{"group": "기본"}, {"embedding_version": VERSION}]}
        data = self.notes.get(where=self.where, include=["documents", "metadatas"])
        self.documents = dict(zip(data["ids"], data["documents"]))
        self.metadata = dict(zip(data["ids"], data["metadatas"]))
        self.count = len(self.documents)
        if not self.count:
            raise RuntimeError("같은 모델로 저장한 기본 필기가 없습니다. STEP 13을 확인하세요.")
        if not legacy:
            entries = self.catalog["records"]
            expected = {k for k, row in entries.items() if row["stored"]}
            if expected != self.documents.keys() or self.notes.count() != self.count:
                raise ValueError("저장된 ID와 카탈로그가 다릅니다.")
            for key, text in self.documents.items():
                row = entries[key]
                if (sha256(text.encode()).hexdigest() != row["text_sha256"]
                        or any(row[k] != v for k, v in self.metadata[key].items()
                               if k != "embedding_version")):
                    raise ValueError("검색 본문 또는 출처가 카탈로그와 다릅니다.")
        self.bm25 = BM25(self.documents)
        self.model = None
        self.reranker = None
        self.rerank = rerank
        self.independent = independent and not legacy
        self.decompose = decompose
        self.relevance = relevance
        self.known = policy.vocabulary(self.documents)
        self.mixed_scope = mixed_scope
        self.scope = ScopeIndex(self.documents, self.known) if self.independent else None
        self.practice = PracticeIndex(self.documents, self.metadata) if not legacy else None

    def load_reranker(self):
        if self.reranker is None:
            from task.step_15_09_rerank.kure import Reranker
            self.reranker = Reranker()
        return self.reranker

    def close(self):
        if self.reranker is not None:
            self.reranker.close()
            self.reranker = None

    def vector_search(self, question):
        if self.model is None:
            self.model = LocalE5()
        vector, _ = self.model.embed(question, query=True)
        result = self.notes.query(
            query_embeddings=[vector], n_results=self.count,
            where=self.where, include=["distances"],
        )
        # 단위 벡터에서는 제곱 L2 거리 = 2 - 2 * 코사인 유사도
        divisor = 2 if self.space == "l2" else 1
        return {key: 1 - distance / divisor for key, distance in
                zip(result["ids"][0], result["distances"][0])}

    def search(self, question, top_k=3, mode="hybrid"):
        """검색 모드별 순위와 점수, 전체 본문, 출처를 반환한다."""
        question = question.strip()
        if not question or top_k < 1 or mode not in MODES:
            raise ValueError("질문, 검색 건수, 검색 모드를 확인하세요.")

        vector = {} if mode == "bm25" else self.vector_search(question)
        hits = self._rank(question, vector, top_k, mode)
        if mode == "practice":
            hits, _, _ = self._expand(question, hits, top_k)
        return hits

    def _rank(self, question, vector, top_k, mode, note_scores=None, pool=None):
        if mode == "practice" and self.independent:
            ranker = self.load_reranker() if self.rerank else None
            return self.practice.search(question, vector, ranker, self.documents,
                                        self.metadata, top_k, note_scores, pool or CODE_POOL)
        keyword = {} if mode == "vector" else self.bm25.search(question)
        if mode == "vector":
            ranking = vector
        elif mode == "bm25":
            ranking = keyword
        else:
            ranking = fuse(vector, keyword)

        ordered = list(ranking)
        scores = {}
        if self.rerank and mode in ("hybrid", "practice"):
            ordered, scores = self.load_reranker().rerank(question, ordered, self.documents)
        keys = practice_ids(ordered, self.metadata) if mode == "practice" else ordered
        return [
            {
                "id": key, "mode": mode, "score": ranking[key], "rerank_score": scores.get(key),
                "similarity": vector.get(key), "bm25": keyword.get(key, 0.0),
                "document": self.documents[key], "metadata": self.metadata[key],
            }
            for key in list(keys)[:top_k]
        ]

    def _expand(self, question, code, limit):
        parts = split_query(question) if self.decompose and self.independent and self.rerank else []
        if not parts:
            return code[:limit], [], []
        branches, extra = [], []
        for part, names, match in plan(parts, code, self.practice.bm25):
            if match is not None:
                branches.append([match])
                continue
            query = " ".join([part, *names])
            extra.append(query)
            hits = self._rank(query, self.vector_search(query), SUB_POOL, "practice", pool=SUB_POOL)
            if names:
                hits.sort(key=lambda h: not calls_in(h["document"], names))
            for hit in hits:
                hit["subquery"] = query
            branches.append(hits)
        if not extra:
            return code[:limit], parts, []
        merged = merge_hits(code, branches, limit)
        # 한 조각이 여러 작업의 1위일 때 중복 제거로 세부 검색의 출처가 사라지지 않게 한다.
        kept = {hit["id"]: hit for hit in merged}
        for part, branch in zip(parts, branches, strict=True):
            if branch and branch[0]["id"] in kept:
                kept[branch[0]["id"]].setdefault("matched_parts", []).append(part)
        return merged, parts, extra

    def build_context(self, question):
        """향후 LLM에 전달할 검색 자료. 로컬 경로와 노션 주소는 카탈로그에 둔다."""
        if self.catalog is None:
            self.catalog = sync_catalog(self.notes)

        question = question.strip()
        if not question:
            raise ValueError("질문을 입력하세요.")
        active = self.relevance and self.independent and self.rerank
        intent, query, usable, blocked = None, question, [], {}
        names = []
        if active and self.mixed_scope:
            intent, query, usable, blocked, names = self.scope.prepare(question, self.decompose)
        elif active:
            intent, query, usable, blocked = policy.prepare(question, self.known, self.decompose)

        hits, code, parts, extra = [], [], [], []
        decision = {}
        if query:
            vector = self.vector_search(query)
            hits = self._rank(query, vector, self.count, "hybrid")
            if self.independent and intent != "concept":
                scores = {h["id"]: h["rerank_score"] for h in hits if h["rerank_score"] is not None}
                code = self._rank(query, vector, 3, "practice", scores)
                code, parts, extra = self._expand(query, code, 3)
        if active:
            hits, code, decision = policy.select(hits[:3], code, intent, usable, blocked, self.practice.bm25)
            if self.mixed_scope:
                decision.update(identifiers=names, retrieval_query=query)
        if self.independent:
            practice = [h["id"] for h in code]
        else:
            practice = list(practice_ids([h["id"] for h in hits], self.metadata))[:3]
        hybrid = [h["id"] for h in hits[:3]]
        evidence = {}
        for key in dict.fromkeys(hybrid + practice):
            entry = self.catalog["records"][key]
            body = self.documents[key].partition("\n\n")[2]
            evidence[key] = {
                "date": entry["date"],
                "section": entry["section"],
                "subtitle": entry["subtitle"],
                "part": entry["part"],
                "has_code": entry["has_code"],
                "body": policy.prose(body) if intent == "concept" else body,
            }
        return {
            **decision,
            "question": question.strip(),
            "hybrid_ids": hybrid,
            "subqueries": parts,
            "extra_queries": extra,
            "practice_ids": practice,
            "evidence": evidence,
        }


def show_context(context, catalog, full=False):
    if "intent" in context:
        print(f"질문 유형 | {policy.INTENTS[context['intent']]} | {policy.LABELS[context['support']]}")
        if context.get("identifiers"):
            print("사용자 지정 이름 | " + ", ".join(context["identifiers"]))
        if context["unknown_terms"]:
            print("저장된 필기에서 확인하지 못한 용어 | " + ", ".join(context["unknown_terms"]))
        if context["missing"]:
            print("근거 확인 필요 | " + " / ".join(context["missing"]))
    if context.get("subqueries"):
        print(f"질문 분해 | 추가 검색 {len(context['extra_queries'])}회 | " + " / ".join(context["subqueries"]))
    hybrid, practice = context["hybrid_ids"], context["practice_ids"]
    print(f"관련 필기 {len(hybrid)}건 | 실습 코드 {len(practice)}건 | 중복 제외 {len(context['evidence'])}건")
    if not practice and hybrid and context.get("intent") != "concept":
        print("관련 실습 코드를 찾지 못했습니다.")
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
        if hit.get("subquery"):
            print(f"세부 검색 | {hit['subquery']}")
        meta = hit["metadata"]
        title = " > ".join(filter(None, [meta["section"], meta["subtitle"]]))
        label = {"vector": "코사인 유사도", "bm25": "BM25"}.get(hit["mode"], "RRF")
        kind = "코드 포함" if meta["has_code"] else "설명"
        if hit.get("rerank_score") is not None:
            label = f"KURE {hit['rerank_score']:.4f} | {label}"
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
    parser.add_argument("--legacy", action="store_true", help="이전 Markdown 컬렉션으로 비교 검색")
    parser.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=None,
                        help="필기 30건과 코드 15건을 각각 재정렬. 통합·실습 검색은 설치 시 자동 사용")
    parser.add_argument("--section-only", action="store_true", help="기존 상위 필기 단원에서만 실습 코드 선택")
    parser.add_argument("--no-decompose", action="store_true", help="복합 질문 분해 끄기")
    parser.add_argument("--no-filter", action="store_true", help="통합 검색에서 STEP 15-13 필터 끄기")
    parser.add_argument("--no-mixed-scope", action="store_true", help="STEP 15-13의 용어 판정 방식 사용")
    args = parser.parse_args()
    if args.rerank and args.mode in ("bm25", "vector"):
        parser.error("--rerank는 context, hybrid, practice에서 사용할 수 있습니다.")
    if args.rerank is None:
        from task.step_15_09_rerank.kure import PYTHON
        from task.step_15_09_rerank.download_model import MODEL_DIR
        args.rerank = (args.mode in ("context", "practice") and not args.legacy
                       and PYTHON.is_file() and (MODEL_DIR / "model.safetensors").is_file())
    engine = None

    try:
        engine = NoteSearch(legacy=args.legacy, rerank=args.rerank, independent=not args.section_only,
                            decompose=not args.no_decompose, relevance=not args.no_filter,
                            mixed_scope=not args.no_mixed_scope)
        print(f"검색 대상 | {'Markdown' if args.legacy else 'Notion'} {engine.count}건")
        if engine.independent and args.mode in ("context", "practice"):
            print(f"실습 코드 별도 검색 | {len(engine.practice.documents)}건")
        if args.rerank:
            print("KURE 재정렬 사용 | 첫 검색에서 모델을 불러옵니다.", flush=True)

        if args.mode == "context" and not args.no_filter and not (engine.independent and args.rerank):
            print("근거 필터 미사용 | KURE와 독립 실습 검색이 필요합니다.")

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
    finally:
        if engine is not None:
            engine.close()


if __name__ == "__main__":
    main()
