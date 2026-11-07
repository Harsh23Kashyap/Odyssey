"""Generate and validate a local-only CA plus server leaf for W fixture TLS."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

CLASSIFICATION = "SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _run(argv: list[str]) -> str:
    completed = subprocess.run(argv, check=False, capture_output=True, timeout=30)
    if completed.returncode != 0:
        raise RuntimeError("OPENSSL_COMMAND_FAILED:" + argv[1])
    return completed.stdout.decode("utf-8", "replace").strip()


def generate(directory: Path) -> dict:
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    ca_key = directory / "test-ca.key"
    ca_cert = directory / "test-ca.crt"
    leaf_key = directory / "server-leaf.key"
    csr = directory / "server-leaf.csr"
    leaf_cert = directory / "server-leaf.crt"
    ext = directory / "server-leaf.ext"
    ca_ext = directory / "test-ca.ext"
    ca_ext.write_text(
        "basicConstraints=critical,CA:TRUE\n"
        "keyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid:always\n",
        encoding="ascii",
    )
    ext.write_text(
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid,issuer\n",
        encoding="ascii",
    )
    try:
        _run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
              "-days", "1", "-keyout", str(ca_key), "-out", str(ca_cert),
              "-subj", "/CN=Local W Fixture Test CA", "-extensions", "v3_ca",
              "-config", _write_ca_config(directory)])
        os.chmod(ca_key, 0o600)
        _run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256",
              "-keyout", str(leaf_key), "-out", str(csr), "-subj", "/CN=localhost"])
        os.chmod(leaf_key, 0o600)
        _run(["openssl", "x509", "-req", "-sha256", "-days", "1", "-in", str(csr),
              "-CA", str(ca_cert), "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(leaf_cert),
              "-extfile", str(ext)])
        ca_key.unlink()
        os.chmod(ca_cert, 0o644)
        os.chmod(leaf_cert, 0o644)
        validation = verify(ca_cert, leaf_cert)
        result = {
            "classification": CLASSIFICATION,
            "private_keys_archived": False,
            "ca_private_key_deleted_before_fixture": not ca_key.exists(),
            "leaf_private_key_mode": leaf_key.stat().st_mode & 0o777,
            "ca_certificate_sha256": sha(ca_cert),
            "server_leaf_certificate_sha256": sha(leaf_cert),
            "server_leaf_private_key_sha256": sha(leaf_key),
            "ca_certificate_is_trust_anchor_only": True,
            "server_certificate_is_ca_false_leaf": True,
            "server_leaf_san": ["DNS:localhost", "IP:127.0.0.1"],
            "server_leaf_eku": ["serverAuth"],
            "validation": validation,
        }
        for temporary in (csr, ext, ca_ext, directory / "test-ca.srl"):
            temporary.unlink(missing_ok=True)
        return result
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def _write_ca_config(directory: Path) -> str:
    path = directory / "openssl-ca.cnf"
    path.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=v3_ca\nprompt=no\n"
        "[dn]\nCN=Local W Fixture Test CA\n"
        "[v3_ca]\nbasicConstraints=critical,CA:TRUE\n"
        "keyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid:always\n",
        encoding="ascii",
    )
    return str(path)


def verify(ca_cert: Path, leaf_cert: Path) -> dict:
    ca_text = _run(["openssl", "x509", "-in", str(ca_cert), "-noout", "-ext", "basicConstraints"])
    leaf_basic = _run(["openssl", "x509", "-in", str(leaf_cert), "-noout", "-ext", "basicConstraints"])
    leaf_san = _run(["openssl", "x509", "-in", str(leaf_cert), "-noout", "-ext", "subjectAltName"])
    leaf_eku = _run(["openssl", "x509", "-in", str(leaf_cert), "-noout", "-ext", "extendedKeyUsage"])
    if "CA:TRUE" not in ca_text or "CA:FALSE" not in leaf_basic:
        raise RuntimeError("CERTIFICATE_CA_ROLE_INVALID")
    if "DNS:localhost" not in leaf_san or "IP Address:127.0.0.1" not in leaf_san:
        raise RuntimeError("SERVER_LEAF_SAN_INVALID")
    if "TLS Web Server Authentication" not in leaf_eku:
        raise RuntimeError("SERVER_LEAF_EKU_INVALID")
    hostname = _run(["openssl", "verify", "-CAfile", str(ca_cert), "-purpose", "sslserver",
                     "-verify_hostname", "localhost", str(leaf_cert)])
    ip = _run(["openssl", "verify", "-CAfile", str(ca_cert), "-purpose", "sslserver",
               "-verify_ip", "127.0.0.1", str(leaf_cert)])
    negative = subprocess.run(
        ["openssl", "verify", "-CAfile", str(ca_cert), "-purpose", "sslserver",
         "-verify_hostname", "localhost", str(ca_cert)],
        check=False, capture_output=True, timeout=30,
    )
    if negative.returncode == 0:
        raise RuntimeError("CA_CERTIFICATE_ACCEPTED_AS_SERVER_LEAF")
    safe_negative = negative.stderr.decode("utf-8", "replace")[-600:]
    return {
        "ca_basic_constraints": ca_text,
        "leaf_basic_constraints": leaf_basic,
        "leaf_subject_alt_name": leaf_san,
        "leaf_extended_key_usage": leaf_eku,
        "leaf_verify_hostname_localhost": hostname,
        "leaf_verify_ip_127_0_0_1": ip,
        "ca_as_leaf_rejected": True,
        "ca_as_leaf_rejection": safe_negative,
    }


def patch_fixture_runner(source: str) -> str:
    old = """    cert_env=os.environ.get('QUALIFICATION_TLS_CERTIFICATE')
    key_env=os.environ.get('QUALIFICATION_TLS_PRIVATE_KEY')
    setup_env=os.environ.get('QUALIFICATION_TLS_SETUP_RECEIPT')
    if not cert_env or not key_env or not setup_env:
        raise RuntimeError('OUTER_GUEST_TLS_FIXTURE_ASSETS_REQUIRED')
    cert,key=Path(cert_env),Path(key_env)
    setup=json.loads(Path(setup_env).read_text())
    if setup.get('classification')!='SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY' or setup.get('private_key_archived') is not False:
        raise RuntimeError('TLS_FIXTURE_SETUP_RECEIPT_INVALID')
    if hashlib.sha256(cert.read_bytes()).hexdigest()!=setup.get('public_certificate_sha256'):
        raise RuntimeError('TLS_FIXTURE_CERTIFICATE_HASH_MISMATCH')
    if hashlib.sha256(key.read_bytes()).hexdigest()!=setup.get('test_private_key_sha256'):
        raise RuntimeError('TLS_FIXTURE_PRIVATE_KEY_HASH_MISMATCH')
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert,key)
"""
    new = """    ca_env=os.environ.get('QUALIFICATION_TLS_CA_CERTIFICATE')
    cert_env=os.environ.get('QUALIFICATION_TLS_SERVER_CERTIFICATE')
    key_env=os.environ.get('QUALIFICATION_TLS_PRIVATE_KEY')
    setup_env=os.environ.get('QUALIFICATION_TLS_SETUP_RECEIPT')
    if not ca_env or not cert_env or not key_env or not setup_env:
        raise RuntimeError('OUTER_GUEST_TLS_FIXTURE_ASSETS_REQUIRED')
    ca,cert,key=Path(ca_env),Path(cert_env),Path(key_env)
    setup=json.loads(Path(setup_env).read_text())
    if setup.get('classification')!='SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY' or setup.get('private_keys_archived') is not False:
        raise RuntimeError('TLS_FIXTURE_SETUP_RECEIPT_INVALID')
    if hashlib.sha256(ca.read_bytes()).hexdigest()!=setup.get('ca_certificate_sha256'):
        raise RuntimeError('TLS_FIXTURE_CA_CERTIFICATE_HASH_MISMATCH')
    if hashlib.sha256(cert.read_bytes()).hexdigest()!=setup.get('server_leaf_certificate_sha256'):
        raise RuntimeError('TLS_FIXTURE_SERVER_LEAF_HASH_MISMATCH')
    if hashlib.sha256(key.read_bytes()).hexdigest()!=setup.get('server_leaf_private_key_sha256'):
        raise RuntimeError('TLS_FIXTURE_PRIVATE_KEY_HASH_MISMATCH')
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert,key)
"""
    if source.count(old) != 1:
        raise ValueError("FIXTURE_RUNNER_TLS_BLOCK_ANCHOR_DRIFT")
    source = source.replace(old, new, 1)
    old_ca = "'AWS_CA_BUNDLE':str(cert),'SSL_CERT_FILE':str(cert)"
    new_ca = "'AWS_CA_BUNDLE':str(ca),'SSL_CERT_FILE':str(ca)"
    if source.count(old_ca) != 1:
        raise ValueError("FIXTURE_RUNNER_TRUST_ANCHOR_ANCHOR_DRIFT")
    source = source.replace(old_ca, new_ca, 1)
    return source
