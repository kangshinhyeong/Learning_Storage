"""실제 Notion과 실습 DB에 연결하지 않고 임시 저장소에서 갱신을 검증한다."""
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
            stack.enter_context(patch.object(check_notion, "load_scope", return_value=(root, titles)))
            for module in (raw, clean_notion, db):
                stack.enter_context(patch.object(module, "scope", return_value=pages))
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
            trashed.add(a)
            with self.assertRaises(ValueError):
                updater.update("mock")
            trashed.clear()
            self.assertEqual(reads, [])
            with patch.object(check_notion, "get_object", return_value=None):
                with self.assertRaises(ValueError):
                    updater.update("mock")
            with patch.object(check_notion, "load_scope", return_value=(root, {a: "A"})):
                with self.assertRaises(ValueError):
                    updater.update("mock")
            self.assertEqual(reads, [])
            edits[a] = "v3"
            with patch.object(updater, "fetch_body", side_effect=RuntimeError("test")):
                with self.assertRaises(RuntimeError):
                    updater.update("mock")
            self.assertEqual(raw.snapshots(), current)
            with patch.object(updater, "index", side_effect=RuntimeError("test")):
                with self.assertRaises(RuntimeError):
                    updater.update("mock")
            self.assertEqual(raw.snapshots(), current)
            fetch = updater.fetch_body

            def concurrent_edit(*args):
                edits[a] = "v4"
                return fetch(*args)

            with patch.object(updater, "fetch_body", concurrent_edit):
                with self.assertRaises(ValueError):
                    updater.update("mock")
            self.assertEqual(raw.snapshots(), current)
            updater.sync(initial, verify_only=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        MockUpdate().pipeline(Path(sys.argv[2]))
    else:
        unittest.main()
