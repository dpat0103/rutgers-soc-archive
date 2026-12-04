import gzip
import json
import tempfile
import unittest
from pathlib import Path

import archive
from archive import Response, archive_one, key_for

COURSES = [{"courseString": "01:198:111", "sections": [{"index": "10001"}, {"index": "10002"}]}]


def server(body: bytes, status: int = 200, etag: str | None = "abc"):
    return lambda url: Response(status, body, etag)


class ArchiveOneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.manifest = {"files": {}}

    def tearDown(self):
        self.tmp.cleanup()

    def fetch(self, body, **kwargs):
        return archive_one(self.manifest, "NB", 2026, 9, server(body, **kwargs), self.data)

    def test_key_sorts_terms_in_calendar_order(self):
        keys = [key_for("NB", 2026, t) for t in (9, 0, 7, 1)]
        self.assertEqual(sorted(keys), [key_for("NB", 2026, t) for t in (0, 1, 7, 9)])

    def test_new_file_is_stored_exactly_as_sent(self):
        sent = gzip.compress(json.dumps(COURSES).encode())
        self.assertEqual(self.fetch(sent), "new")
        entry = self.manifest["files"]["NB/2026-9-fall"]
        self.assertEqual((self.data / "NB/2026-9-fall.json.gz").read_bytes(), sent)
        self.assertEqual((entry["courses"], entry["sections"], entry["etag"]), (1, 2, "abc"))

    def test_plain_json_is_compressed_before_storing(self):
        self.assertEqual(self.fetch(json.dumps(COURSES).encode()), "new")
        stored = (self.data / "NB/2026-9-fall.json.gz").read_bytes()
        self.assertEqual(json.loads(gzip.decompress(stored)), COURSES)

    def test_same_content_is_not_rewritten(self):
        self.fetch(gzip.compress(json.dumps(COURSES).encode()))
        before = dict(self.manifest["files"]["NB/2026-9-fall"])
        # Different gzip bytes, same JSON: still unchanged.
        self.assertEqual(self.fetch(gzip.compress(json.dumps(COURSES).encode(), mtime=5)), "unchanged")
        self.assertEqual(self.manifest["files"]["NB/2026-9-fall"], before)

    def test_changed_content_replaces_file_and_keeps_first_fetch_time(self):
        self.fetch(json.dumps(COURSES).encode())
        first = self.manifest["files"]["NB/2026-9-fall"]["first_fetched_at"]
        changed = COURSES + [{"courseString": "01:198:112", "sections": []}]
        self.assertEqual(self.fetch(json.dumps(changed).encode()), "updated")
        entry = self.manifest["files"]["NB/2026-9-fall"]
        self.assertEqual((entry["courses"], entry["first_fetched_at"]), (2, first))

    def test_empty_term_is_not_saved(self):
        self.assertEqual(self.fetch(b"[]"), "not published")
        self.assertEqual(self.manifest["files"], {})

    def test_term_that_disappears_upstream_is_kept_and_marked(self):
        self.fetch(json.dumps(COURSES).encode())
        self.assertEqual(self.fetch(b"[]"), "gone upstream (kept)")
        self.assertIn("upstream_missing_since", self.manifest["files"]["NB/2026-9-fall"])
        self.assertTrue((self.data / "NB/2026-9-fall.json.gz").exists())
        self.assertEqual(self.fetch(json.dumps(COURSES).encode()), "unchanged")
        self.assertNotIn("upstream_missing_since", self.manifest["files"]["NB/2026-9-fall"])

    def test_http_error_changes_nothing(self):
        self.fetch(json.dumps(COURSES).encode())
        before = json.dumps(self.manifest, sort_keys=True)
        self.assertEqual(self.fetch(b"", status=503), "error 503")
        self.assertEqual(json.dumps(self.manifest, sort_keys=True), before)


class VerifyTests(unittest.TestCase):
    def test_verify_flags_a_corrupted_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {"files": {}}
            archive_one(manifest, "NB", 2026, 9, server(json.dumps(COURSES).encode()), root / "data")
            original = archive.MANIFEST
            archive.MANIFEST = root / "manifest.json"
            try:
                archive.save_manifest(manifest)
                self.assertEqual(archive.verify(root / "data"), 0)
                (root / "data/NB/2026-9-fall.json.gz").write_bytes(gzip.compress(b"[]"))
                self.assertEqual(archive.verify(root / "data"), 1)
            finally:
                archive.MANIFEST = original


if __name__ == "__main__":
    unittest.main()
