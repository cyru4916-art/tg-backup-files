#!/usr/bin/env python3
"""
TokenTable Auto-Register via Camoufox + Tempmail.lol + Proxy
=============================================================
Fitur:
  - Scrapegw Proxy integration (Browser & HTTP Requests)
  - Multi-threading support (ThreadPoolExecutor)
  - Isolated browser profile per thread
  - Auto save hasil ke saved.txt (JSON Lines format)

Penggunaan:
  python3 tt_register.py --count 3 --threads 2
"""

import time
import json
import sys
import os
import re
import uuid
import argparse
import threading
import urllib.request
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

from camoufox.sync_api import Camoufox

# --- CONFIGURATION ---
DEFAULT_REF_CODE = "TTPAVNSG0ZFC9"
PASSWORD         = "T3mpMa1l#2026x"
BASE_NAME        = "Alex Smiter"

# Proxy Config
PROXY_HOST = "HOSTNAME"
PROXY_PORT = "PORT"
PROXY_USER = "USERNAME"
PROXY_PASS = "PASSWORD"
PROXY_URL  = f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}:{PROXY_PORT}"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HEADERS    = {"User-Agent": USER_AGENT}

# Lock global untuk mencegah konflik penulisan ke saved.txt
file_lock = threading.Lock()

# Build Opener dengan Proxy untuk urllib (Tempmail API)
proxy_handler = urllib.request.ProxyHandler({'http': PROXY_URL, 'https': PROXY_URL})
url_opener = urllib.request.build_opener(proxy_handler)


def new_inbox():
    """Buat inbox temp mail baru via tempmail.lol (lewat proxy)."""
    url = "https://api.tempmail.lol/v2/inbox/create"
    req = urllib.request.Request(url, headers=HEADERS)
    with url_opener.open(req, timeout=25) as r:
        return json.loads(r.read().decode())


def get_emails(token):
    """Ambil email masuk berdasarkan token (lewat proxy)."""
    url = f"https://api.tempmail.lol/v2/inbox?token={token}"
    req = urllib.request.Request(url, headers=HEADERS)
    with url_opener.open(req, timeout=25) as r:
        return json.loads(r.read().decode()).get("emails", [])


def find_verify_link(emails):
    """Ekstrak link verifikasi email TokenTable."""
    for m in emails:
        blob = (m.get("body", "") + m.get("html", ""))
        links = re.findall(r"https://tokentable\.asia/[a-z/]*verify-email\?token=[a-f0-9]+", blob)
        if links:
            return links[0]
    return None


def save_result(data):
    """Simpan hasil registrasi ke saved.txt secara thread-safe."""
    with file_lock:
        with open("saved.txt", "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")


def register_worker(worker_id, ref_code):
    """Worker fungsi untuk 1 proses pendaftaran."""
    profile_dir = f"/tmp/camoufox_profile_{uuid.uuid4().hex[:8]}"
    os.makedirs(profile_dir, exist_ok=True)

    print(f"[{worker_id}] 🌐 Memulai pendaftaran via Proxy...")

    try:
        # 1. Buat inbox tempmail
        inbox = new_inbox()
        email, tok = inbox["address"], inbox["token"]
        print(f"[{worker_id}] Email: {email}")

        # 2. Jalankan Browser Camoufox dengan Proxy
        with Camoufox(
            headless=True,
            geoip=True,
            humanize=True,
            persistent_context=True,
            user_data_dir=profile_dir,
            proxy={
                "server": f"http://{PROXY_HOST}:{PROXY_PORT}",
                "username": PROXY_USER,
                "password": PROXY_PASS
            }
        ) as ctx:
            
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            # Buka link referral & form register
            page.goto(f"https://tokentable.asia/?ref={ref_code}",
                      wait_until="domcontentloaded", timeout=60000)
            time.sleep(3)

            page.goto("https://tokentable.asia/en/chat",
                      wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)

            # Fill Form
            page.fill("input[type=text]", BASE_NAME)
            page.fill("input[type=email]", email)
            page.fill("input[type=password]", PASSWORD)

            # Polling Cloudflare Turnstile token (max 15s)
            tlen = 0
            for _ in range(15):
                time.sleep(1)
                tlen = page.evaluate(
                    "()=>{const t=document.querySelector('input[name=cf-turnstile-response]');"
                    "return t&&t.value?t.value.length:0}"
                )
                if tlen > 0:
                    break

            print(f"[{worker_id}] Turnstile token: {tlen} chars")

            # Submit
            page.evaluate(
                "()=>{const b=[...document.querySelectorAll('button[type=submit]')]"
                ".find(e=>/Sign up free and start chatting/i.test(e.innerText));if(b)b.click();}"
            )
            time.sleep(8)

            txt = page.evaluate("document.body.innerText")
            logged = ("Sign Out" in txt) or (BASE_NAME in txt) or ("Alex" in txt)

            if not logged:
                print(f"[{worker_id}] ❌ Registrasi Gagal (Mungkin diblokir/Turnstile timeout).")
                return False

            print(f"[{worker_id}] ✅ Registrasi Awal Berhasil, Menunggu email verifikasi...")

            # 3. Polling Email Verifikasi
            verify_url = None
            for i in range(24):  # max ~2 menit
                time.sleep(5)
                try:
                    verify_url = find_verify_link(get_emails(tok))
                except Exception:
                    pass

                if verify_url:
                    break

            if not verify_url:
                print(f"[{worker_id}] ❌ Email verifikasi tidak kunjung tiba.")
                return False

            # 4. Verifikasi Email
            page.goto(verify_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)

            # 5. Ambil API Key dari Dashboard
            page.goto("https://tokentable.asia/en/dashboard",
                      wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)

            page.evaluate("()=>{const b=[...document.querySelectorAll('button')]"
                          ".find(e=>/API & integrations|API 與工具接入/i.test(e.innerText));if(b)b.click();}")
            time.sleep(2)
            page.evaluate("()=>{const b=[...document.querySelectorAll('button')]"
                          ".find(e=>e.innerText.trim()==='Show');if(b)b.click();}")
            time.sleep(2)

            api_key = page.evaluate("()=>localStorage.getItem('tt_api_key')")

            # 6. Susun & Simpan Data
            result_data = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "email": email,
                "password": PASSWORD,
                "referral": ref_code,
                "api_key": api_key,
                "base_url": "https://tokentable.asia/v1"
            }

            save_result(result_data)
            print(f"[{worker_id}] 🎉 SUKSES! API Key: {api_key} (Tersimpan ke saved.txt)")
            return True

    except Exception as err:
        print(f"[{worker_id}] 💥 Exception: {err}")
        return False

    finally:
        # Cleanup temporary profile folder
        import shutil
        shutil.rmtree(profile_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="TokenTable Auto-Register Bot with Proxy")
    parser.add_argument("--ref", type=str, default=DEFAULT_REF_CODE, help="Referral Code")
    parser.add_argument("--count", type=int, default=1, help="Total akun yang mau dibuat")
    parser.add_argument("--threads", type=int, default=1, help="Jumlah thread bersamaan")
    args = parser.parse_args()

    print("=" * 60)
    print(" TOKEN TABLE AUTOMATION TOOL (PROXY ENABLED)")
    print(f" Proxy Host : {PROXY_HOST}:{PROXY_PORT}")
    print(f" Ref Code   : {args.ref}")
    print(f" Target     : {args.count} akun")
    print(f" Threads    : {args.threads} worker")
    print("=" * 60)

    with ThreadPoolExecutor(max_workers=args.threads) as executor:
        futures = [
            executor.submit(register_worker, f"Worker-{i+1}", args.ref)
            for i in range(args.count)
        ]
        for future in futures:
            future.result()

    print("\n[Done] Semua tugas selesai diproses. Cek file saved.txt!")


if __name__ == "__main__":
    main()