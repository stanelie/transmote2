#!/usr/bin/env python3
"""
Send a push to the Transmote app: APNs for iPhone, Firebase (FCM) for Android.

Talks to Apple and Google directly: for Apple a JWT signed with the .p8 auth
key over HTTP/2, for Google an OAuth token from a service-account key. No pip
dependencies - only the Python standard library plus the openssl and curl
binaries, which any server running Transmission already has.

One device list holds both kinds of token: an APNs token is always 64 hex
characters and an FCM token never is, so each goes to the right service.
Either service may be left unconfigured if no device of that kind exists.

Config: transmote_push.conf beside this script (see the .example).
Device tokens come from devices.json, written by register_server.py, and
fall back to the conf's [device] tokens if that file is absent.

    transmote_push.py --title "Download complete" --body "Name.Of.Torrent"
    transmote_push.py --title "New in RSS" --body "Episode" --screen rss
    transmote_push.py --silent          # wake the app to check for itself
"""

import argparse
import base64
import configparser
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "transmote_push.conf")
DEVICES = os.path.join(HERE, "devices.json")
JWT_CACHE = os.path.join(HERE, ".apns_jwt")
FCM_TOKEN_CACHE = os.path.join(HERE, ".fcm_token")
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"

HOSTS = {
    "development": "https://api.sandbox.push.apple.com",
    "production": "https://api.push.apple.com",
}


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def der_to_jose(der: bytes) -> bytes:
    """ES256 signatures come out of openssl as DER SEQUENCE{INTEGER r, INTEGER s};
    JWS wants raw r||s, each left-padded to 32 bytes."""
    if der[0] != 0x30:
        raise ValueError("not a DER sequence")
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)

    def read_int(pos):
        if der[pos] != 0x02:
            raise ValueError("expected DER INTEGER")
        ln = der[pos + 1]
        val = der[pos + 2: pos + 2 + ln].lstrip(b"\x00")
        return val.rjust(32, b"\x00"), pos + 2 + ln

    r, i = read_int(i)
    s, _ = read_int(i)
    return r + s


def make_jwt(apns):
    """APNs provider token. Apple rejects tokens regenerated more often than
    every 20 minutes, so it is cached on disk for 30."""
    if os.path.exists(JWT_CACHE) and time.time() - os.path.getmtime(JWT_CACHE) < 1800:
        with open(JWT_CACHE) as fh:
            cached = fh.read().strip()
        if cached:
            return cached

    header = b64url(json.dumps({"alg": "ES256", "kid": apns["key_id"]},
                               separators=(",", ":")).encode())
    payload = b64url(json.dumps({"iss": apns["team_id"], "iat": int(time.time())},
                                separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode()

    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", apns["key_file"]],
        input=signing_input, capture_output=True,
    )
    if proc.returncode != 0:
        sys.exit(f"openssl could not sign with {apns['key_file']}: "
                 f"{proc.stderr.decode().strip()}")

    token = f"{header}.{payload}.{b64url(der_to_jose(proc.stdout))}"
    with open(JWT_CACHE, "w") as fh:
        fh.write(token)
    os.chmod(JWT_CACHE, 0o600)
    return token


def is_apns_token(token):
    return len(token) == 64 and all(c in "0123456789abcdefABCDEF" for c in token)


def fcm_access_token(sa_path):
    """OAuth access token for FCM HTTP v1, from the service-account JSON.

    Google wants a JWT signed RS256 with the account's private key, traded at
    its token endpoint for an access token that lasts an hour. Cached on disk
    for 50 minutes so a burst of pushes signs once.
    """
    if os.path.exists(FCM_TOKEN_CACHE) and time.time() - os.path.getmtime(FCM_TOKEN_CACHE) < 3000:
        with open(FCM_TOKEN_CACHE) as fh:
            cached = fh.read().strip()
        if cached:
            return cached
    with open(sa_path) as fh:
        sa = json.load(fh)
    now = int(time.time())
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = b64url(json.dumps({"iss": sa["client_email"], "scope": FCM_SCOPE,
                                "aud": sa["token_uri"], "iat": now, "exp": now + 3600},
                               separators=(",", ":")).encode())
    signing_input = f"{header}.{claims}".encode()
    # openssl reads the key from a file: a private 0600 temp file, removed at once
    key_path = os.path.join(HERE, f".fcm_key.{os.getpid()}.pem")
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(sa["private_key"])
        proc = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_path],
                              input=signing_input, capture_output=True)
    finally:
        os.remove(key_path)
    if proc.returncode != 0:
        sys.exit(f"openssl could not sign with the Firebase key: {proc.stderr.decode().strip()}")
    assertion = f"{header}.{claims}.{b64url(proc.stdout)}"   # RS256 is already raw, no DER
    out = subprocess.run(
        ["curl", "-sS", "--max-time", "20", "-X", "POST", sa["token_uri"],
         "--data-urlencode", "grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer",
         "--data-urlencode", f"assertion={assertion}"],
        capture_output=True, text=True)
    try:
        token = json.loads(out.stdout)["access_token"]
    except (ValueError, KeyError):
        sys.exit(f"Firebase token request failed: {out.stdout.strip() or out.stderr.strip()}")
    fd = os.open(FCM_TOKEN_CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(token)
    return token


def fcm_send(sa_path, project, token, title, body, screen, silent, thread):
    """One FCM HTTP v1 message. Data-only at high priority, so the app itself
    builds the notification on the channel matching `thread` (completions,
    RSS, media-sorter) even when it is not running."""
    data = {"kind": "wake" if silent else thread}
    if not silent:
        data.update(title=title, body=body)
    if screen:
        data["screen"] = screen
    message = {"message": {"token": token, "data": data,
                           "android": {"priority": "normal" if silent else "high"}}}
    out = subprocess.run(
        ["curl", "-sS", "--max-time", "20", "-w", "\n%{http_code}",
         "-H", f"Authorization: Bearer {fcm_access_token(sa_path)}",
         "-H", "Content-Type: application/json",
         "--data-binary", json.dumps(message, separators=(",", ":")),
         f"https://fcm.googleapis.com/v1/projects/{project}/messages:send"],
        capture_output=True, text=True)
    detail, _, code = out.stdout.rpartition("\n")
    return code.strip(), detail.strip()


def load():
    if not os.path.exists(CONF):
        sys.exit(f"missing config: {CONF}")
    cp = configparser.ConfigParser()
    cp.read(CONF)

    tokens = []
    if os.path.exists(DEVICES):
        with open(DEVICES) as fh:
            tokens = [d["token"] for d in json.load(fh).values() if d.get("token")]
    if not tokens and cp.has_option("device", "tokens"):
        tokens = [t.strip() for t in cp["device"]["tokens"].split() if t.strip()]
    if not tokens:
        sys.exit("no device tokens: register from the app, or set [device] tokens")
    return cp, tokens


def post(host, auth, topic, token, body_json, push_type="alert", priority="10"):
    proc = subprocess.run([
        "curl", "--http2", "--silent", "--show-error",
        "--max-time", "15",
        "--write-out", "\n%{http_code}",
        "--header", f"authorization: bearer {auth}",
        "--header", f"apns-topic: {topic}",
        "--header", f"apns-push-type: {push_type}",
        "--header", f"apns-priority: {priority}",
        "--data", body_json,
        f"{host}/3/device/{token}",
    ], capture_output=True, text=True)
    out = proc.stdout.rsplit("\n", 1)
    return out[-1].strip(), out[0].strip()


def send(title, body, screen=None, silent=False, thread="transmote"):
    cp, tokens = load()
    failures = 0

    android = [t for t in tokens if not is_apns_token(t)]
    if android:
        if not cp.has_option("fcm", "service_account"):
            print(f"FAILED {len(android)} Android token(s): no [fcm] service_account in the conf",
                  file=sys.stderr)
            failures += len(android)
        else:
            sa_path = cp["fcm"]["service_account"]
            with open(sa_path) as fh:
                project = json.load(fh)["project_id"]
            for token in android:
                code, detail = fcm_send(sa_path, project, token, title, body, screen, silent, thread)
                if code == "200":
                    print(f"{'woke' if silent else 'sent to'} {token[:12]}... (Android)")
                else:
                    failures += 1
                    # 404 UNREGISTERED: app uninstalled or token rotated
                    print(f"FAILED {token[:12]}... HTTP {code} {detail}", file=sys.stderr)

    tokens = [t for t in tokens if is_apns_token(t)]
    if not tokens:
        return 1 if failures else 0
    apns = cp["apns"]
    configured = apns.get("environment", "development")
    host = HOSTS[configured]
    other = HOSTS["production" if configured == "development" else "development"]
    auth = make_jwt(apns)

    if silent:
        # content-available with no alert, sound or badge wakes the app for
        # about 30 seconds without showing the user anything. The app then
        # checks its own RSS feed and its own Transmission server and posts
        # local notifications itself, so nothing here needs to know either.
        # Apple requires push type "background" at priority 5; an alert-type
        # or priority-10 background push is rejected or silently dropped.
        payload = {"aps": {"content-available": 1}}
        push_type, priority = "background", "5"
    else:
        payload = {"aps": {"alert": {"title": title, "body": body},
                           "sound": "default", "thread-id": thread}}
        push_type, priority = "alert", "10"
    if screen:
        payload["screen"] = screen
    body_json = json.dumps(payload, separators=(",", ":"))

    for token in tokens:
        code, detail = post(host, auth, apns["topic"], token, body_json,
                            push_type, priority)

        # A token is only valid in the environment that issued it: a build
        # installed from Xcode gets a development token, one from TestFlight or
        # the App Store gets a production token, and the wrong host answers
        # 400 BadDeviceToken. Devices on both sides is the normal state while
        # testing, so fall back to the other host rather than giving up - there
        # is no way to tell the two kinds of token apart by looking at them.
        if code == "400" and "BadDeviceToken" in detail:
            code, detail = post(other, auth, apns["topic"], token, body_json,
                                push_type, priority)
            if code == "200":
                print(f"{'woke' if silent else 'sent to'} {token[:12]}... "
                      f"(on the other environment)")
                continue

        if code == "200":
            print(f"{'woke' if silent else 'sent to'} {token[:12]}...")
        else:
            failures += 1
            # 403 bad key/team, 410 token no longer registered
            print(f"FAILED {token[:12]}... HTTP {code} {detail}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--title")
    ap.add_argument("--body")
    ap.add_argument("--screen", choices=["rss", "main"])
    ap.add_argument("--silent", action="store_true",
                    help="wake the app to check for itself, showing nothing; "
                         "run this on a timer instead of polling the feed here")
    ap.add_argument("--thread", default="transmote",
                    help="iOS groups notifications by this; give a different kind "
                         "of message (e.g. media-sorter failures) its own group")
    a = ap.parse_args()
    if not a.silent and not (a.title and a.body):
        ap.error("--title and --body are required unless --silent")
    sys.exit(send(a.title, a.body, a.screen, a.silent, a.thread))
