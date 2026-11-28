"""
產生「區網 HTTPS」用的自簽憑證（certs/cert.pem、certs/key.pem）

為什麼需要？手機瀏覽器只有在 HTTPS（安全來源）下才允許網頁使用麥克風與鏡頭。
區網直連時沒有正式憑證，所以我們自己簽一張，把主機所有區網 IP 寫進 SAN。
學生第一次開啟時會看到「連線不安全」警告，按「進階 → 繼續前往」即可。

用法：  uv run --no-sync python make_cert.py
"""
import datetime
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from classroom import lan_ips

out = Path(__file__).parent / "certs"
out.mkdir(exist_ok=True)

ips = ["127.0.0.1", *lan_ips()]
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TalkMateAI Classroom")])
san = x509.SubjectAlternativeName(
    [x509.DNSName("localhost"), x509.DNSName(socket.gethostname())]
    + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in dict.fromkeys(ips)]
)
now = datetime.datetime.now(datetime.timezone.utc)
cert = (
    x509.CertificateBuilder()
    .subject_name(name).issuer_name(name)
    .public_key(key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now - datetime.timedelta(days=1))
    .not_valid_after(now + datetime.timedelta(days=180))
    .add_extension(san, critical=False)
    .sign(key, hashes.SHA256())
)
(out / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                serialization.NoEncryption()))
(out / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
print("✅ 已產生自簽憑證，涵蓋 IP：", ", ".join(dict.fromkeys(ips)))
