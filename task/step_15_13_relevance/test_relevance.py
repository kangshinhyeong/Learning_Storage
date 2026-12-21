"""비공개 문항, DB, 모델 없이 근거 판정과 코드 생략을 점검한다."""
import unittest

from task.step_14_15_search.retrieval import BM25
from task.step_15_13_relevance.relevance import MIN_TOP, prepare, prose, select


def hit(score, text="문서 설명", **kwargs):
    return dict(id="doc", document="제목\n\n" + text, rerank_score=score, **kwargs)


class RelevanceTests(unittest.TestCase):
    def setUp(self):
        self.index = BM25({"doc": "문서 설명"})

    def test_cutoff_and_negative_tail(self):
        for value, expected in ((MIN_TOP, "sufficient"), (MIN_TOP - .01, "none")):
            notes, _, info = select([hit(value), hit(-1)], [], "concept", ["기준"], {}, self.index)
            self.assertEqual(info["support"], expected)
            self.assertEqual(len(notes), int(value >= MIN_TOP))

    def test_no_code(self):
        self.assertEqual(prepare("코드 없이 원리만 설명해줘.", set(), True)[0], "concept")
        fence = chr(96) * 3
        block = fence + "python\nprint(1)\n" + fence
        self.assertEqual(prose("앞\n" + block + "\n뒤"), "앞\n\n뒤")
        self.assertEqual(prose("~~~python\nprint(1)"), "")
        notes, _, info = select([hit(4, block)], [], "concept", ["기준"], {}, self.index)
        self.assertFalse(notes)
        self.assertEqual(info["support"], "none")

    def test_partial_request(self):
        q = "Pandas에서 누락값을 제거하고 UnknownCloud에서 데이터를 저장해줘."
        intent, query, usable, blocked = prepare(q, {"pandas"}, True)
        self.assertEqual(intent, "compound")
        self.assertNotIn("UnknownCloud", query)
        _, _, info = select([hit(4)], [hit(3)], intent, usable, blocked, self.index)
        self.assertEqual(info["support"], "partial")
        self.assertEqual(info["missing"], list(blocked))
        self.assertEqual(info["unknown_terms"], ["UnknownCloud"])

    def test_single_document_multiple_requirements(self):
        parts = ["자료 준비", "결과 표시"]
        shared = hit(4, matched_parts=parts)
        _, _, info = select([], [shared], "compound", parts, {}, self.index)
        self.assertEqual(info["support"], "sufficient")
        self.assertFalse(info["missing"])
        _, _, info = select([], [hit(4, matched_parts=parts[:1])], "compound", parts, {}, self.index)
        self.assertEqual(info["missing"], parts[1:])

    def test_missing_code(self):
        _, _, info = select([hit(4)], [], "practice", ["구현 요청"], {}, self.index)
        self.assertEqual(info["support"], "partial")
        self.assertEqual(info["missing"], ["구현 요청"])

    def test_no_known_task(self):
        intent, query, usable, blocked = prepare("UnknownCloud의 원리는 뭐야?", set(), True)
        self.assertFalse(query)
        _, _, info = select([], [], intent, usable, blocked, self.index)
        self.assertEqual(info["support"], "none")
        self.assertTrue(info["missing"])
