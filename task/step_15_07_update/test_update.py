"""실제 Notion과 실습 DB에 연결하지 않고 임시 저장소에서 갱신을 검증한다."""
import json
import sys
import subprocess
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from task.step_15_01_03_collect import check_notion, collect_notion as raw, notion_api
from task.step_15_04_clean import clean_notion
from task.step_15_05_embed import embed_notion as db
from task.step_15_06_catalog import catalog_notion
from task.step_15_07_update import update_notion as updater


class MockUpdate(unittest.TestCase):
    def test_interval(self):
        with patch.object(updater, "update", side_effect=[RuntimeError("실패"), None]) as call, \
                patch.object(updater.time, "sleep", side_effect=[None, KeyboardInterrupt]) as sleep:
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()), self.assertRaises(KeyboardInterrupt):
                updater.run("mock", minutes=30)
            self.assertEqual(call.call_count, 2)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [1800, 1800])

    def test_exit_code(self):
        def partial(token, *, preview, held):
            held.append("A | 휴지통")

        for effect, code, text in ((None, 0, ""), (partial, 3, "[!] 보류 | A | 휴지통\n"),
                                   (RuntimeError("실패"), 1, "[!] 갱신 중단 | 실패\n"),
                                   (OSError("비공개 정보"), 1, "[!] 갱신 중단 | OSError\n")):
            with patch.object(updater, "update", side_effect=effect), \
                    redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
                self.assertEqual(updater.run("mock"), code)
            self.assertEqual(err.getvalue(), text)

    def test_study_dates(self):
        for title, dates in {
            "2026년 12월 23일(수)": ["2026-12-23"],
            "2026년 12월 07일(월) ~ 08일(화)": ["2026-12-07", "2026-12-08"],
            "2026년 12월 31일(목) ~ 2027년 1월 4일(월)": ["2026-12-31", "2027-01-04"],
            "2026년 1월 2일(금) 주제 | 개념, 코드": ["2026-01-02"],
            "2026년 13월 40일": [],
            "주제별 정리": [],
        }.items():
            self.assertEqual(check_notion.study_dates(title), dates)

    def test_find_pages(self):
        root, toggle, a, b, trash = (c * 32 for c in "01234")

        def child(key, title, **extra):
            return {"id": key, "type": "child_page", "has_children": True,
                    "child_page": {"title": title}, **extra}

        replies = {
            (root, None): {"results": [child(a, "A"), {"id": toggle, "type": "toggle", "has_children": True}],
                           "has_more": True, "next_cursor": "next"},
            (root, "next"): {"results": [child(trash, "T", in_trash=True), child("5" * 32, " ")],
                             "has_more": False, "next_cursor": None},
            (toggle, None): {"results": [child(b, "B")], "has_more": False, "next_cursor": None},
        }
        # 하위 페이지의 내부는 조회하지 않으므로 replies에 없는 요청은 실패한다.
        with patch.object(check_notion, "get_object",
                          lambda kind, key, token, cursor=None: replies[key, cursor]), patch("time.sleep"):
            self.assertEqual(check_notion.find_pages(root, "mock"), {a: "A", b: "B"})
        with patch.object(check_notion, "get_object", return_value=None), patch("time.sleep"):
            with self.assertRaises(ValueError):
                check_notion.find_pages(root, "mock")

    def test_korean_path(self):
        write = ("import sys, json, numpy as np, chromadb; "
                 "v = np.random.default_rng(0).normal(size=(1200, 384)).tolist(); "
                 "c = chromadb.PersistentClient(path=sys.argv[1]).create_collection('test', "
                 "embedding_function=None, configuration={'hnsw': json.loads(sys.argv[2])}); "
                 "c.add(ids=[str(i) for i in range(1200)], embeddings=v); c.get(include=['embeddings'])")
        with TemporaryDirectory(prefix="한글-") as directory:
            for name, config in (("default", {"space": "cosine"}), ("fixed", db.HNSW)):
                path = Path(directory) / name
                subprocess.run([sys.executable, "-X", "utf8", "-c", write, str(path), json.dumps(config)],
                               check=True)
                if name == "fixed":
                    updater.reopen(path, "test", 1200)
                elif sys.platform == "win32":
                    with self.assertRaises(RuntimeError):
                        updater.reopen(path, "test", 1200)

    def test_pipeline(self):
        # Windows에서 Chroma가 연 파일을 프로세스 종료 후 정리한다.
        db.STORAGE.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=db.STORAGE, prefix="test-") as directory:
            subprocess.run([sys.executable, __file__, "--worker", directory], check=True)

    def pipeline(self, base):
        with ExitStack() as stack:
            storage = base / "storage"
            snapshots = base / "data" / "Object Store"
            output = base / "data" / "processed_notion"
            for mod, name, value in (
                (raw, "BASE", base), (raw, "SNAPSHOTS", snapshots),
                (clean_notion, "BASE", base), (clean_notion, "OUTPUT", output),
                (db, "STORAGE", storage), (db, "OUTPUT", output),
                (catalog_notion, "BASE", base), (catalog_notion, "STORAGE", storage),
                (catalog_notion, "SNAPSHOTS", snapshots), (catalog_notion, "OUTPUT", output),
            ):
                stack.enter_context(patch.object(mod, name, value))
            tokenizer = clean_notion.Tokenizer.from_file(str(clean_notion.TOKENIZER)).compile()
            for mod in (clean_notion, catalog_notion):
                mock = stack.enter_context(patch.object(mod, "Tokenizer"))
                mock.from_file.return_value.compile.return_value = tokenizer
            stack.enter_context(patch("time.sleep"))
            stack.enter_context(patch("socket.socket.connect", side_effect=AssertionError("network")))
            root, a, b = ("0"*32, "1"*32, "2"*32)
            titles = {a: "A", b: "B"}
            pages = {key: {"title": t, "dates": [f"2000-01-0{i}"]}
                     for i, (key, t) in enumerate(titles.items(), 1)}
            listing = base / "approved_pages.json"
            excluded = "9" * 32
            raw.write(listing, {"root_id": root, "pages": [{"id": k, **v} for k, v in pages.items()],
                                "approved_count": 2, "excluded_ids": [excluded]})
            for module in (check_notion, raw):
                stack.enter_context(patch.object(module, "LIST", listing))
            live = dict(titles)
            stack.enter_context(patch.object(check_notion, "find_pages", lambda *args: dict(live)))
            edits = {a: "v1", b: "v1"}
            bodies = {a: "### A\nfirst paragraph", b: "### B\nsecond paragraph"}
            trashed, reads = set(), []

            def get(kind, key, token):
                self.assertIn(key, titles)
                if kind == "pages":
                    return {"object": "page", "id": key, "in_trash": key in trashed,
                            "properties": {"title": {"title": [{"plain_text": titles[key]}]}},
                            "parent": {"type": "page_id", "page_id": root},
                            "last_edited_time": edits[key]}
                self.assertEqual(kind, "markdown")
                reads.append(key)
                return {"object": "page_markdown", "id": key, "markdown": bodies[key],
                        "truncated": False, "unknown_block_ids": []}

            stack.enter_context(patch.object(check_notion, "get_object", get))
            stack.enter_context(patch.object(notion_api, "get_object", get))
            initial = snapshots / "20000101T000000000000Z"
            initial.mkdir(parents=True)
            rows = [raw.save_page(initial, k, pages[k], bodies[k], {}, {"access_last_edited_time": "v1"})
                    for k in titles]
            raw.write(initial / "manifest.json", {"pages": rows})
            clean_notion.clean(initial)
            name, selected = db.load_records(initial)
            client = db.chromadb.PersistentClient(path=str(storage / "Vector Database"))
            if hasattr(client, "close"):
                stack.callback(client.close)
            notes = client.create_collection(name, embedding_function=None,
                                             configuration={"hnsw": {"space": "cosine"}})
            db.add_missing(notes, selected, list(selected))
            updater.sync(initial)
            updater.update("mock", preview=True)
            self.assertEqual(reads, [])
            self.assertEqual(updater.update("mock"), (2, 0))
            self.assertEqual(reads, [a, b])
            reads.clear()
            updater.update("mock")
            self.assertEqual(reads, [])
            edits[a] = "v2"
            bodies[a] += "\nmore detail"
            self.assertEqual(updater.update("mock"), (1, 1))
            self.assertEqual(reads, [a])
            current = raw.snapshots()
            self.assertEqual(len(current), 3)
            updater.sync(current[-1], verify_only=True)
            reads.clear()
            # 휴지통에 넣은 필기만 보류하고 이전 저장본을 유지한다.
            trashed.add(a)
            held = []
            self.assertIsNone(updater.update("mock", held=held))
            self.assertEqual(held, ["A | 휴지통"])
            trashed.clear()
            self.assertEqual(reads, [])
            with patch.object(check_notion, "get_object", return_value=None):
                with self.assertRaises(ValueError):
                    updater.update("mock")
            approved = listing.read_bytes()
            raw.write(listing, {"root_id": root, "pages": [{"id": a, **pages[a]}], "approved_count": 1})
            with self.assertRaises(ValueError):
                updater.update("mock")
            listing.write_bytes(approved)
            self.assertEqual(reads, [])
            edits[a] = "v3"
            held = []
            with patch.object(updater, "fetch_body", side_effect=RuntimeError("test")):
                self.assertIsNone(updater.update("mock", held=held))
            self.assertEqual(held, ["A | test"])
            self.assertEqual(raw.snapshots(), current)
            self.assertEqual(list(snapshots.glob(".staging-*")), [])
            with patch.object(updater, "index", side_effect=RuntimeError("test")):
                with self.assertRaises(RuntimeError):
                    updater.update("mock")
            self.assertEqual(raw.snapshots(), current)
            fetch = updater.fetch_body

            def concurrent_edit(*args):
                edits[a] = "v4"
                return fetch(*args)

            held = []
            with patch.object(updater, "fetch_body", concurrent_edit):
                self.assertIsNone(updater.update("mock", held=held))
            self.assertEqual(len(held), 1)
            self.assertEqual(raw.snapshots(), current)

            # 새 페이지: 제외 목록, 날짜 없는 페이지, 빈 페이지는 건너뛰고 본문이 있는 페이지만 추가한다.
            edits[a] = "v2"
            c, d = "3" * 32, "4" * 32
            for key, title, body in ((c, "2000년 1월 3일(월)", "### C\nthird paragraph"),
                                     (d, "2000년 1월 4일(화)", "")):
                titles[key] = live[key] = title
                edits[key], bodies[key] = "v1", body
            live[excluded] = "2000년 1월 5일(수)"
            live["5" * 32] = "학습 노트 템플릿"
            reads.clear()
            updater.update("mock", preview=True)
            self.assertEqual(reads, [])
            with patch.object(updater, "index", side_effect=RuntimeError("test")):
                with self.assertRaises(RuntimeError):
                    updater.update("mock")
            self.assertEqual(listing.read_bytes(), approved)
            self.assertEqual(raw.snapshots(), current)
            reused, added = updater.update("mock")
            self.assertEqual((reused, added), (2, 1))
            self.assertEqual(raw.scope(), {**pages, c: {"title": titles[c], "dates": ["2000-01-03"]}})
            self.assertEqual(raw.read(listing)["excluded_ids"], [excluded])
            latest = raw.snapshots()
            self.assertEqual(len(latest), 4)
            updater.sync(latest[-1], verify_only=True)
            self.assertIsNone(updater.update("mock"))
            self.assertEqual(raw.snapshots(), latest)

            # 목록 교체 직후 중단되어도 다음 실행에서 이어서 완료한다.
            bodies[d] = "### D\nfourth paragraph"
            with patch.object(Path, "unlink", side_effect=OSError("test")):
                with self.assertRaises(OSError):
                    updater.update("mock")
            self.assertEqual(raw.snapshots(), latest)
            self.assertIn(d, raw.scope())
            self.assertEqual(updater.update("mock"), (3, 1))
            # 제목의 날짜를 고치면 따라가고, 본문이 잘못된 다른 필기는 이전 내용으로 보류한다.
            titles[c] = live[c] = "2000년 01월 03일(월) ~ 04일(화)"
            edits[a] = "v5"
            bodies[a] = "### A\n```python\nunclosed"
            held = []
            self.assertEqual(updater.update("mock", held=held), (4, 0))
            self.assertEqual(len(held), 1)
            self.assertTrue(held[0].startswith("A | "))
            self.assertEqual(raw.scope()[c], {"title": titles[c], "dates": ["2000-01-03", "2000-01-04"]})
            _, renamed = db.load_records(raw.snapshots()[-1])
            self.assertEqual({m["date_end"] for _, m in renamed.values() if m["page_id"] == c}, {"2000-01-04"})
            # 날짜가 사라진 제목은 따라가지 않는다.
            titles[c] = live[c] = "이름 없는 메모"
            edits[a] = "v2"
            held = []
            self.assertIsNone(updater.update("mock", held=held))
            self.assertEqual(held, ["2000년 01월 03일(월) ~ 04일(화) | 제목 확인 필요"])

            # 새 컬렉션을 쓴 프로세스에서 이전 것을 다시 읽으면 Chroma가 가끔 실패하므로 새로 연다.
            raw.verify(initial, pages)
            updater.reopen(storage / "Vector Database", name, 2)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        MockUpdate().pipeline(Path(sys.argv[2]))
    else:
        unittest.main()
