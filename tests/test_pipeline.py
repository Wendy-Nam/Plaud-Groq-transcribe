"""오프라인 단위 테스트 (네트워크·API 키 불필요).  실행: python3 -m unittest -v"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import groq_transcribe as gt  # noqa: E402
import plaud_sync as ps  # noqa: E402


class FakeResp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def http_error(code, body=b""):
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(body))


class GroqTests(unittest.TestCase):
    def test_load_dotenv_does_not_override(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, ".env")
            with open(p, "w") as f:
                f.write('# c\nexport T_A="1"\nT_B=two\nT_C=\'x=y\'\n')
            with mock.patch.dict(os.environ, {"T_B": "keep"}):
                gt.load_dotenv(p)
                self.assertEqual(os.environ["T_A"], "1")
                self.assertEqual(os.environ["T_B"], "keep")
                self.assertEqual(os.environ["T_C"], "x=y")
            for k in ("T_A", "T_C"):
                os.environ.pop(k, None)

    def test_multipart(self):
        b, body = gt.build_multipart([("model", "m")], 'a"b.mp3', b"DATA", "audio/mpeg")
        self.assertIn(b'name="model"\r\n\r\nm\r\n', body)
        self.assertIn(b'filename="a_b.mp3"', body)
        self.assertTrue(body.endswith(f"\r\n--{b}--\r\n".encode()))

    def test_retry_then_success(self):
        calls = []

        def fake(req, timeout):
            calls.append(req)
            if len(calls) == 1:
                raise http_error(503)
            if len(calls) == 2:
                raise http_error(400, b'{"error":{"message":"file is empty"}}')
            return FakeResp(b'{"text":"hello"}')

        with mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            self.assertEqual(gt.transcribe_bytes(b"x", "a.mp3", "k", log=lambda m: None), "hello")
        self.assertEqual(len(calls), 3)
        self.assertIn(b'name="language"', calls[0].data)

    def test_no_retry_on_auth_error(self):
        calls = []

        def fake(req, timeout):
            calls.append(1)
            raise http_error(401, b"bad key")

        with mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep"):
            with self.assertRaises(RuntimeError) as cm:
                gt.transcribe_bytes(b"x", "a.mp3", "k", log=lambda m: None)
        self.assertEqual(len(calls), 1)
        self.assertIn("bad key", str(cm.exception))

    def test_auto_language_omits_field(self):
        seen = {}

        def fake(req, timeout):
            seen["d"] = req.data
            return FakeResp(b'{"text":"t"}')

        with mock.patch("urllib.request.urlopen", fake):
            gt.transcribe_bytes(b"x", "a.m4a", "k", language="auto")
        self.assertNotIn(b'name="language"', seen["d"])
        self.assertIn(b"Content-Type: audio/", seen["d"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg 없음")
    def test_large_file_is_split(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "long.mp3")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=5",
                            "-c:a", "libmp3lame", src], check=True)
            texts = iter(["one", "two", "three", "four", "five", "six"])
            with mock.patch.object(gt, "MAX_SINGLE_MB", 0), mock.patch.object(gt, "CHUNK_SECONDS", 2), \
                    mock.patch.object(gt, "transcribe_bytes", lambda *a, **k: next(texts)):
                out = gt.transcribe_file(src, "k", log=lambda m: None)
            self.assertEqual(out, "one\n\ntwo\n\nthree")

    def test_cli_skips_existing_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            audio = os.path.join(d, "a.mp3")
            with open(audio, "wb") as f:
                f.write(b"ID3....")
            outp = os.path.join(d, "a.txt")
            with mock.patch.dict(os.environ, {"GROQ_API_KEY": "k"}), \
                    mock.patch.object(gt, "transcribe_file", return_value="텍스트"):
                self.assertEqual(gt.main([audio, "-o", outp]), 0)
                self.assertEqual(read(outp), "텍스트")
                self.assertEqual(gt.main([os.path.join(d, "missing.mp3")]), 1)


class PlaudTests(unittest.TestCase):
    def test_audio_ext(self):
        self.assertEqual(ps.audio_ext(b"ID3\x04"), ".mp3")
        self.assertEqual(ps.audio_ext(b"OggS\x00"), ".ogg")
        self.assertEqual(ps.audio_ext(b"\x00\x00\x00\x20ftypM4A "), ".m4a")
        with self.assertRaises(RuntimeError):
            ps.audio_ext(b"<?xml version='1.0'?><Error>")

    def test_helpers(self):
        self.assertEqual(ps.fmt_dur(0), "?")
        self.assertEqual(ps.fmt_dur(5 * 60000), "5분")
        self.assertEqual(ps.fmt_dur(125 * 60000), "2시간 5분")
        self.assertEqual(ps.safe_name("회의: 1/2 ??"), "회의-1-2")
        self.assertEqual(ps.safe_name("???"), "plaud")
        self.assertEqual(ps.parse_json_obj('```json\n{"a": 1}\n```'), {"a": 1})

    def test_note_and_summary(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, "OUTPUT_DIR", d):
            meta = {"id": "abcdef123456", "name": 'Kickoff: "Q1"', "start_at": "2026-01-02T01:00:00Z",
                    "duration": 3_600_000}
            note = ps.write_note(meta, "본문", "/a/b.mp3", "m")
            self.assertTrue(os.path.basename(note).startswith("2026-01-02_Kickoff-Q1_123456"))
            text = read(note)
            self.assertIn('title: "Kickoff: \\"Q1\\""', text)
            sm = {"kind": "회의", "summary": ["요점"], "decisions": ["결정"],
                  "todos": [{"task": "보고서", "owner": "", "due": "금요일"}]}
            ps.apply_summary(note, sm)
            text = read(note)
            self.assertIn("summarized: true", text)
            self.assertLess(text.index("## 요약"), text.index("## 전사본"))
            self.assertIn("- [ ] 보고서 (기한 금요일)", text)
            ev = ps.build_event(("n", "1시간 0분", 2, meta["id"], note, "본문"), sm)
            self.assertEqual(ev["priority"], "high")

    def test_sales_md(self):
        sm = {"summary": ["s"], "todos": [], "sales": {"customer": "A사", "stage": "견적"}}
        md = ps.summary_md(sm)
        self.assertIn("### 1. 고객 개요", md)
        self.assertIn("- (정해진 액션 없음)", md)

    def test_check_and_mark_seen(self):
        files = [{"id": "f1", "name": "one", "created_at": "2026-01-01T00:00"},
                 {"id": "f2", "name": "two", "created_at": "2026-01-02T00:00"}]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(ps, "STATE_PATH", os.path.join(d, "s.json")), \
                mock.patch.object(ps, "STATE_DIR", d), mock.patch.object(ps, "LOG_PATH", os.path.join(d, "l")), \
                mock.patch.object(ps, "ensure_token", return_value={"access_token": "t"}), \
                mock.patch.object(ps, "list_files", return_value=files), \
                mock.patch.object(ps, "out") as out:
            self.assertEqual(ps.main(["--check"]), 0)
            self.assertIn("신규 2건", out.call_args_list[0].args[0])
            ps.main(["--mark-seen"])
            self.assertEqual(set(json.loads(read(os.path.join(d, "s.json")))["done"]), {"f1", "f2"})
            ps.main(["--dry-run"])
            self.assertEqual(out.call_args.args[0], "신규 0건 (전사 안 함)")

    def test_inbox_disabled_by_default(self):
        with mock.patch.object(ps, "INBOX_URL", ""), mock.patch("urllib.request.urlopen") as u:
            self.assertFalse(ps.post_inbox({"id": "x"}))
            u.assert_not_called()

    def test_notes_desk_delegates_to_installed_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / "app with spaces"
            script = app / "scripts" / "plaud_sync.py"
            script.parent.mkdir(parents=True)
            token = root / "oauth.json"
            token.touch()
            capture = root / "child.json"
            script.write_text(
                "import json, os, sys\n"
                "with open(os.environ['TEST_CAPTURE'], 'w') as result:\n"
                "    json.dump({'args': sys.argv[1:], 'python': sys.executable, "
                "'env': {k: os.environ.get(k) for k in os.environ['TEST_FIELDS'].split()}}, result)\n"
                "raise SystemExit(7)\n",
                encoding="utf-8",
            )
            env = {
                "NOTES_DESK_APP_DIR": str(app), "NOTES_DESK_INBOX_DIR": str(root / "desk-inbox"),
                "PLAUD_STATE_DIR": str(root / "state"), "PLAUD_TOKEN_PATH": str(token),
                "PLAUD_OUTPUT_DIR": str(root / "previous-inbox"), "PLAUD_AUDIO_DIR": str(root / "audio"),
                "TEST_CAPTURE": str(capture),
            }
            expected = {key: value for key, value in env.items() if key != "TEST_CAPTURE"} | {
                "NOTES_DESK_AUDIO_DIR": env["PLAUD_AUDIO_DIR"], "PLAUD_GROQ_MODEL": "model-x",
            }
            env["TEST_FIELDS"] = " ".join(expected)
            result = subprocess.run(
                [sys.executable, ps.__file__, "--notes-desk", "--dry-run", "--retry-all", "--limit=2", "--model", "model-x"],
                cwd=root, env=env, capture_output=True,
            )
            self.assertEqual(result.returncode, 7, result.stderr)
            child = json.loads(capture.read_text(encoding="utf-8"))
            self.assertEqual(child["python"], sys.executable)
            self.assertEqual(child["args"], ["--dry-run", "--retry-all", "--limit", "2"])
            self.assertEqual(child["env"], expected)

    def test_notes_desk_requires_install_and_rejects_incompatible_flags(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.dict(os.environ, {"NOTES_DESK_APP_DIR": directory}), \
                mock.patch.object(ps.subprocess, "run") as child, \
                mock.patch.object(ps, "ensure_token") as token, \
                mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(ps.main(["--notes-desk", "--check"]), 2)
            for flags in (["--no-summary"], ["--limit", "0"]):
                with self.assertRaises(SystemExit) as error:
                    ps.main(["--notes-desk", *flags])
                self.assertEqual(error.exception.code, 2)
            token.assert_not_called()
            child.assert_not_called()


if __name__ == "__main__":
    unittest.main()
