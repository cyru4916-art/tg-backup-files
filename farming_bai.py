#!/usr/bin/env python3.12
"""
BAI (chat.b.ai) Auto Wallet Registration & API Key Generator
Features:
- Pure HTTP NextAuth SIWE Authentication
- Turnstile solver via Camoufox domain-route mocking (~3-4s per token)
- Automatic WARP SOCKS5 proxy (127.0.0.1:1080)
- Auto IP rotation via `warp-cli tunnel rotate-keys` every 3 accounts or on rate limit
- Output: wallet : {address} apikey : {apikey}
- Persistent storage in bai_api_keys.json & wallets.txt
"""

import os
import sys
import time
import json
import random
import argparse
import subprocess
import urllib.parse
import requests
from eth_account import Account
from eth_account.messages import encode_defunct
from mnemonic import Mnemonic
from camoufox.async_api import AsyncCamoufox
import asyncio

Account.enable_unaudited_hdwallet_features()

# ================= KONFIGURASI =================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_URL = "https://chat.b.ai"
TRPC_URL = f"{BASE_URL}/trpc/lambda"
TURNSTILE_SITEKEY = "0x4AAAAAADKhTSXIozuHjOoF"

RESULT_JSON = os.path.join(SCRIPT_DIR, "bai_api_keys.json")
WALLET_TXT = os.path.join(SCRIPT_DIR, "wallets.txt")

HTML_TURNSTILE_MOCK = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Solver</title>
    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
</head>
<body>
    <div class="cf-turnstile" style="background:white;width:70px;" data-sitekey="{TURNSTILE_SITEKEY}"></div>
</body>
</html>
"""


def base_headers(extra=None):
    h = {
        "accept": "*/*",
        "accept-language": "su,en-US;q=0.9,en;q=0.8,id;q=0.7",
        "sec-ch-ua": '"Not=A?Brand";v="99", "Google Chrome";v="151", "Chromium";v="151"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-origin",
        "Referer": f"{BASE_URL}/chat",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"
    }
    if extra:
        h.update(extra)
    return h


async def solve_turnstile_camoufox(timeout_seconds=40):
    """Solve Cloudflare Turnstile token via Camoufox domain-route mocking."""
    mock_url = f"{BASE_URL}/turnstile-solve/"
    async with AsyncCamoufox(headless=True, geoip=True) as browser:
        page = await browser.new_page()
        await page.route(
            mock_url,
            lambda route: route.fulfill(
                body=HTML_TURNSTILE_MOCK,
                status=200,
                headers={"content-type": "text/html"}
            )
        )
        await page.goto(mock_url)
        
        start_t = time.time()
        while time.time() - start_t < timeout_seconds:
            try:
                val = await page.input_value("[name=cf-turnstile-response]", timeout=500)
                if val:
                    return val
                try:
                    await page.locator("//div[@class='cf-turnstile']").click(timeout=300)
                except Exception:
                    pass
                await asyncio.sleep(0.3)
            except Exception:
                await asyncio.sleep(0.3)
    return None


def rotate_warp_ip():
    """Merotasi IP Cloudflare WARP via warp-cli tunnel rotate-keys."""
    try:
        subprocess.run(["warp-cli", "--accept-tos", "tunnel", "rotate-keys"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
        res = requests.get(
            "https://api.ipify.org",
            proxies={"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"},
            timeout=10
        )
        return res.text.strip()
    except Exception as e:
        return f"err: {e}"


def ensure_warp_active():
    """Memastikan service WARP berjalan dalam mode SOCKS5 proxy port 1080."""
    try:
        r = requests.get(
            "https://api.ipify.org",
            proxies={"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"},
            timeout=5
        )
        return True, r.text.strip()
    except Exception:
        pass

    try:
        subprocess.run(["systemctl", "start", "warp-svc"], check=False)
        time.sleep(2)
        subprocess.run(["warp-cli", "--accept-tos", "mode", "proxy"], check=False, stdout=subprocess.DEVNULL)
        subprocess.run(["warp-cli", "--accept-tos", "proxy", "port", "1080"], check=False, stdout=subprocess.DEVNULL)
        subprocess.run(["warp-cli", "--accept-tos", "connect"], check=False, stdout=subprocess.DEVNULL)
        time.sleep(3)
        r = requests.get(
            "https://api.ipify.org",
            proxies={"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"},
            timeout=5
        )
        return True, r.text.strip()
    except Exception as e:
        return False, str(e)


def first_or_dict(r):
    return r[0] if isinstance(r, list) and r else (r if not isinstance(r, list) else {})


def tdata(r):
    return (((first_or_dict(r) or {}).get("result") or {}).get("data") or {}).get("json") or {}


def terr(r):
    return (first_or_dict(r) or {}).get("error")


def trpc_post(proc, cookie_str, payload, sess):
    url = f"{TRPC_URL}/{proc}"
    r = sess.post(
        url,
        headers=base_headers({"Cookie": cookie_str, "content-type": "application/json"}),
        data=json.dumps({"json": payload}),
        timeout=25
    )
    try:
        return r.json()
    except Exception:
        return {}


def trpc_get(proc, cookie_str, sess, input_obj=None):
    url = f"{TRPC_URL}/{proc}"
    if input_obj is not None:
        url += "?batch=1&input=" + urllib.parse.quote(json.dumps({"0": {"json": input_obj}}))
    r = sess.get(url, headers=base_headers({"Cookie": cookie_str}), timeout=25)
    try:
        return r.json()
    except Exception:
        return {}


def create_single_account(proxy="socks5h://127.0.0.1:1080", provider="bitget", key_name="default", invite=None):
    """
    Eksekusi 1 akun:
    Generate Wallet -> Solve Turnstile -> Sign SIWE -> Login -> Extract API Key -> Save
    """
    # 1. Generate Wallet
    mn = Mnemonic("english").generate(strength=128)
    acct = Account.from_mnemonic(mn)
    address = acct.address
    privkey = acct.key.hex()

    # 2. Setup Session & Proxy
    sess = requests.Session()
    if proxy:
        sess.proxies.update({"http": proxy, "https": proxy})
    sess.headers.update(base_headers())

    # 3. Solve Turnstile
    tt = asyncio.run(solve_turnstile_camoufox())
    if not tt:
        return {"status": "error", "message": "Turnstile solver timeout"}

    # 4. Get CSRF Token
    try:
        csrf_res = sess.get(f"{BASE_URL}/api/auth/csrf", timeout=20).json()
        csrf = csrf_res.get("csrfToken", "")
    except Exception as e:
        return {"status": "error", "message": f"CSRF fetch error: {e}"}

    if not csrf:
        return {"status": "error", "message": "CSRF token empty"}

    # 5. Get Timestamp & Construct SIWE Message
    ts_url = f"{TRPC_URL}/basicConfig.getBasicConfig?batch=1&input=" + urllib.parse.quote(json.dumps({"0": {"json": {}}}))
    try:
        ts_res = sess.get(ts_url, timeout=20).json()
        ts = ts_res[0]["result"]["data"]["json"]["timestamp"]
    except Exception:
        ts = int(time.time() * 1000)

    exp = ts + 86400000
    exp_str = time.strftime("%Y-%m-%dT%H:%M:%S.", time.gmtime(exp / 1000)) + f"{exp % 1000:03d}Z"
    msg = (f"Welcome to BAI !\nhttps://chat.b.ai wants you to sign in with your account:\n{address}\n\n"
           f"Chain ID: 0x1\nExpiration Time: {exp_str}\nNonce: IKVJU0{ts}")
    sig = "0x" + acct.sign_message(encode_defunct(text=msg)).signature.hex()

    # 6. Post Auth Callback
    form_data = {
        "chain": "eth",
        "message": msg,
        "signature": sig,
        "turnstileToken": tt,
        "version": "2",
        "csrfToken": csrf,
        "callbackUrl": f"{BASE_URL}/chat"
    }
    if invite:
        form_data["invite_code"] = invite.upper()

    try:
        login_res = sess.post(
            f"{BASE_URL}/api/auth/callback/{provider}",
            data=form_data,
            headers={"content-type": "application/x-www-form-urlencoded", "x-auth-return-redirect": "1"},
            timeout=30
        )
        login_json = login_res.json()
    except Exception as e:
        return {"status": "error", "message": f"Login callback error: {e}"}

    redirect_url = login_json.get("url", "")
    if "error" in redirect_url:
        is_rate_limited = "Configuration" in redirect_url
        return {
            "status": "rate_limited" if is_rate_limited else "auth_failed",
            "message": f"Login failed redirect: {redirect_url}"
        }

    # 7. Extract Cookie String
    cookie_str = "; ".join(f"{c.name}={c.value}" for c in sess.cookies)

    # 8. Get User State & Points
    user_state = tdata(trpc_get("user.getUserState", cookie_str, sess))
    user_id = user_state.get("userId", "unknown")
    points_data = tdata(trpc_get("usage.points", cookie_str, sess))
    points = points_data.get("points_balance", 0)

    # 9. Create API Key
    ak_res = trpc_post("apiKey.createApiKey", cookie_str, {"group": "default", "name": key_name}, sess)
    ak_data = tdata(ak_res)
    api_key = ak_data.get("key") or ak_data.get("apiKey")

    if not api_key:
        err = terr(ak_res)
        return {"status": "error", "message": f"Create API key failed: {err}"}

    # 10. Save Record
    account_record = {
        "address": address,
        "privkey": privkey,
        "mnemonic": mn,
        "userId": user_id,
        "points": points,
        "apikey": api_key,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    # Append to JSON
    existing = []
    if os.path.exists(RESULT_JSON):
        try:
            with open(RESULT_JSON, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = []
    existing.append(account_record)
    with open(RESULT_JSON, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)

    # Append to TXT
    with open(WALLET_TXT, "a", encoding="utf-8") as f:
        f.write(f"Wallet: {address}\nPrivKey: {privkey}\nMnemonic: {mn}\nApiKey: {api_key}\n---\n")

    return {
        "status": "success",
        "address": address,
        "apikey": api_key,
        "points": points,
        "userId": user_id
    }


def main():
    parser = argparse.ArgumentParser(description="BAI Automated Account & API Key Generator")
    parser.add_argument("--count", "-c", type=int, default=1, help="Jumlah akun yang ingin dibuat (default: 1)")
    parser.add_argument("--proxy", "-p", type=str, default="socks5h://127.0.0.1:1080", help="Proxy URL (default: socks5h://127.0.0.1:1080)")
    parser.add_argument("--no-proxy", action="store_true", help="Koneksi langsung tanpa proxy (maks 3 akun per IP)")
    parser.add_argument("--invite", "-i", type=str, default=None, help="Kode invite / referral (opsional)")
    parser.add_argument("--provider", type=str, default="bitget", help="Provider wallet (default: bitget)")
    args = parser.parse_args()

    total_count = args.count

    proxy_target = None if args.no_proxy else args.proxy
    is_warp = proxy_target and "1080" in proxy_target

    print("=" * 60)
    print("      BAI CHAT AUTO-REGISTRATION & API KEY GENERATOR        ")
    print("=" * 60)
    print(f"[*] Target Akun  : {total_count}")
    print(f"[*] Provider     : {args.provider}")
    print(f"[*] Proxy        : {proxy_target or 'DIRECT (No Proxy)'}")

    if is_warp:
        ok, ip_info = ensure_warp_active()
        print(f"[*] WARP Status  : {'ACTIVE (' + ip_info + ')' if ok else 'GAGAL START (' + ip_info + ')'}")
    print("=" * 60 + "\n")

    successful_keys = []
    accounts_on_current_ip = 0

    for i in range(1, total_count + 1):
        # Auto-rotate WARP IP setiap 3 akun
        if is_warp and accounts_on_current_ip >= 3:
            print("[*] Batas 3 akun per IP tercapai, merotasi IP WARP...")
            new_ip = rotate_warp_ip()
            print(f"[+] IP WARP baru: {new_ip}")
            accounts_on_current_ip = 0

        print(f">>> [Akun {i}/{total_count}] Memproses...")
        res = create_single_account(proxy=proxy_target, provider=args.provider, invite=args.invite)

        if res.get("status") == "success":
            addr = res["address"]
            key = res["apikey"]
            successful_keys.append(res)
            accounts_on_current_ip += 1
            print(f"\n[HASIL] wallet : {addr} apikey : {key}\n")
        elif res.get("status") == "rate_limited":
            print(f"\n[!] RATE LIMITED! IP terkena batas pembuatan akun.")
            if is_warp:
                print("[*] Merotasi IP WARP sekarang...")
                new_ip = rotate_warp_ip()
                print(f"[+] IP WARP baru aktif: {new_ip}, mencoba ulang akun ke-{i}...")
                res_retry = create_single_account(proxy=proxy_target, provider=args.provider, invite=args.invite)
                if res_retry.get("status") == "success":
                    addr = res_retry["address"]
                    key = res_retry["apikey"]
                    successful_keys.append(res_retry)
                    accounts_on_current_ip = 1
                    print(f"\n[HASIL RETRY] wallet : {addr} apikey : {key}\n")
                else:
                    print(f"[-] Retry gagal: {res_retry.get('message')}")
            else:
                print("[-] Disarankan menggunakan proxy (WARP / SOCKS5).")
        else:
            print(f"[-] Gagal: {res.get('message')}")

        if i < total_count:
            delay = random.uniform(2, 4)
            time.sleep(delay)

    print("\n" + "=" * 60)
    print("                  REKAPITULASI HASIL                        ")
    print("=" * 60)
    for item in successful_keys:
        print(f"wallet : {item['address']} apikey : {item['apikey']}")
    print("=" * 60)
    print(f"[*] Total berhasil: {len(successful_keys)}/{total_count}")
    print(f"[*] Database JSON : {RESULT_JSON}")
    print(f"[*] Backup TXT    : {WALLET_TXT}")


if __name__ == "__main__":
    main()
