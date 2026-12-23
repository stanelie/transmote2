#!/usr/bin/env python3
"""
One-time (and on expiry) setup of the iOS signing that CI uses, through the
App Store Connect API, so it needs no Mac:

  - an Apple Distribution certificate, with its private key made here
  - an App Store provisioning profile for ca.exmachina.transmote2 using it

and writes them where `gh secret set` can take them:

    python3 -I tools/ios_signing.py --out <dir>

  <dir>/dist.p12            certificate + private key (password in dist.p12.pass)
  <dir>/profile.mobileprovision
  <dir>/profile.name        the profile's name, for PROVISIONING_PROFILE_SPECIFIER

The Mac's Xcode uses an Apple-managed (cloud) certificate instead, which can't
be exported; this one is CI's own and can be revoked on its own. Uses the same
key and env vars as tools/asc.py (ASC_KEY_ID, ASC_ISSUER_ID).
"""

import argparse
import base64
import os
import secrets
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asc  # noqa: E402

BUNDLE_ID = "ca.exmachina.transmote2"
PROFILE_NAME = "Transmote CI App Store"


def run(*cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--key-id", default=os.environ.get("ASC_KEY_ID"))
    ap.add_argument("--issuer", default=os.environ.get("ASC_ISSUER_ID"))
    ap.add_argument("--list", action="store_true", help="only list distribution certs")
    args = ap.parse_args()
    if not args.key_id or not args.issuer:
        sys.exit("set ASC_KEY_ID and ASC_ISSUER_ID")

    status, payload = asc.call(args, "/certificates?filter[certificateType]=DISTRIBUTION,IOS_DISTRIBUTION&limit=50")
    if status != 200:
        sys.exit(f"listing certificates failed (HTTP {status}): {asc.errors(payload)}")
    for c in payload["data"]:
        a = c["attributes"]
        print(f"existing: {c['id']} {a['certificateType']} {a.get('displayName')} "
              f"expires {a.get('expirationDate')}")
    if args.list:
        return

    os.makedirs(args.out, exist_ok=True)
    os.chmod(args.out, 0o700)
    key = os.path.join(args.out, "dist.key")
    csr = os.path.join(args.out, "dist.csr")
    run("openssl", "genrsa", "-out", key, "2048")
    os.chmod(key, 0o600)
    run("openssl", "req", "-new", "-key", key, "-out", csr,
        "-subj", "/CN=Transmote CI/O=Transmote CI/C=CA")
    with open(csr) as f:
        csr_text = f.read()

    status, payload = asc.call(args, "/certificates", method="POST", body={"data": {
        "type": "certificates",
        "attributes": {"certificateType": "DISTRIBUTION", "csrContent": csr_text},
    }})
    if status != 201:
        sys.exit(f"creating the certificate failed (HTTP {status}): {asc.errors(payload)}")
    cert_id = payload["data"]["id"]
    der = base64.b64decode(payload["data"]["attributes"]["certificateContent"])
    cer = os.path.join(args.out, "dist.cer")
    with open(cer, "wb") as f:
        f.write(der)
    print(f"created certificate {cert_id}, expires "
          f"{payload['data']['attributes'].get('expirationDate')}")

    pem = os.path.join(args.out, "dist.pem")
    run("openssl", "x509", "-inform", "DER", "-in", cer, "-out", pem)
    password = secrets.token_urlsafe(24)
    p12 = os.path.join(args.out, "dist.p12")
    # macOS's `security import` can't read OpenSSL 3's default p12 ciphers, so
    # OpenSSL 3 (e.g. Homebrew's) needs -legacy. macOS's own /usr/bin/openssl
    # is LibreSSL, which has no -legacy flag and already writes the old ciphers.
    version = subprocess.run(["openssl", "version"], check=True,
                             capture_output=True, text=True).stdout
    legacy = [] if version.startswith("LibreSSL") else ["-legacy"]
    run("openssl", "pkcs12", "-export", *legacy, "-inkey", key, "-in", pem,
        "-out", p12, "-passout", f"pass:{password}")
    with open(os.path.join(args.out, "dist.p12.pass"), "w") as f:
        f.write(password)

    status, payload = asc.call(args, f"/bundleIds?filter[identifier]={BUNDLE_ID}")
    if status != 200:
        sys.exit(f"bundle id lookup failed (HTTP {status}): {asc.errors(payload)}")
    bundle = next((b for b in payload["data"] if b["attributes"]["identifier"] == BUNDLE_ID), None)
    if not bundle:
        sys.exit(f"no bundle id {BUNDLE_ID} on this team")

    # Profile names are unique per team: drop an older CI profile first.
    status, payload = asc.call(args, f"/profiles?filter[name]={PROFILE_NAME.replace(' ', '%20')}")
    for p in (payload or {}).get("data", []):
        asc.call(args, f"/profiles/{p['id']}", method="DELETE")
        print(f"deleted old profile {p['id']}")

    status, payload = asc.call(args, "/profiles", method="POST", body={"data": {
        "type": "profiles",
        "attributes": {"name": PROFILE_NAME, "profileType": "IOS_APP_STORE"},
        "relationships": {
            "bundleId": {"data": {"type": "bundleIds", "id": bundle["id"]}},
            "certificates": {"data": [{"type": "certificates", "id": cert_id}]},
        },
    }})
    if status != 201:
        sys.exit(f"creating the profile failed (HTTP {status}): {asc.errors(payload)}")
    prof = payload["data"]["attributes"]
    with open(os.path.join(args.out, "profile.mobileprovision"), "wb") as f:
        f.write(base64.b64decode(prof["profileContent"]))
    with open(os.path.join(args.out, "profile.name"), "w") as f:
        f.write(PROFILE_NAME)
    print(f"created profile '{PROFILE_NAME}' ({payload['data']['id']}), expires {prof.get('expirationDate')}")
    for name in ("dist.key", "dist.csr", "dist.cer", "dist.pem"):
        os.remove(os.path.join(args.out, name))
    print(f"wrote {args.out}/dist.p12, dist.p12.pass, profile.mobileprovision, profile.name")


if __name__ == "__main__":
    main()
