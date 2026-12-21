"""저장된 개인 자료 없이 이름과 학습 범위를 판정하는 규칙을 점검한다."""
import unittest

from task.step_15_13_relevance.relevance import vocabulary
from task.step_15_14_scope.scope import ScopeIndex


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fence = chr(96) * 3
        docs = {"a": f"KnownKit 이미지 회전\n{fence}python\npic.rotate(x)\n{fence}",
                "b": "AlphaModel 학습과 예측, 중앙값, 평균, 벡터 거리",
                "c": "BetaModel 비교, 임베딩 방식"}
        cls.scope = ScopeIndex(docs, vocabulary(docs))

    def test_identifiers(self):
        for q in ("변수 이름이 UserSamples야. 평균을 계산해줘.",
                  "UserSamples라는 변수에서 평균을 구해줘.",
                  "입력값은 UserSamples, 평균을 계산해줘."):
            _, query, _, gaps, names = self.scope.prepare(q, True)
            self.assertEqual(names, ["UserSamples"])
            self.assertNotIn("UserSamples", query)
            self.assertFalse(gaps)

    def test_unknown_call_on_known_library(self):
        self.assertEqual(self.scope.unknown("pic.rotate()"), [])
        self.assertIn("pic.smooth", self.scope.unknown("pic.smooth()"))
        self.assertIn("smooth", self.scope.unknown("smooth()"))

    def test_multiple_steps(self):
        _, query, usable, gaps, _ = self.scope.prepare(
            "KnownKit에서 이미지 회전을 적용하고 RemoteBox에 전송해줘.", True)
        self.assertEqual(len(usable), 1)
        self.assertIn("이미지", query)
        self.assertNotIn("RemoteBox", query)
        self.assertIn("RemoteBox", next(iter(gaps.values())))

    def test_comparison_order(self):
        for q in ("AlphaModel과 NewModel의 차이를 설명해줘.",
                  "NewModel과 AlphaModel의 차이를 설명해줘."):
            kind, query, _, gaps, _ = self.scope.prepare(q, True)
            self.assertEqual(kind, "concept")
            self.assertIn("AlphaModel", query)
            self.assertNotIn("NewModel", query)
            self.assertIn("NewModel", gaps)

    def test_known_and_absent(self):
        for q in ("AlphaModel과 BetaModel의 차이는 뭐야?", "평균과 중앙값의 차이를 설명해줘."):
            _, query, _, gaps, _ = self.scope.prepare(q, True)
            self.assertEqual(query, q)
            self.assertFalse(gaps)
        _, query, _, gaps, _ = self.scope.prepare("FreshKit과 NewKit을 비교해줘.", True)
        self.assertFalse(query)
        self.assertTrue(gaps)

    def test_korean_pair(self):
        _, query, _, gaps, _ = self.scope.prepare("벡터 거리와 가상의척도 거리의 차이가 뭐야?", True)
        self.assertIn("벡터 거리", query)
        self.assertIn("가상의척도 거리", gaps)

    def test_undecomposed(self):
        _, query, _, gaps, _ = self.scope.prepare("AlphaModel과 NewModel을 비교해줘.", False)
        self.assertFalse(query)
        self.assertTrue(gaps)
