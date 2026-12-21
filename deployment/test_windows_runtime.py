"""Portable tests of the installer credential protocol and readiness response."""
from __future__ import annotations

import io
import unittest
from unittest.mock import Mock, patch

import windows_runtime as runtime


class CredentialTests(unittest.TestCase):
    def test_unicode(self):
        value = "Café São José 🔑"
        self.assertEqual(runtime.decode_line(io.BytesIO(
            value.encode("utf-16-le").hex().encode("ascii") + b"\r\n"
        )), value)

    def test_invalid(self):
        for value in (b"not-hex\n", b"aa\n", b"1234", b"0" * 8192 + b"\n"):
            with self.subTest(length=len(value)):
                with self.assertRaises(ValueError):
                    runtime.decode_line(io.BytesIO(value))

    def test_two_frames(self):
        frames = io.BytesIO(b"6100\r\n6200\r\n")
        self.assertEqual(runtime.decode_line(frames), "a")
        self.assertEqual(runtime.decode_line(frames), "b")


class ReadinessTests(unittest.TestCase):
    def health(self, *, status=200, marker=runtime.MARKER, body=b'{"status":"ok"}'):
        response = Mock(status=status)
        response.getheader.return_value = marker
        response.read.return_value = body
        conn = Mock()
        conn.getresponse.return_value = response
        with patch.object(runtime.http.client, "HTTPConnection", return_value=conn):
            result = runtime.healthy()
        conn.close.assert_called_once()
        return result

    def test_distinguishes_managed_server(self):
        self.assertTrue(self.health())
        self.assertFalse(self.health(marker=None))
        self.assertFalse(self.health(status=503))
        self.assertFalse(self.health(body=b"not json"))


if __name__ == "__main__":
    unittest.main()
