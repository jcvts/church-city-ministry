"""Installed private-network HTTPS. The CA signing key is never persisted."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import ssl
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_PORT = 8000
LAN_PORT = 8443
CONFIG = "network-settings.json"
PUBLIC = "network-public"
PRIVATE_NETWORKS = tuple(
    ipaddress.IPv4Network(value)
    for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def validate_network(address: str, network: str) -> ipaddress.IPv4Network:
    ip = ipaddress.IPv4Address(address)
    subnet = ipaddress.IPv4Network(network, strict=True)
    if not any(subnet.subnet_of(private) for private in PRIVATE_NETWORKS):
        raise ValueError("A subnet inteiramente privada (RFC1918) e obrigatoria.")
    if ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address):
        raise ValueError("Endereco fora da rede autorizada ou reservado.")
    if subnet.prefixlen > 30:
        raise ValueError("A rede deve permitir outros dispositivos.")
    return subnet


@dataclass(frozen=True)
class NetworkSettings:
    mode: str = "local"
    address: str = ""
    network: str = ""
    adapter: str = ""
    identity: str = ""

    def __post_init__(self) -> None:
        if self.mode not in ("local", "lan"):
            raise ValueError("Modo de rede invalido.")
        if self.mode == "lan" or any(
            (self.address, self.network, self.adapter, self.identity)
        ):
            validate_network(self.address, self.network)
            if not re.fullmatch(r"[0-9a-f]{32}", self.identity):
                raise ValueError("Identidade TLS invalida.")
            if not re.fullmatch(
                r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                self.adapter,
            ):
                raise ValueError("Adaptador de rede invalido.")

    @property
    def host(self) -> str:
        return self.address if self.mode == "lan" else "127.0.0.1"

    @property
    def port(self) -> int:
        return LAN_PORT if self.mode == "lan" else LOCAL_PORT

    @property
    def authority(self) -> str:
        return f"{self.host}:{self.port}"

    @property
    def url(self) -> str:
        scheme = "https" if self.mode == "lan" else "http"
        return f"{scheme}://{self.authority}/"

    def private_dir(self, data: Path) -> Path:
        if not self.identity:
            raise ValueError("TLS is not configured.")
        return data / "tls" / self.identity

    def public_dir(self, app: Path) -> Path:
        if not self.identity:
            raise ValueError("TLS is not configured.")
        return app / PUBLIC / self.identity


def load_settings(app: Path) -> NetworkSettings:
    path = app / CONFIG
    if not path.exists():
        return NetworkSettings()
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or set(raw) != {"mode", "address", "network", "adapter", "identity"}
        or not all(isinstance(value, str) for value in raw.values())
    ):
        raise ValueError("Configuracao de rede invalida.")
    return NetworkSettings(**raw)


def save_settings(app: Path, settings: NetworkSettings) -> None:
    temporary = app / (CONFIG + "." + uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(asdict(settings)), encoding="utf-8")
        os.replace(temporary, app / CONFIG)
    finally:
        temporary.unlink(missing_ok=True)


def issue_identity(data: Path, app: Path, settings: NetworkSettings) -> None:
    """Issue an IP-only HTTPS leaf and discard the CA signing key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    if settings.mode != "lan":
        raise ValueError("TLS requires LAN mode.")
    private = settings.private_dir(data)
    public = settings.public_dir(app)
    private.mkdir(parents=True, exist_ok=False)
    public.mkdir(parents=True, exist_ok=False)
    now = datetime.now(UTC)
    ip = ipaddress.IPv4Address(settings.address)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name(
        [
            x509.NameAttribute(
                NameOID.COMMON_NAME, "Church City Kids CA " + settings.identity[:12]
            )
        ]
    )
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(ip))])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=370))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ip)]), critical=False
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(
            x509.KeyUsage(True, False, True, False, False, False, False, False, False),
            critical=True,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    (private / "server-key.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (private / "server.pem").write_bytes(
        certificate.public_bytes(serialization.Encoding.PEM)
    )
    (public / "ChurchCityKids-CA.pem").write_bytes(
        ca.public_bytes(serialization.Encoding.PEM)
    )
    (public / "ChurchCityKids-CA.cer").write_bytes(
        ca.public_bytes(serialization.Encoding.DER)
    )


def identity_valid(data: Path, app: Path, settings: NetworkSettings) -> bool:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    try:
        private = settings.private_dir(data)
        cert = x509.load_pem_x509_certificate((private / "server.pem").read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        if san.value.get_values_for_type(x509.IPAddress) != [
            ipaddress.IPv4Address(settings.address)
        ]:
            return False
        if cert.not_valid_after_utc <= datetime.now(UTC) + timedelta(days=7):
            return False
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(
            str(private / "server.pem"), str(private / "server-key.pem")
        )
        ca = x509.load_pem_x509_certificate(
            (settings.public_dir(app) / "ChurchCityKids-CA.pem").read_bytes()
        )
        if (settings.public_dir(app) / "ChurchCityKids-CA.cer").read_bytes() != (
            ca.public_bytes(serialization.Encoding.DER)
        ):
            return False
        cert.verify_directly_issued_by(ca)
        return (
            ca.not_valid_after_utc > datetime.now(UTC) + timedelta(days=7)
            and cert.not_valid_before_utc <= datetime.now(UTC)
            and ca.not_valid_before_utc <= datetime.now(UTC)
        )
    except Exception:
        # Invalid or incomplete identities must never be used.
        return False


def client_context(app: Path, settings: NetworkSettings) -> ssl.SSLContext:
    context = ssl.create_default_context(
        cafile=str(settings.public_dir(app) / "ChurchCityKids-CA.pem")
    )
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class LanBoundary:
    """Reject out-of-subnet peers, wrong Host, and cross-origin requests."""

    def __init__(self, app: ASGIApp, settings: NetworkSettings) -> None:
        if settings.mode != "lan":
            raise ValueError("LAN boundary requires TLS mode.")
        self.app = app
        self.settings = settings
        self.subnet = validate_network(settings.address, settings.network)

    def allowed(self, scope: Scope) -> bool:
        client = scope.get("client")
        if not client or scope.get("scheme") != "https":
            return False
        try:
            if ipaddress.ip_address(client[0]) not in self.subnet:
                return False
        except ValueError:
            return False
        hosts = [v for k, v in scope["headers"] if k.lower() == b"host"]
        origins = [v for k, v in scope["headers"] if k.lower() == b"origin"]
        return hosts == [self.settings.authority.encode("ascii")] and (
            not origins or origins == [self.settings.url.rstrip("/").encode("ascii")]
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self.allowed(scope):
            await JSONResponse({"detail": "Forbidden"}, status_code=403)(
                scope, receive, send
            )
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)
