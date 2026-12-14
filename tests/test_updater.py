import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from src.utils import updater

PAYLOAD = b"installer" * 100
URL = updater.DOWNLOADS + "v1.2.0/voice-to-text-setup-1.2.0.exe"


class Response(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data)
        self.status = status


def latest(**asset):
    asset = {"name": "voice-to-text-setup-1.2.0.exe", "browser_download_url": URL, "size": len(PAYLOAD),
             "digest": "sha256:" + hashlib.sha256(PAYLOAD).hexdigest(), **asset}
    return Response(json.dumps({"tag_name": "v1.2.0", "assets": [asset]}).encode())


def find(current="1.1.9", **asset):
    with patch("urllib.request.urlopen", return_value=latest(**asset)):
        return updater.newer_release(current)


class UpdaterTests(unittest.TestCase):
    def test_only_a_newer_verifiable_release_of_this_repository_is_offered(self):
        self.assertEqual(find().version, "1.2.0")
        self.assertIsNotNone(find("0.0.999"))
        for current in ("1.2.0", "1.10.0", "not-a-version"):
            self.assertIsNone(find(current), current)
        self.assertIsNone(find(browser_download_url="https://example.com/voice-to-text-setup-1.2.0.exe"))
        self.assertIsNone(find(digest=None))
        self.assertIsNone(find(name="other.exe"))

    def test_no_release_or_offline_is_silent(self):
        for error in (urllib.error.HTTPError(updater.LATEST, 404, "Not Found", {}, None), OSError("offline")):
            with patch("urllib.request.urlopen", side_effect=error):
                self.assertIsNone(updater.newer_release("1.0.0"))

    def test_source_runs_have_no_version(self):
        self.assertIsNone(updater.installed_version())

    def test_download_resumes_and_verifies(self):
        release = find()
        answers = [Response(PAYLOAD[:300]), Response(PAYLOAD[300:], status=206)]
        seen = []
        with tempfile.TemporaryDirectory() as folder, \
                patch("urllib.request.urlopen", side_effect=answers) as urlopen:
            path = updater.download(release, seen.append, folder=folder)
            with open(path, "rb") as result:
                self.assertEqual(result.read(), PAYLOAD)
        self.assertEqual(urlopen.call_args.args[0].get_header("Range"), "bytes=300-")
        self.assertEqual(seen[-1], 100)

    def test_a_file_with_the_wrong_checksum_is_discarded(self):
        release = find()
        with tempfile.TemporaryDirectory() as folder, \
                patch("urllib.request.urlopen", return_value=Response(b"x" * len(PAYLOAD))):
            with self.assertRaisesRegex(RuntimeError, "não confere"):
                updater.download(release, lambda percent: None, folder=folder)
            self.assertEqual(os.listdir(folder), [])

    def test_a_cancelled_attempt_leaves_the_file_of_the_next_one_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            part = os.path.join(folder, "voice-to-text-setup-1.2.0.exe.part")
            with open(part, "wb") as file:
                file.write(PAYLOAD[:300])
            with patch("urllib.request.urlopen", return_value=Response(PAYLOAD)):
                updater.download(find_release(), lambda percent: None,
                                 cancelled=lambda: True, folder=folder)
            self.assertEqual(os.path.getsize(part), 300)

    def test_old_installers_are_removed_and_a_finished_one_is_reused(self):
        release = find()
        with tempfile.TemporaryDirectory() as folder:
            for name in ("voice-to-text-setup-1.0.0.exe", "voice-to-text-setup-1.1.0.exe.part"):
                open(os.path.join(folder, name), "wb").close()
            with open(os.path.join(folder, "voice-to-text-setup-1.2.0.exe"), "wb") as file:
                file.write(PAYLOAD)
            with patch("urllib.request.urlopen") as urlopen:
                updater.download(release, lambda percent: None, folder=folder)
            urlopen.assert_not_called()
            self.assertEqual(os.listdir(folder), ["voice-to-text-setup-1.2.0.exe"])
            updater.remove_installers(up_to=(1, 2, 0), folder=folder)
            self.assertEqual(os.listdir(folder), [])

    def test_a_dead_connection_gives_up(self):
        with tempfile.TemporaryDirectory() as folder, patch("time.sleep"), \
                patch("urllib.request.urlopen", side_effect=OSError("down")):
            with self.assertRaisesRegex(RuntimeError, "parou"):
                updater.download(find_release(), lambda percent: None, folder=folder)


def find_release():
    return updater.Release("1.2.0", URL, "0" * 64, len(PAYLOAD))


if __name__ == "__main__":
    unittest.main()
