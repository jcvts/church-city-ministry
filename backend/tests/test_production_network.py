"""Portable tests of private HTTPS identity and origin boundaries."""

import socket
import ssl
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Any

from church_city_kids.production_network import (
    LanBoundary,
    NetworkSettings,
    client_context,
    identity_valid,
    issue_identity,
    load_settings,
    save_settings,
    validate_network,
)


def lan() -> NetworkSettings:
    return NetworkSettings(
        mode="lan",
        address="192.168.50.10",
        network="192.168.50.0/24",
        adapter="01234567-89ab-cdef-0123-456789abcdef",
        identity="a" * 32,
    )


class NetworkTests(unittest.TestCase):
    def test_reject_nonprivate_or_unusable_network(self) -> None:
        for address, subnet in (
            ("127.0.0.1", "127.0.0.0/8"),
            ("8.8.8.8", "8.8.8.0/24"),
            ("192.168.1.9", "192.0.0.0/8"),
            ("192.168.50.0", "192.168.50.0/24"),
            ("192.168.50.255", "192.168.50.0/24"),
            ("192.168.51.2", "192.168.50.0/24"),
            ("169.254.1.2", "169.254.0.0/16"),
            ("192.168.50.10", "192.168.50.10/32"),
            ("::1", "::/64"),
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                validate_network(address, subnet)

    def test_configuration_defaults_and_roundtrip(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(load_settings(root).url, "http://127.0.0.1:8000/")
            save_settings(root, lan())
            self.assertEqual(load_settings(root), lan())
            (root / "network-settings.json").write_text('{"mode":"lan"}')
            with self.assertRaises(ValueError):
                load_settings(root)

    def test_certificate_and_tls(self) -> None:
        with TemporaryDirectory() as directory:
            self.check_tls(Path(directory))

    def check_tls(self, root: Path) -> None:
        settings = lan()
        data, app = root / "data", root / "app"
        issue_identity(data, app, settings)
        self.assertTrue(identity_valid(data, app, settings))
        self.assertEqual(
            {p.name for p in settings.private_dir(data).iterdir()},
            {"server.pem", "server-key.pem"},
        )
        self.assertEqual(
            {p.name for p in settings.public_dir(app).iterdir()},
            {"ChurchCityKids-CA.pem", "ChurchCityKids-CA.cer"},
        )
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        private = settings.private_dir(data)
        server.load_cert_chain(private / "server.pem", private / "server-key.pem")
        trusted = client_context(app, settings)
        for context, hostname, accepted in (
            (trusted, settings.address, True),
            (trusted, "192.168.50.11", False),
            (ssl.create_default_context(), settings.address, False),
        ):
            with self.subTest(hostname=hostname, accepted=accepted):
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    listener.listen()
                    listener.settimeout(5)

                    def respond() -> None:
                        try:
                            conn, _ = listener.accept()
                            with (
                                conn,
                                server.wrap_socket(conn, server_side=True) as tls,
                            ):
                                tls.sendall(b"ok")
                        except OSError:
                            return

                    thread = Thread(target=respond, daemon=True)
                    thread.start()
                    try:
                        with socket.create_connection(
                            listener.getsockname(), timeout=5
                        ) as sock:
                            if accepted:
                                with context.wrap_socket(
                                    sock, server_hostname=hostname
                                ) as tls:
                                    self.assertEqual(tls.recv(2), b"ok")
                            else:
                                with self.assertRaises(ssl.SSLCertVerificationError):
                                    context.wrap_socket(sock, server_hostname=hostname)
                    finally:
                        thread.join(6)
                    self.assertFalse(thread.is_alive())

    def test_lan_boundary(self) -> None:
        async def app(scope: Any, receive: Any, send: Any) -> None:
            return None

        boundary = LanBoundary(app, lan())
        for client, scheme, host, origin, allowed in (
            ("192.168.50.20", "https", "192.168.50.10:8443", "", True),
            (
                "192.168.50.20",
                "https",
                "192.168.50.10:8443",
                "https://192.168.50.10:8443",
                True,
            ),
            ("192.168.51.20", "https", "192.168.50.10:8443", "", False),
            ("192.168.50.20", "http", "192.168.50.10:8443", "", False),
            ("192.168.50.20", "https", "evil.test", "", False),
            (
                "192.168.50.20",
                "https",
                "192.168.50.10:8443",
                "https://evil.test",
                False,
            ),
        ):
            with self.subTest(client=client, host=host, origin=origin):
                headers = [(b"host", host.encode())]
                if origin:
                    headers.append((b"origin", origin.encode()))
                scope = {
                    "type": "http",
                    "scheme": scheme,
                    "client": (client, 12345),
                    "headers": headers,
                }
                self.assertEqual(boundary.allowed(scope), allowed)


if __name__ == "__main__":
    unittest.main()
