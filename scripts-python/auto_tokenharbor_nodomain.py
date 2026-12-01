#!/usr/bin/env python3
import os, sys, time, json, re, random, string, requests, asyncio, subprocess, traceback
from camoufox.async_api import AsyncCamoufox

# --- CONFIGURATION ---
BOT_TOKEN = "8958836043:***"
CHAT_ID = "7274708079"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RESULT_JSON = os.path.join(SCRIPT_DIR, "tokenharbor_keys_nodomain.json")
LOG_FILE = os.path.join(SCRIPT_DIR, "tokenharbor_nodomain.log")
BASE_URL = "https://tokenharbor.ai"
SIGNUP_URL = f"{BASE_URL}/login?mode=signup"
API_KEYS_URL = f"{BASE_URL}/dashboard/api-keys"  # Pastikan URL ini lengkap

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

def log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
    except: pass

def send_telegram(text):
    try:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
        requests.post(url, json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}, timeout=8)
    except: pass

def rotate_ip_adb():
    log("🔄 Rotating IP via ADB (Airplane Mode Method)...")
    try:
        subprocess.run(["adb", "shell", "cmd", "connectivity", "airplane-mode", "enable"], check=True)
        time.sleep(4)
        subprocess.run(["adb", "shell", "cmd", "connectivity", "airplane-mode", "disable"], check=True)
        log("⏳ Waiting for network stability...")
        for _ in range(20):
            try:
                requests.get("https://api.ipify.org", timeout=5)
                log("🌐 Internet restored!")
                return True
            except: time.sleep(3)
        return False
    except Exception as e:
        log(f"❌ ADB Error: {e}")
        return False

class MailTM:
    def __init__(self):
        self.api_url = "https://api.mail.tm"
        self.token = None

    def create_account(self):
        try:
            time.sleep(random.uniform(1, 2))
            log("DEBUG: Requesting domains from Mail.tm...")
            dom_resp = requests.get(f"{self.api_url}/domains", headers=BROWSER_HEADERS, timeout=15)
            dom_resp.raise_for_status()
            domains = dom_resp.json().get('hydra:member', [])
            if not domains:
                log("❌ Mail.tm replied: No domains available.")
                return None, None, "need_rotate_ip"
            domain = domains[0]['domain']
            log(f"DEBUG: Using domain {domain}")
            user = "th_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
            pw = "Pass_" + "".join(random.choices(string.ascii_letters + string.digits, k=10)) + "!99"
            email = f"{user}@{domain}"
            log(f"DEBUG: Creating account {email}...")
            resp = requests.post(f"{self.api_url}/accounts", json={"address": email, "password": pw}, headers=BROWSER_HEADERS, timeout=15)
            if resp.status_code in [200, 201]:
                t_resp = requests.post(f"{self.api_url}/token", json={"address": email, "password": pw}, headers=BROWSER_HEADERS, timeout=15)
                self.token = t_resp.json().get('token')
                return email, pw, "success"
            else:
                log(f"❌ Mail.tm account creation failed: {resp.status_code}")
        except Exception as e:
            log(f"❌ Mail.tm Critical Error: {e}")
        return None, None, "error"

    def poll_for_link(self, timeout=60):
        if not self.token: return None
        start_t = time.time()
        while time.time() - start_t < timeout:
            time.sleep(2)
            try:
                headers = {"Authorization": f"Bearer {self.token}", **BROWSER_HEADERS}
                res = requests.get(f"{self.api_url}/messages", headers=headers, timeout=5)
                msgs = res.json().get('hydra:member', [])
                if msgs:
                    msg_res = requests.get(f"{self.api_url}/messages/{msgs[0]['id']}", headers=headers, timeout=5)
                    text = msg_res.json().get('text', '')
                    m = re.search(r'https://tokenharbor\.ai/verify-email\?token=[^\\s"\'<>]+', text)
                    if m: return m.group(0).replace("&amp;", "&")
            except: pass
        return None

async def create_single_account():
    t_start = time.time()
    try:
        current_ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
    except: current_ip = "Unknown"

    mail = MailTM()
    email, pw, status = mail.create_account()
    if status == "need_rotate_ip": return {"status": "need_rotate_ip"}
    if status == "error" or not email: return {"status": "email_api_error"}

    log(f"\n[⚡] Target: {email} | IP: {current_ip}")
    try:
        # KONFIGURASI STEALTH
        async with AsyncCamoufox(headless=False, geoip=True) as browser:
            log("DEBUG: Browser opened. Applying Stealth Scripts...")
            page = await browser.new_page()

            # ============================================================
            # STEALTH INJECTION: Menghapus jejak AutomationControlled
            # ============================================================
            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
                window.chrome = {
                    runtime: {}
                });
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['en-US', 'en']
                });
                Object.defineProperty(navigator, 'plugins', {
                    get: () => [1, 2, 3]
                });
            """)
            # ============================================================

            log("DEBUG: Navigating to signup page...")
            await page.goto(SIGNUP_URL, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(random.uniform(1.5, 3.0))

            # Interaksi Manusia (Click -> Wait -> Type)
            log("DEBUG: Interacting with email field...")
            email_field = page.locator("input[name=email]")
            await email_field.click()
            await asyncio.sleep(random.uniform(0.5, 1.2))
            await email_field.type(email, delay=random.randint(100, 200))

            await asyncio.sleep(random.uniform(0.8, 1.8))

            log("DEBUG: Interacting with password field...")
            pw_field = page.locator("input[name=password]")
            await pw_field.click()
            await asyncio.sleep(random.uniform(0.5, 1.2))
            await pw_field.type(pw, delay=random.randint(100, 200))

            # TUNGGU TURNSTILE
            log("⏳ Waiting for Cloudflare Turnstile (12s)...")
            log("💡 TIPS: Jika centang belum muncul, bantu klik manual sekarang!")
            await asyncio.sleep(12)

            log("DEBUG: Clicking 'Create account' button...")
            await page.locator("button:has-text('Create account')").click()

            try:
                log("DEBUG: Waiting for dashboard URL...")
                await page.wait_for_url(re.compile(r"/dashboard"), timeout=15000)
                log("DEBUG: Dashboard reached!")
            except:
                body = await page.inner_text("body")
                if "too many sign-ups" in body.lower():
                    log("DEBUG: IP Limit detected.")
                    return {"status": "need_rotate_ip"}
                log(f"DEBUG: Dashboard not reached. Body snippet: {body[:100]}")
                return {"status": "error"}

            try:
                log("DEBUG: Clicking Verify email button...")
                await page.locator("button:has-text('Verify email')").click()
            except:
                log("DEBUG: Verify button not found/skipped.")

            log("DEBUG: Polling Mail.tm for link...")
            link = mail.poll_for_link()
            if not link:
                log("DEBUG: Link timeout.")
                return {"status": "email_timeout"}

            log(f"DEBUG: Link found. Navigating to verify...")
            await page.goto(link, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(3)

            log("DEBUG: Navigating to API Keys page...")
            await page.goto(API_KEYS_URL, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(3)

            btn = page.locator("button:has-text('+ New key'), button:has-text('Create key'), button:has-text('New key')")
            if await btn.count() > 0:
                log("DEBUG: Clicking '+ New Key'...")
                await btn.first.click()
                await asyncio.sleep(1.5)
                inp = page.locator("input[placeholder*='name' i]")
                if await inp.count() > 0:
                    log("DEBUG: Filling key name...")
                    await inp.first.fill("auto_key")
                    await asyncio.sleep(1)
                await page.locator("button[type='submit']").click()
                await asyncio.sleep(3)

            log("DEBUG: Extracting API key from body...")
            body = await page.inner_text("body")
            m = re.search(r'\b(thk_live_[A-Za-z0-9_-]{20,}|th-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,})\b', body)
            key = m.group(0) if m else "unknown"

            if key != "unknown":
                log(f"🎉 SUCCESS! Key: {key}")
                record = {"email": email, "password": pw, "api_key": key, "ip": current_ip}
                existing = []
                if os.path.exists(RESULT_JSON):
                    try:
                        with open(RESULT_JSON, "r") as f: existing = json.load(f)
                    except: pass
                existing.append(record)
                with open(RESULT_JSON, "w") as f: json.dump(existing, f, indent=2)
                send_telegram(f"⚡ <b>Success!</b>\nEmail: <code>{email}</code>\nKey: <code>{key}</code>")
                return {"status": "success"}
            else:
                log("❌ Key not found in body.")
                return {"status": "error"}

    except Exception:
        log(f"❌ CRITICAL BROWSER ERROR:\n{traceback.format_exc()}")
        return {"status": "error"}

def main():
    berhasil = 0
    gagal = 0
    while True:
        log(f"\n--- Attempt {berhasil + 1} ---")
        try:
            res = asyncio.run(create_single_account())
            status = res.get("status")
            if status == "success":
                berhasil += 1
                gagal = 0
                time.sleep(2)
            elif status == "need_rotate_ip":
                rotate_ip_adb()
                gagal = 0
            else:
                log(f"⚠️ Attempt failed with status: {status}")
                gagal += 1
                if gagal >= 5:
                    rotate_ip_adb()
                    gagal = 0
                time.sleep(2)
        except Exception as e:
            log(f"❌ Fatal loop error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()