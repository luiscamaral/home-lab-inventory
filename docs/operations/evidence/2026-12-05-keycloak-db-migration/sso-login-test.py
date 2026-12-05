#!/usr/bin/env python3
"""Real OIDC logins on EACH Keycloak node (front channel pinned to the node by IP).
a) admin console: master realm, client security-admin-console, PKCE code flow, user admin.
b) Grafana: homelab realm through grafana.cf /login/generic_oauth, with a throw-away user
   (created and deleted here; the Grafana user it creates is deleted too).
Secrets come from Vault and are never printed.
"""
import base64, hashlib, html, json, os, re, secrets, subprocess, sys, urllib.parse as up
import requests, urllib3
urllib3.disable_warnings()

NODES = [("keycloak (dm)", "192.168.59.13"), ("keycloak-2 (ds-1)", "192.168.59.43")]
KC_LAN = "https://keycloak.d.lcamaral.com"
GRAFANA = "https://grafana.cf.lcamaral.com"
ok_all = True

def vault(path, field):
    return subprocess.run(["vault", "kv", "get", f"-field={field}", path], capture_output=True, text=True, check=True).stdout.strip()

def check(name, ok, detail=""):
    global ok_all
    ok_all &= bool(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""), flush=True)

def pin(url, ip):
    """Rewrite a public Keycloak URL to the node IP; return (url, headers)."""
    p = up.urlsplit(url)
    host = p.hostname
    new = up.urlunsplit(("http", f"{ip}:8080", p.path, p.query, ""))
    return new, {"Host": host, "X-Forwarded-Proto": "https", "X-Forwarded-Host": host, "X-Forwarded-Port": "443"}

def ck(s, h):
    """Secure cookies are not sent over http by requests; pass them by hand."""
    h = dict(h)
    h["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in s.cookies)
    return h

def post_form(s, page, ip, user, pw):
    m = re.search(r'id="kc-form-login"[^>]*action="([^"]+)"', page)
    if not m:
        return None, "no login form"
    url, h = pin(html.unescape(m.group(1)), ip)
    r = s.post(url, headers=ck(s, h), data={"username": user, "password": pw, "credentialId": ""}, allow_redirects=False, timeout=30)
    return r, f"HTTP {r.status_code}"

admin_pw = vault("secret/homelab/keycloak", "admin_password")
graf_pw = vault("secret/homelab/grafana/admin", "password")

# admin API token (LAN name, any node) for user management
tok = requests.post(f"{KC_LAN}/realms/master/protocol/openid-connect/token", data={
    "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": admin_pw}, timeout=30).json()["access_token"]
A = {"Authorization": f"Bearer {tok}"}

for name, ip in NODES:
    print(f"\n== {name} {ip}")
    # a) admin console PKCE login on this node
    s = requests.Session()
    verifier = secrets.token_urlsafe(48)
    chal = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redirect = f"{KC_LAN}/admin/master/console/"
    q = up.urlencode({"client_id": "security-admin-console", "redirect_uri": redirect, "response_type": "code",
                      "scope": "openid", "state": secrets.token_hex(8), "code_challenge": chal, "code_challenge_method": "S256"})
    url, h = pin(f"{KC_LAN}/realms/master/protocol/openid-connect/auth?{q}", ip)
    r = s.get(url, headers=h, timeout=30)
    r2, d = post_form(s, r.text, ip, "admin", admin_pw)
    loc = r2.headers.get("Location", "") if r2 is not None else ""
    code = up.parse_qs(up.urlsplit(loc).query).get("code", [""])[0]
    check(f"{name}: admin console login form accepted the admin password", bool(code), d)
    if code:
        url, h = pin(f"{KC_LAN}/realms/master/protocol/openid-connect/token", ip)
        t = s.post(url, headers=ck(s, h), data={"grant_type": "authorization_code", "client_id": "security-admin-console",
                                         "code": code, "redirect_uri": redirect, "code_verifier": verifier}, timeout=30)
        at = t.json().get("access_token", "") if t.ok else ""
        check(f"{name}: admin console code exchanged for a token", bool(at), f"HTTP {t.status_code}")
        if at:
            rr = requests.get(f"{KC_LAN}/admin/realms/homelab", headers={"Authorization": f"Bearer {at}"}, timeout=30)
            check(f"{name}: admin API call with that token", rr.ok, f"GET /admin/realms/homelab HTTP {rr.status_code}")
    sid = s.cookies.get("AUTH_SESSION_ID") or s.cookies.get("AUTH_SESSION_ID_LEGACY") or ""
    print(f"   AUTH_SESSION_ID route suffix: {sid.split('.')[-1] if '.' in sid else '(none)'}")

    # b) Grafana OIDC with a throw-away user
    uname = f"kcdbtest-{secrets.token_hex(3)}"
    upw = secrets.token_urlsafe(18) + "aA1!"
    rr = requests.post(f"{KC_LAN}/admin/realms/homelab/users", headers=A, json={
        "username": uname, "email": f"{uname}@example.invalid", "emailVerified": True, "enabled": True,
        "firstName": "kcdb", "lastName": "test", "credentials": [{"type": "password", "value": upw, "temporary": False}]}, timeout=30)
    uid = rr.headers.get("Location", "").rsplit("/", 1)[-1]
    check(f"{name}: throw-away user {uname} created", rr.status_code == 201, f"HTTP {rr.status_code}")
    try:
        g = requests.Session()
        r = g.get(f"{GRAFANA}/login/generic_oauth", allow_redirects=False, timeout=30)
        auth = r.headers.get("Location", "")
        url, h = pin(auth, ip)
        r = g.get(url, headers=h, timeout=30)
        r2, d = post_form(g, r.text, ip, f"{uname}@example.invalid", upw)
        cb = r2.headers.get("Location", "") if r2 is not None else ""
        if r2 is not None and r2.status_code == 200:
            t = re.search(r"<title>(.*?)</title>", r2.text, re.S)
            forms = re.findall(r'<form[^>]*id="([^"]+)"', r2.text)
            err = re.findall(r'(?:kc-feedback-text|alert-error)[^>]*>\s*([^<]{0,160})', r2.text)
            print("   page:", (t.group(1).strip() if t else "?"), "forms:", forms, "msg:", [e.strip() for e in err])
        check(f"{name}: homelab login form accepted the user and redirected to Grafana", cb.startswith(GRAFANA), d + " -> " + cb.split("?")[0])
        if cb.startswith(GRAFANA):
            r3 = g.get(cb, allow_redirects=False, timeout=30)
            me = g.get(f"{GRAFANA}/api/user", timeout=30)
            login = me.json().get("login") if me.ok else None
            check(f"{name}: Grafana session for the user", login in (uname, f"{uname}@example.invalid"), f"callback HTTP {r3.status_code}, /api/user login={login}")
    finally:
        gu = requests.get(f"{GRAFANA}/api/users/lookup", params={"loginOrEmail": f"{uname}@example.invalid"}, auth=("admin", graf_pw), timeout=30)
        if gu.ok:
            dg = requests.delete(f"{GRAFANA}/api/admin/users/{gu.json()['id']}", auth=("admin", graf_pw), timeout=30)
            print(f"   cleanup: Grafana user deleted HTTP {dg.status_code}")
        if uid:
            dk = requests.delete(f"{KC_LAN}/admin/realms/homelab/users/{uid}", headers=A, timeout=30)
            print(f"   cleanup: Keycloak user deleted HTTP {dk.status_code}")

print("\nRESULT:", "ALL PASS" if ok_all else "FAILURES")
sys.exit(0 if ok_all else 1)
