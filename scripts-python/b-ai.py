#!/usr/bin/env python3
"""BAI (chat.b.ai) one-file FULL-HTTP ops — register/login (EVM+solana) + invite binding
+ claim signup bonus 1M (tRPC) + claim registration reward 300K (REST, signals baked)
+ API key + status. Pure requests (browser signals di-bake dari stealth run yang lolos).

Pakai: /usr/bin/python3  (eth_account/solders/requests/PySocks ada di sana)

Usage:
  /usr/bin/python3 -u bai_full.py --selftest              # offline checks
  /usr/bin/python3 -u bai_full.py                          # wallet EVM baru + login + status
  /usr/bin/python3 -u bai_full.py --invite 8ZWA63          # + binding kode invite
  /usr/bin/python3 -u bai_full.py --reuse --claim          # wallet terakhir, coba claim 1M+300K
  /usr/bin/python3 -u bai_full.py --solana                 # wallet solana (phantom)
  /usr/bin/python3 -u bai_full.py --status                 # status dari session_full.json
  /usr/bin/python3 -u bai_full.py --apikey hermes          # bikin API key sk-...
  Opsi: --direct (tanpa WARP), --provider bitget|binance (default bitget)

Gate diketahui: claim 1M & 300K butuh native balance non-zero (BNB/ETH/ARB/BASE/OP/POL,
atau SOL utk solana). Semua gate lain (signature/turnstile/signals) sudah lolos di run ini.
"""
import hashlib
import json
import random
import string
import sys
import time
import urllib.parse

import requests
from eth_account import Account
from eth_account.messages import encode_defunct
from mnemonic import Mnemonic

sys.stdout.reconfigure(encoding="utf-8")
Account.enable_unaudited_hdwallet_features()

BASE = "https://chat.b.ai"
TRPC = BASE + "/trpc/lambda"
TEAM = "https://api.b.ai"  # teamApiUrl (REST /api/activity/*)
TURNSTILE_SITEKEY = "0x4AAAAAADKhTSXIozuHjOoF"
BOTERDROP = "http://127.0.0.1:8000"
WARP = "socks5h://127.0.0.1:1080"  # HTTP :8080 flaky — pakai SOCKS5 (new-user creation rate-limited per IP)
SESSION_FILE = "session_full.json"

# ==== FINGERPRINT BAKED (2026-08-31, cloakbrowser stealth, lolos validasi server) ====
# ponytail: klaim ~300K REST butuh browser_signals v1 — nilai ini statis per build browser;
# kalau server mulai tolol (dedup/rotasi), re-collect via collect_signals.py + update.
BROWSER_SIGNALS = {
    "audioHash": "45cf3b1414863dfc0b803453bb6f6eaf0e728389dfbc942625be6391cf0aaa7f",
    "canvasHash": "159b0d43ffad63374aab65549339d317349e3f97e249a188d013634aa304de69",
    "colorDepth": 24, "cookieEnabled": True, "deviceMemory": 8, "devicePixelRatio": 1,
    "hardwareConcurrency": 8, "languages": ["en-US"], "maxTouchPoints": 0,
    "platform": "Win32", "screenHeight": 1080, "screenWidth": 1920,
    "timezone": "Asia/Jakarta", "version": 1, "webdriver": False,
    "webglRendererHash": "754605da65b13350995c2d6ad196290ba82fe30db0814f48e92e03978adb10b9",
    "webglSoftwareRenderer": False,
    "webglVendorHash": "7acea24f60953521fc8986bf9602d0c2b6ee442e74f51cdf14bb6bd0b6f92aa4",
}
CLIENT_FP_HASH = "9a6897f4b1ae3688395e104553dedb9362464e5553521b64a6b0a2224eefd2c5"


def _ty(x):
    return (x.strip().lower() or "") if isinstance(x, str) else ""


def _tv(x):
    # JS: Number.isFinite(e) ? Number(e.toFixed(4)) : 0
    try:
        f = float(f"{float(x):.4f}")
    except (TypeError, ValueError):
        return 0
    return int(f) if f == int(f) else f


def client_fingerprint_hash(bs):
    """Replikasi EKSAK tk(JSON.stringify({...})) modul 774201 (urutan key = literal JS)."""
    obj = {
        "audioHash": _ty(bs["audioHash"]), "canvasHash": _ty(bs["canvasHash"]),
        "colorDepth": _tv(bs["colorDepth"]), "cookieEnabled": bs["cookieEnabled"],
        "deviceMemory": None if bs["deviceMemory"] is None else _tv(bs["deviceMemory"]),
        "devicePixelRatio": _tv(bs["devicePixelRatio"]),
        "hardwareConcurrency": _tv(bs["hardwareConcurrency"]),
        "languages": sorted({_ty(x) for x in bs["languages"] if _ty(x)}),
        "maxTouchPoints": _tv(bs["maxTouchPoints"]),
        "platform": _ty(bs["platform"]),
        "screenHeight": _tv(bs["screenHeight"]), "screenWidth": _tv(bs["screenWidth"]),
        "timezone": bs["timezone"].strip(), "version": bs["version"],
        "webdriver": bs["webdriver"],
        "webglRendererHash": _ty(bs["webglRendererHash"]),
        "webglSoftwareRenderer": bs["webglSoftwareRenderer"],
        "webglVendorHash": _ty(bs["webglVendorHash"]),
    }
    s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(s.encode()).hexdigest()


def snake_signals(bs):
    """o() mapper mod 319438 (browser_signals snake_case utk body REST)."""
    return {"audio_hash": bs["audioHash"], "canvas_hash": bs["canvasHash"],
            "color_depth": bs["colorDepth"], "cookie_enabled": bs["cookieEnabled"],
            "device_memory": bs["deviceMemory"], "device_pixel_ratio": bs["devicePixelRatio"],
            "hardware_concurrency": bs["hardwareConcurrency"], "languages": bs["languages"],
            "max_touch_points": bs["maxTouchPoints"], "platform": bs["platform"],
            "screen_height": bs["screenHeight"], "screen_width": bs["screenWidth"],
            "timezone": bs["timezone"], "version": bs["version"], "webdriver": bs["webdriver"],
            "webgl_renderer_hash": bs["webglRendererHash"],
            "webgl_software_renderer": bs["webglSoftwareRenderer"],
            "webgl_vendor_hash": bs["webglVendorHash"]}


def headers(extra=None, referer=BASE + "/chat"):
    h = {"accept": "*/*", "accept-language": "su,en-US;q=0.9,en;q=0.8,id;q=0.7",
         "sec-ch-ua": '"Not=A?Brand";v="99", "Google Chrome";v="151", "Chromium";v="151"',
         "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"',
         "sec-fetch-dest": "empty", "sec-fetch-mode": "cors", "sec-fetch-site": "same-origin",
         "Referer": referer}
    if extra:
        h.update(extra)
    return h


# ==== TURNSTILE (boterdrop lokal; token single-use) ====
def get_turnstile_token(page_url=BASE + "/chat", max_attempts=120, delay=1):
    try:
        t = open("turnstile.txt", encoding="utf-8").read().strip()
        if t:
            print("🎫 turnstile.txt"); return t
    except FileNotFoundError:
        pass
    r = requests.get(f"{BOTERDROP}/turnstile", params={"url": page_url, "sitekey": TURNSTILE_SITEKEY},
                     timeout=15).json()
    tid = r.get("task_id")
    if not tid:
        print(f"❌ boterdrop create: {r}"); return None
    for i in range(max_attempts):
        time.sleep(delay)
        p = requests.get(f"{BOTERDROP}/result", params={"id": tid}, timeout=15).json()
        st = p.get("status")
        if st == "success":
            return p.get("value")
        if st and ("error" in st or "fail" in st):
            print(f"❌ boterdrop: {p}"); return None
        print(f"⏳ solving… ({i + 1}/{max_attempts}) [{st}]")
    return None


# ==== WALLET ====
def new_wallet(chain):
    if chain == "solana":
        from solders.keypair import Keypair
        kp = Keypair()
        return str(kp.pubkey()), kp, None
    mn = Mnemonic("english").generate(strength=128)
    acct = Account.from_mnemonic(mn)
    return acct.address, acct, mn


def load_last_wallet(chain):
    txt = open("wallet.txt").read()
    if chain == "solana":
        entries = [e for e in txt.split("-----------------------------") if "(solana)" in e]
        assert entries, "belum ada wallet solana di wallet.txt"
        addr = entries[-1].split("Wallet address: ")[1].split(" ")[0]
        raw = json.loads(entries[-1].split("Private key: ")[1].split("\n")[0])
        from solders.keypair import Keypair
        return addr, Keypair.from_bytes(bytes(raw)), None
    import re
    pairs = list(zip(re.findall(r"Wallet address: (0x[0-9a-fA-F]{40})", txt),
                     re.findall(r"Private key: ([0-9a-f]{64})", txt)))
    assert pairs, "wallet.txt kosong"
    addr, pk = pairs[-1]
    return addr, Account.from_key("0x" + pk), None


def save_wallet(addr, signer, mn, chain, invite=None):
    if chain == "solana":
        secret = json.dumps(list(signer.to_bytes()))
        mn = "<solders keypair>"
    else:
        secret = signer.key.hex()  # bare 64-hex NO 0x (konvensi file ini)
    with open("wallet.txt", "a") as f:
        f.write(f"\nWallet address: {addr}{' (solana)' if chain == 'solana' else ''}"
                f"{' (INVITED by ' + invite + ')' if invite else ''}\n"
                f"Private key: {secret}\nMnemonic: {mn}\n-----------------------------\n")


# ==== SIGN / MESSAGE ====
def make_nonce():
    # Math.random().toString(36).slice(2,8).toUpperCase() + Date.now()
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=6)).upper() \
        + str(int(time.time() * 1000))


def welcome_msg(addr, chain, ts):
    exp = ts + 86400000
    exp_str = time.strftime("%Y-%m-%dT%H:%M:%S.", time.gmtime(exp / 1000)) + f"{exp % 1000:03d}Z"
    if chain == "solana":
        return (f"Welcome to BAI !\nhttps://chat.b.ai wants you to sign in with your account:\n{addr}\n\n"
                f"Network: solana mainnet\nExpiration Time: {exp_str}\nNonce: IKVJU0{ts}")
    return (f"Welcome to BAI !\nhttps://chat.b.ai wants you to sign in with your account:\n{addr}\n\n"
            f"Chain ID: 0x1\nExpiration Time: {exp_str}\nNonce: IKVJU0{ts}")


def claim_msg(addr, chain):
    if chain == "solana":
        return f"BAI welcome gift-claim\nAccount:\n{addr}\nNetwork: solana mainnet\nNonce: {make_nonce()}"
    return f"BAI welcome gift-claim\nAccount:\n{addr}\nChain ID: 0x1\nNonce: {make_nonce()}"


def sign(signer, msg, chain):
    if chain == "solana":
        return "0x" + bytes(signer.sign_message(msg.encode())).hex()
    return "0x" + signer.sign_message(encode_defunct(text=msg)).signature.hex()


# ==== HTTP CORE ====
def basic_config_ts():
    url = f"{TRPC}/basicConfig.getBasicConfig?batch=1&input=" + \
        urllib.parse.quote(json.dumps({"0": {"json": {}}}))
    r = requests.get(url, headers=headers({"content-type": "application/json"}), timeout=30).json()
    try:
        return r[0]["result"]["data"]["json"]["timestamp"]
    except (KeyError, IndexError, TypeError):
        return int(time.time() * 1000)


def login(addr, signer, chain, provider, invite=None, use_warp=True, proxy=None):
    """NextAuth: GET csrf + POST callback (satu Session). Return (cookies, reason).
    reason: None=sukses, 'ratelimit'=error=Configuration (per-IP), 'auth'=error lain,
    'turnstile'=token gagal, 'csrf'=csrf gagal."""
    tt = get_turnstile_token()
    if not tt:
        return None, "turnstile"
    sess = requests.Session()
    if proxy:
        sess.proxies.update({"http": proxy, "https": proxy})
    elif use_warp:
        sess.proxies.update({"http": WARP, "https": WARP})
    csrf = sess.get(BASE + "/api/auth/csrf", headers=headers(), timeout=30).json().get("csrfToken", "")
    if not csrf:
        print("❌ csrf gagal"); return None, "csrf"
    msg = welcome_msg(addr, chain, basic_config_ts())
    form = {"chain": chain, "message": msg, "signature": sign(signer, msg, chain),
            "turnstileToken": tt, "version": "solana" if chain == "solana" else "2",
            "csrfToken": csrf, "callbackUrl": BASE + "/chat"}
    if invite:
        form["invite_code"] = invite.upper()  # modul 144534
    r = sess.post(f"{BASE}/api/auth/callback/{provider}", data=form,
                  headers=headers({"content-type": "application/x-www-form-urlencoded",
                                   "x-auth-return-redirect": "1"}), timeout=60)
    try:
        url = r.json().get("url", "?")
    except ValueError:
        print(f"❌ login resp: {r.status_code} {r.text[:200]}"); return None, "resp"
    if "error" in url:
        print(f"❌ login: {url}")
        return None, ("ratelimit" if "Configuration" in url else "auth")
    print(f"✅ login ok ({provider})")
    return {c.name: c.value for c in r.cookies}, None


def trpc_get(proc, ck, input_obj=None):
    url = f"{TRPC}/{proc}"
    if input_obj is not None:
        url += "?batch=1&input=" + urllib.parse.quote(json.dumps({"0": {"json": input_obj}}))
    return requests.get(url, headers=headers({"Cookie": ck}), timeout=30).json()


def trpc_post(proc, ck, payload):
    return requests.post(f"{TRPC}/{proc}", headers=headers({"Cookie": ck, "content-type": "application/json"}),
                         data=json.dumps({"json": payload}), timeout=30).json()


def first(r):
    return r[0] if isinstance(r, list) and r else (r if not isinstance(r, list) else {})


def tdata(r):
    return (((first(r) or {}).get("result") or {}).get("data") or {}).get("json") or {}


def terr(r):
    return (first(r) or {}).get("error")


# ==== USER STATE / JWT ====
def user_state(ck):
    d = tdata(trpc_get("user.getUserState", ck))
    if not d.get("userId"):
        return {}
    return d


def rest_headers(jwt):
    return {"accept": "application/json", "content-type": "application/json",
            "X-Ainft-Auth-Token": f"Bearer {jwt}", "Referer": BASE + "/chat"}


# ==== CLAIMS ====
def claim_signup_bonus(ck, addr, signer, chain):
    """1M — tRPC user.claimSignupBonus (combo proven: 1 token utk generateClaimToken+claim)."""
    if tdata(trpc_get("user.hasClaimedSignupBonus", ck)).get("hasClaimed"):
        print("ℹ️ signup bonus 1M: sudah pernah di-claim"); return True
    tt = get_turnstile_token()
    if not tt:
        return False
    et = tdata(trpc_post("user.generateClaimToken", ck, {"turnstileToken": tt})).get("encryptedToken")
    if not et:
        print("❌ generateClaimToken gagal"); return False
    msg = claim_msg(addr, chain)
    payload = {"address": addr, "chain": chain, "encryptedToken": et, "message": msg,
               "signature": sign(signer, msg, chain), "turnstileToken": tt, "type": "wallet",
               "version": "solana" if chain == "solana" else "0x45"}
    r = trpc_post("user.claimSignupBonus", ck, payload)
    err = terr(r)
    if err:
        print(f"❌ claim 1M: {err.get('message', err)}"); return False
    print(f"✅ CLAIM 1M OK: {json.dumps(r)[:300]}"); return True


def claim_registration_reward(jwt, ck, addr, signer, chain):
    """300K — REST /invite/registration-reward/claim (body EKSAK builder mod 319438)."""
    mr = requests.get(f"{TEAM}/api/activity/invite/my-registration", headers=rest_headers(jwt), timeout=30).json()
    rr = (mr.get("data") or {}).get("registration_reward") or {}
    if rr.get("claimed"):
        print("ℹ️ registration reward 300K: sudah di-claim"); return True
    if not rr.get("claimable"):
        print(f"ℹ️ registration reward: tidak claimable (invited? {bool((mr.get('data') or {}).get('invited'))})")
        return False
    et = tdata(trpc_post("user.generateClaimToken", ck, {})).get("encryptedToken")  # mutate {} — tanpa turnstile
    if not et:
        print("❌ generateClaimToken gagal"); return False
    tt = get_turnstile_token()
    if not tt:
        return False
    msg = claim_msg(addr, chain)
    body = {"signup_bonus": {
        "address": addr, "chain": chain, "browser_signals": snake_signals(BROWSER_SIGNALS),
        "client_fingerprint_hash": client_fingerprint_hash(BROWSER_SIGNALS),
        "encrypted_token": et, "message": msg, "signature": sign(signer, msg, chain),
        "turnstile_token": tt, "type": "wallet",
        "version": "solana" if chain == "solana" else "0x45"}}
    r = requests.post(f"{TEAM}/api/activity/invite/registration-reward/claim",
                      headers=rest_headers(jwt), data=json.dumps(body), timeout=30).json()
    if not r.get("success"):
        print(f"❌ claim 300K: {r.get('message')}"); return False
    print(f"✅ CLAIM 300K OK: {json.dumps(r.get('data'))[:300]}"); return True


# ==== API KEY / STATUS ====
def create_api_key(ck, name="hermes"):
    r = trpc_post("apiKey.createApiKey", ck, {"group": "default", "name": name})
    key = tdata(r).get("key") or tdata(r).get("apiKey")
    if terr(r) or not key:
        print(f"❌ apikey: {terr(r) or r}"); return None
    open("apikey_full.txt", "a").write(f"{key}\n")
    print(f"🔑 API key (apikey_full.txt): {key}")
    return key


def full_status(ck):
    st = user_state(ck)
    if not st:
        print("❌ session invalid"); return None
    jwt = st.get("apiAccessToken", "")
    print(f"👤 userId: {st.get('userId')}")
    pts = tdata(trpc_get("usage.points", ck))
    print(f"💰 points: {pts.get('points_balance')}")
    print(f"🎁 signup 1M claimed: {tdata(trpc_get('user.hasClaimedSignupBonus', ck)).get('hasClaimed')}")
    if jwt:
        AH = rest_headers(jwt)
        ic = requests.get(f"{TEAM}/api/activity/invite/center", headers=AH, timeout=30).json().get("data") or {}
        print(f"🎟️  invite code: {ic.get('invite_code')} (invitee credits: "
              f"{(ic.get('registration_reward') or {}).get('invitee_credits')})")
        mr = (requests.get(f"{TEAM}/api/activity/invite/my-registration", headers=AH, timeout=30)
              .json().get("data") or {})
        rr = mr.get("registration_reward") or {}
        print(f"🤝 invited: {mr.get('invited')} ({mr.get('invite_code') or '-'}) | "
              f"reward 300K: claimable={rr.get('claimable')} claimed={rr.get('claimed')}")
    return st


# ==== SELFTEST ====
def selftest():
    # 1. replikasi fingerprint hash vs nilai JS asli (validasi emulasi JSON.stringify)
    h = client_fingerprint_hash(BROWSER_SIGNALS)
    assert h == CLIENT_FP_HASH, f"cfh mismatch: {h} != {CLIENT_FP_HASH}"
    # 2. format pesan
    m = claim_msg("0x" + "12" * 20, "eth").split("\n")
    assert m[:4] == ["BAI welcome gift-claim", "Account:", "0x" + "12" * 20, "Chain ID: 0x1"] \
        and m[4].startswith("Nonce: ")
    ms = claim_msg("AddrSol", "solana")
    assert "Network: solana mainnet" in ms
    n = make_nonce()
    assert len(n) == 19 and n[:6].isupper() and n[6:].isdigit(), n
    # 3. signature roundtrip EVM
    acct = Account.from_key("0x" + "11" * 32)
    w = welcome_msg(acct.address, "eth", 1700000000000)
    sig = acct.sign_message(encode_defunct(text=w)).signature
    assert Account.recover_message(encode_defunct(text=w), signature=sig) == acct.address
    # 4. solana (kalau solders ada)
    try:
        from solders.keypair import Keypair
        kp = Keypair()
        s = kp.sign_message(b"x")
        assert s.verify(kp.pubkey(), b"x")  # pitfall: verify(pubkey, msg)
    except ImportError:
        print("(solders tidak ada — skip tes solana)")
    # 5. snake map lengkap
    ss = snake_signals(BROWSER_SIGNALS)
    assert len(ss) == 18 and ss["version"] == 1 and not ss["webdriver"]
    print("✅ selftest OK —", acct.address)


# ==== MAIN ====
def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if "--status" in args:
        s = json.load(open(SESSION_FILE))
        return full_status("; ".join(f"{k}={v}" for k, v in s["cookies"].items()))

    chain = "solana" if "--solana" in args else "eth"
    provider = "phantom" if chain == "solana" else \
        ("binance" if "--provider" in args and "binance" in args[args.index("--provider") + 1:][0:1] else "bitget")
    invite = args[args.index("--invite") + 1] if "--invite" in args else None
    use_warp = "--direct" not in args

    if "--reuse" in args:
        addr, signer, _ = load_last_wallet(chain)
        print(f"♻️  reuse wallet ({chain}): {addr}")
    else:
        addr, signer, mn = new_wallet(chain)
        save_wallet(addr, signer, mn, chain, invite)
        print(f"🔑 new wallet ({chain}): {addr}")
    if invite:
        print(f"🎟️  invite code: {invite.upper()}")

    cookies, _reason = login(addr, signer, chain, provider, invite, use_warp)
    if not cookies:
        return
    json.dump({"address": addr, "chain": chain, "cookies": cookies}, open(SESSION_FILE, "w"))

    ck = "; ".join(f"{k}={v}" for k, v in cookies.items())
    st = full_status(ck)
    if not st:
        return

    if "--apikey" in args:
        name = args[args.index("--apikey") + 1] if len(args) > args.index("--apikey") + 1 \
            and not args[args.index("--apikey") + 1].startswith("-") else "hermes"
        create_api_key(ck, name)

    if "--claim" in args:
        claim_signup_bonus(ck, addr, signer, chain)
        if st.get("apiAccessToken"):
            claim_registration_reward(st["apiAccessToken"], ck, addr, signer, chain)
        print("\n=== status akhir ===")
        full_status(ck)


if __name__ == "__main__":
    main()
