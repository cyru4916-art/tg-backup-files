#!/usr/bin/env python3
"""
abliteration_farm_win.py — Farm abliteration.ai API keys (Windows)

Requirements:
  pip install nodriver
  Google Chrome harus terinstall

Run:
  python abliteration_farm_win.py
"""
import asyncio, imaplib, email as emaillib, json, os, random, re, shutil, string, time, uuid
import nodriver as uc

# ── CONFIG ─────────────────────────────────────────────────
GMAIL_USER = "xxxx"
GMAIL_PASS = "xxxx"
EMAIL_DOM  = ""
PREFIX     = "abliteration_keys"

# Chrome path — auto-detect
CHROME_PATHS = [
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    os.path.expandvars(r"%LOCALAPPDATA%\Google"),
]
CHROME = next((p for p in CHROME_PATHS if os.path.exists(p)), None)

# Output dir — sama dengan lokasi script ini
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
# ───────────────────────────────────────────────────────────

BASE       = "https://abliteration.ai"
SIGNUP_URL = BASE + "/sign-up"


def rand_email():
    t = "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
    return f"{t}@{EMAIL_DOM}"


def rand_pw():
    low = "".join(random.choices(string.ascii_lowercase, k=5))
    dig = "".join(random.choices(string.digits, k=3))
    return f"Farm@{low}{dig}!X"


def gen_ulid():
    chars = "xxx"
    ts = int(time.time() * 1000)
    t_part = ""
    for _ in range(10):
        ts, r = divmod(ts, 32)
        t_part = chars[r] + t_part
    return t_part + "".join(random.choices(chars, k=16))


async def wait_ts(page, timeout=70):
    """Tunggu Turnstile auto-solve (IP residential = otomatis)."""
    for i in range(timeout):
        v = await page.evaluate(
            "(() => { const i=document.querySelector('[name=\"cf-turnstile-response\"]'); "
            "return i&&i.value&&i.value.length>20?i.value:null; })()"
        )
        if v: return v
        if i % 10 == 9:
            print(f"    tunggu Turnstile... {i+1}s")
        await asyncio.sleep(1)
    return None


def fetch_otp(max_wait=90):
    """Ambil OTP dari Gmail IMAP."""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        try:
            m = imaplib.IMAP4_SSL("imap.gmail.com")
            m.login(GMAIL_USER, GMAIL_PASS)
            m.select("INBOX")
            ids = None
            for sender in ["abliteration.ai", "noreply"]:
                _, ids = m.search(None, f'(FROM "{sender}" UNSEEN)')
                if ids[0]: break
            if ids and ids[0]:
                uid = ids[0].split()[-1]
                _, data = m.fetch(uid, "(RFC822)")
                msg = emaillib.message_from_bytes(data[0][1])
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body += part.get_payload(decode=True).decode(errors="ignore")
                else:
                    body = msg.get_payload(decode=True).decode(errors="ignore")
                m.store(uid, "+FLAGS", "\\Seen")
                m.logout()
                otp = re.search(r'\b(\d{6})\b', body)
                if otp: return otp.group(1)
            m.logout()
        except Exception as e:
            print(f"    imap: {e}")
        time.sleep(5)
    return None


async def jf(page, method, path, body=None, vn="_r", extra_headers=None):
    """Jalankan fetch() dari dalam browser — cookies ikut otomatis."""
    bjs = json.dumps(json.dumps(body)) if body else "undefined"
    hb = f"body: {bjs}," if body else ""
    extra_h = json.dumps(extra_headers or {})
    await page.evaluate(f"""
window.{vn}=null;
(async()=>{{
    try{{
        const r=await fetch({json.dumps(path)},{{
            method:{json.dumps(method)},
            credentials:'include',
            headers:{{'Content-Type':'application/json',...{extra_h}}},
            {hb}
        }});
        const t=await r.text();
        let b;try{{b=JSON.parse(t)}}catch(e){{b=t}}
        window.{vn}=JSON.stringify({{status:r.status,body:b}});
    }}catch(e){{window.{vn}=JSON.stringify({{error:e.message}});}}
}})();""")
    for _ in range(35):
        await asyncio.sleep(1)
        v = await page.evaluate(f"window.{vn}")
        if v: return json.loads(v)
    return None


async def farm_one(idx, run_id):
    email = rand_email()
    pw    = rand_pw()
    ulid  = gen_ulid()

    # Fresh profile per akun — hindari sesi lama
    tmp = os.environ.get("TEMP", "C:\\Temp")
    profile = os.path.join(tmp, f"abl_{run_id}_{idx}")
    if os.path.exists(profile):
        shutil.rmtree(profile, ignore_errors=True)

    print(f"\n  [{idx}] email : {email}")
    print(f"  [{idx}] pw    : {pw}")

    browser = await uc.start(
        browser_executable_path=CHROME,
        headless=False,
        user_data_dir=profile,
    )
    try:
        page = await browser.get(SIGNUP_URL)
        await asyncio.sleep(10)

        # 1. Tunggu Turnstile (IP Telkomsel = residential = auto-solve ~10s)
        print(f"  [{idx}] tunggu Turnstile...")
        ts = await wait_ts(page, timeout=70)
        if not ts:
            print(f"  [{idx}] ✗ Turnstile timeout")
            return None
        print(f"  [{idx}] ✓ Turnstile solved")

        # 2. Signup
        r1 = await jf(page, "POST", "/auth/password/sign-up",
                      {"email": email, "password": pw,
                       "signalsId": ulid, "turnstileToken": ts}, "_su")
        st1  = r1.get("status") if r1 else None
        b1   = (r1.get("body") or {}) if r1 else {}
        s1   = b1.get("status", "") if isinstance(b1, dict) else ""
        print(f"  [{idx}] signup: HTTP {st1} | {s1}")
        if st1 not in [200, 201]:
            return None

        # 3. OTP
        if s1 == "challenge":
            print(f"  [{idx}] tunggu OTP Gmail...")
            otp = fetch_otp(90)
            if not otp:
                print(f"  [{idx}] ✗ OTP timeout")
                return None
            print(f"  [{idx}] OTP: {otp}")
            r2 = await jf(page, "POST", "/auth/password/verify", {"code": otp}, "_ve")
            s2 = (r2.get("body") or {}).get("status", "") if r2 else ""
            print(f"  [{idx}] verify: {s2}")
            if s2 != "authenticated":
                return None
        elif s1 != "authenticated":
            print(f"  [{idx}] ✗ unexpected: {s1}")
            return None

        print(f"  [{idx}] ✓ authenticated")

        # 4. Session setup — tunggu dulu setelah verify, lalu retry
        print(f"  [{idx}] session setup...")
        await asyncio.sleep(8)  # beri waktu server proses akun baru
        for attempt in range(15):
            rs = await jf(page, "POST", "/api/console/v1/session/setup", {}, "_ss")
            st = rs.get("status") if rs else None
            print(f"  [{idx}] setup [{attempt+1}]: {st}")
            if st == 200: break
            if st == 409:
                # 409 = akun baru belum siap, tunggu lebih lama
                wait = 10 + attempt * 5
                print(f"  [{idx}] 409 belum siap, tunggu {wait}s...")
                await asyncio.sleep(wait)
            elif st == 429:
                # 429 = rate-limit, tunggu lebih lama
                wait = 60 + attempt * 15
                print(f"  [{idx}] 429 rate-limit, tunggu {wait}s...")
                await asyncio.sleep(wait)
            else:
                await asyncio.sleep(5)
        else:
            print(f"  [{idx}] ✗ session setup gagal")
            return None

        # 5. GET session → proj_id
        await asyncio.sleep(2)
        rg = await jf(page, "GET", "/api/console/v1/session", vn="_gs")
        proj_id = None
        if rg and rg.get("status") == 200:
            proj_ids = re.findall(r'proj_[a-zA-Z0-9_\-]+', json.dumps(rg.get("body", {})))
            if proj_ids: proj_id = proj_ids[0]
        if not proj_id:
            await asyncio.sleep(3)
            html = await page.evaluate("document.body.innerHTML + location.href")
            ids2 = re.findall(r'proj_[a-zA-Z0-9_\-]+', html)
            if ids2: proj_id = ids2[0]

        print(f"  [{idx}] proj_id: {proj_id}")
        if not proj_id: return None

        # 6. Create API key
        rk = await jf(page, "POST",
                      f"/api/console/v1/projects/{proj_id}/api-keys",
                      {"name": "farm"}, "_ck",
                      extra_headers={"Idempotency-Key": str(uuid.uuid4())})
        if rk:
            keys = re.findall(r'ak_[a-zA-Z0-9_\-]{20,}', json.dumps(rk))
            if keys:
                print(f"  [{idx}] ✓ KEY: {keys[0]}")
                return keys[0]

        # Fallback GET list
        rl = await jf(page, "GET",
                      f"/api/console/v1/projects/{proj_id}/api-keys", vn="_lk")
        if rl:
            keys2 = re.findall(r'ak_[a-zA-Z0-9_\-]{20,}', json.dumps(rl))
            if keys2:
                print(f"  [{idx}] ✓ KEY (list): {keys2[0]}")
                return keys2[0]

        print(f"  [{idx}] ✗ key tidak ditemukan")
        return None

    except Exception as e:
        print(f"  [{idx}] ✗ exception: {e}")
        return None
    finally:
        try: browser.stop()
        except: pass
        # Bersihkan profile
        try: shutil.rmtree(profile, ignore_errors=True)
        except: pass


async def main_async(count, run_n):
    out = os.path.join(OUT_DIR, f"{PREFIX}_{run_n}.txt")
    print(f"\n{'='*55}")
    print(f"  Abliteration Farm (Windows)")
    print(f"  Target  : {count} API key")
    print(f"  Output  : {out}")
    print(f"  Estimasi: ~{count * 40 // 60}m {(count*40)%60}s")
    print(f"{'='*55}\n")

    keys = []
    fail = 0
    for i in range(1, count + 1):
        print(f"[{i}/{count}] farming...")
        key = await farm_one(i, run_n)
        if key:
            keys.append(key)
            with open(out, "w", encoding="utf-8") as f:
                f.write("\n".join(keys) + "\n")
            print(f"  → ✓ tersimpan | total: {len(keys)}/{count}")
        else:
            fail += 1
            print(f"  → ✗ gagal | fail: {fail}")
        if i < count:
            print(f"  delay 60s sebelum akun berikutnya...")
            await asyncio.sleep(60)

    print(f"\n{'='*55}")
    print(f"  SELESAI: {len(keys)} berhasil / {fail} gagal")
    print(f"  File   : {out}")
    print(f"{'='*55}")
    if keys:
        print("\nAPI Keys yang didapat:")
        for k in keys:
            print(f"  {k}")


def main():
    print("=" * 55)
    print("  ABLITERATION.AI API KEY FARM (Windows)")
    print("=" * 55)

    # Cek Chrome
    if not CHROME:
        print("\n[ERROR] Google Chrome tidak ditemukan!")
        print("Install di: https://www.google.com/chrome/")
        input("Tekan Enter untuk keluar...")
        return
    print(f"\n[OK] Chrome: {CHROME}")
    print(f"[OK] Output: {OUT_DIR}")

    # Input jumlah target
    print()
    while True:
        try:
            count = int(input("Masukkan jumlah target API key: ").strip())
            if count > 0: break
            print("  Harus lebih dari 0.")
        except ValueError:
            print("  Input angka saja.")

    # Auto-detect run number
    n = 1
    while os.path.exists(os.path.join(OUT_DIR, f"{PREFIX}_{n}.txt")):
        n += 1
    print(f"\n[*] Run ke-{n} dimulai...\n")

    try:
        asyncio.run(main_async(count, n))
    except Exception as e:
        print(f"\n[ERROR] {e}")
        import traceback; traceback.print_exc()

    input("\nTekan Enter untuk keluar...")


if __name__ == "__main__":
    main()
