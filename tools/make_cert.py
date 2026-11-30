# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
r"""Create a self-signed TLS certificate for the LAN server (one time).
Usage:  python tools\make_cert.py 172.22.124.100 [library.csjmu.local ...]
Writes certs/server.crt and certs/server.key. Install server.crt into 'Trusted Root Certification Authorities'
on each PC (double-click the .crt > Install Certificate > Local Machine > Trusted Root) so browsers show no warning."""
import sys, datetime, ipaddress, pathlib
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

names = sys.argv[1:] or ["localhost"]
out = pathlib.Path(__file__).resolve().parent.parent / "certs"; out.mkdir(exist_ok=True)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
sans = [x509.DNSName("localhost")]
for n in names:
    try: sans.append(x509.IPAddress(ipaddress.ip_address(n)))
    except ValueError: sans.append(x509.DNSName(n))
subject = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CSJM University Kanpur"),
                     x509.NameAttribute(NameOID.COMMON_NAME, "Central Library AI Assistant")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256()))
(out / "server.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
(out / "server.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
print("written", out / "server.crt", "and server.key for", ", ".join(names))
