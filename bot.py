#!/usr/bin/env python3
"""
AM Premium — Telegram Bot

Client ngobrol sama bot, bot yang jalanin aktivasi. Nggak ada menu CLI,
nggak ada copy-paste command. Semua fitur di am.py dipakai ulang lewat import.

ALUR (dari /generate):
  bot : "kirim gmail kamu"
  lu  : "aku@gmail.com"
  bot : kirim magic link, minta link aktivasi
  lu  : tempel link dari inbox
  bot : aktivasi premium + laporan detail

DEPENDENCI: Python 3.8+ stdlib doang (urllib), plus am.py sefolder.
  Termux:  pkg install python && python3 bot.py

ISI BOT_TOKEN di bawah, atau lewat env TELEGRAM_BOT_TOKEN.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# tanpa ini, output numpuk di buffer dan keliatan "gak ada apa-apa"
try:
    sys.stdout.reconfigure(line_buffering=True)
except AttributeError:
    pass

try:
    import am  # core firebase — dipakai ulang, jangan diganti

    AM_ERR = None
except Exception as e:  # am.py nggak ada / import gagal
    AM_ERR = f"{type(e).__name__}: {e}"
    am = None


# firebase key cadangan — dipakai kalau am.py belum punya key
FB_KEY = "AIzaSyDtG1AU22ErnQD60AzBAcaknySiz9_CEq0"
if am is not None and not getattr(am, "KEY", None):
    am.KEY = FB_KEY

# ============================================================ TELEGRAM
# ambik dari @BotFather:  /newbot
BOT_TOKEN = "isi_token_bot_disini"   # token dari Kovak
# fallback: token disimpan di file sefolder (aman, nggak kena mask shell)
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bot_token")
# whitelist chat id yang boleh pakai bot (kosongkan = siapa saja)
# contoh: ALLOWED = {6941372776}
ALLOWED = set()


def _load_token():
    """env -> literal -> file .bot_token. sekalian catat sumbernya."""
    global TOKEN_SOURCE
    env = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if env:
        TOKEN_SOURCE = "env TELEGRAM_BOT_TOKEN"
        return env
    if BOT_TOKEN:  # literal di baris atas file ini
        TOKEN_SOURCE = "literal di bot.py"
        return BOT_TOKEN
    try:
        t = open(TOKEN_FILE).read().strip()
        if t:
            TOKEN_SOURCE = f"file {os.path.basename(TOKEN_FILE)}"
            return t
    except OSError:
        pass
    TOKEN_SOURCE = "NGGAK ADA"
    return ""


TOKEN_SOURCE = "NGGAK ADA"
BOT_TOKEN = _load_token()
# ============================================================ TELEGRAM

API = f"https://api.telegram.org/bot{BOT_TOKEN}"

# state percakapan per chat
# {chat_id: {"state": "wait_email"|"wait_link", "email": str}}
FLOW = {}


def bot(method, **params):
    """panggil bot api. json dikirim sebagai body untuk GET/POST aman."""
    url = f"{API}/{method}"
    data = json.dumps(params).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"ok": False, "error_code": e.code, "description": raw[:200]}
    except Exception as e:
        return {"ok": False, "description": str(e)}


def say(chat_id, text):
    """kirim pesan. plain text — emoji yang bikin rapi, nggak perlu parse_mode."""
    return bot("sendMessage", chat_id=chat_id, text=text,
               disable_web_page_preview=True)


def ask(chat_id, text):
    """kirim + catat state berikutnya."""
    say(chat_id, text)


# ---------------------------------------------------------------- template

BAR = "━" * 24


def telcome():
    return (
        "🤖 *AM PREMIUM BOT*\n"
        "\n"
        "aktivasi premium Alight Motion lewat sini.\n"
        "\n"
        "perintah:\n"
        "/generate   — mulai aktivasi baru\n"
        "/status     — cek status akun kamu\n"
        "/list       — riwayat aktivasi kamu\n"
        "/stats      — statistik bot\n"
        "/cancel     — batalin langkah sekarang\n"
        "/help       — bantuan\n"
        "\n"
        "ketik /generate buat mulai."
    ).replace("*", "")


def t_want_email():
    return (
        "📧 *KIRIM GMAIL KAMU*\n"
        f"{BAR}\n"
        "contoh: aku@gmail.com\n"
        "\n"
        "pastikan gmail yang bisa dibuka inboxnya,\n"
        "nanti link aktivasi dikirim ke situ.\n"
        "\n"
        "ketik /cancel untuk batal."
    ).replace("*", "")


def t_link_sent(email):
    return (
        "📨 *LINK AKTIVASI TERKIRIM*\n"
        f"{BAR}\n"
        f"📧 Gmail       : {email}\n"
        f"⏳ Status      : menunggu inbox\n"
        "\n"
        "langkah kamu:\n"
        "1. buka gmail (cek spam kalau nggak ada)\n"
        "2. cari email *Sign in to Alight Creative*\n"
        "3. klik linknya, lalu copy URL dari browser\n"
        "4. tempel URL itu ke sini\n"
        "\n"
        "⏱ biasanya email masuk 8–15 detik\n"
        "ketik /cancel untuk batal."
    ).replace("*", "")


def t_want_link(email):
    return (
        "🔗 *KIRIM LINK AKTIVASINYA*\n"
        f"{BAR}\n"
        f"📧 Gmail : {email}\n"
        "\n"
        "tempel seluruh URL dari email tadi, contoh:\n"
        "`https://alightcreative.com/auth_action/?...oobCode=...`\n"
        "\n"
        "ketik /cancel untuk batal."
    )


def t_success(r):
    st = r.get("stats") or {}
    auto = "ON" if r.get("autoRenewing") else "OFF"
    now = time.strftime("%d %b %Y %H:%M", time.localtime())
    lines = [
        "✅ *PREMIUM AKTIF — 1 TAHUN*",
        BAR,
        f"📧 Gmail        : {r.get('email','-')}",
        f"👑 Status       : ACTIVE",
        f"🎯 Plan         : Alight Motion Pro",
        f"📅 Durasi       : 1 Tahun",
        f"📆 Berlaku s/d  : {r.get('until','-')}",
        f"🔄 Auto-renew   : {auto}",
        f"🔑 UID          : {r.get('uid','-')}",
        f"🧾 Order ID     : {r.get('order','-')}",
        f"🕐 Diaktifkan   : {now}",
        f"📊 Total akun   : {st.get('total','-')} (hari ini {st.get('today','-')})",
        BAR,
        "📲 sekarang buka app *Alight Motion*,",
        "    login pakai gmail di atas. premium langsung nempel.",
    ]
    return "\n".join(lines).replace("*", "")


def t_fail(email, stage, msg):
    return (
        "❌ *AKTIVASI GAGAL*\n"
        f"{BAR}\n"
        f"📧 Gmail : {email or '-'}\n"
        f"⚙️ Tahap : {stage}\n"
        f"⚠️ Error : {msg}\n"
        f"{BAR}\n"
        "ketik /generate buat coba lagi."
    ).replace("*", "")


def t_cancel():
    return "↩️ dibatalkan. ketik /generate kalau mau mulai lagi."


def t_not_allowed():
    return "🔒 bot ini private. chat id kamu nggak terdaftar."


# ---------------------------------------------------------------- cek status

def fmt_session(email, s):
    aktif = "✅ AKTIF" if s.get("until") else "—"
    return (
        "📋 *STATUS AKUN PREMIUM*\n"
        f"{BAR}\n"
        f"📧 Gmail        : {email}\n"
        f"👑 Status       : {aktif}\n"
        f"🎯 Plan         : Alight Motion Pro\n"
        f"📅 Berlaku s/d  : {s.get('until','-')}\n"
        f"🔑 UID          : {s.get('uid','-')}\n"
        f"🧾 Order ID     : {s.get('order','-')}\n"
        f"🕐 Aktivasi     : {s.get('activated_at','-').replace('T',' ')}\n"
        f"🔁 Reaktivasi   : {s.get('reactivated_at','-').replace('T',' ') or 'belum'}"
    ).replace("*", "")


# ---------------------------------------------------------------- handler

def handle_start(chat_id, args=""):
    say(chat_id, telcome())


def handle_generate(chat_id):
    FLOW[chat_id] = {"state": "wait_email", "email": None}
    ask(chat_id, t_want_email())


def handle_cancel(chat_id):
    FLOW.pop(chat_id, None)
    say(chat_id, t_cancel())


def handle_help(chat_id):
    say(chat_id, telcome())


def handle_stats(chat_id):
    try:
        s = json.load(open(am.STATS_FILE))
    except Exception:
        s = {"total": 0, "today": 0}
    sesi = am.load_sessions()
    body = (
        "📊 STATISTIK BOT\n"
        f"{BAR}\n"
        f"👑 total premium : {s.get('total',0)}\n"
        f"📅 hari ini       : {s.get('today',0)}\n"
        f"🗂 sesi tersimpan : {len(sesi)}\n"
        f"🕐 cek pada       : {time.strftime('%d %b %Y %H:%M')}"
    )
    say(chat_id, body)


def handle_status(chat_id, args):
    sesi = am.load_sessions()
    if args:
        email = args.strip().lower()
        s = sesi.get(email)
        if not s:
            say(chat_id, f"🔍 nggak ada sesi untuk {email}.\nketik /list buat lihat riwayat.")
            return
        say(chat_id, fmt_session(email, s))
        return

    # tanpa argumen -> sesi milik chat ini
    mine = [(k, v) for k, v in sesi.items() if v.get("chat_id") == chat_id]
    if not mine:
        say(chat_id, "🔍 kamu belum aktivasi di bot ini.\nketik /generate buat mulai.")
        return
    email, s = mine[-1]
    say(chat_id, fmt_session(email, s))


def handle_list(chat_id):
    sesi = am.load_sessions()
    mine = [(k, v) for k, v in sesi.items() if v.get("chat_id") == chat_id]
    if not mine:
        say(chat_id, "🗂 belum ada riwayat.\nklik /generate buat mulai.")
        return
    out = ["🗂 *RIWAYAT AKTIVASI KAMU*", BAR]
    for i, (k, v) in enumerate(mine, 1):
        out.append(f"{i}. {k}")
        out.append(f"   s/d {v.get('until','-')}  ·  {v.get('order','-')}")
    out.append(BAR)
    out.append(f"total: {len(mine)} akun")
    say(chat_id, "\n".join(out).replace("*", ""))


# ---------------------------------------------------------------- langkah alur

def step_receive_email(chat_id, text):
    email = text.strip().lower().rstrip(".,;")
    FLOW[chat_id] = {"state": "wait_link", "email": email}
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email):
        say(chat_id, "⚠️ format gmail belum bener.\ncontoh: aku@gmail.com\n\n"
                     "kirim lagi, atau /cancel buat batal.")
        FLOW[chat_id] = {"state": "wait_email", "email": None}
        return

    say(chat_id, "⏳ cek email + kirim magic link...")
    st, b = am.send_magic_link(email)
    if st != 200:
        msg = am.friendly(am.why(b))
        FLOW.pop(chat_id, None)
        say(chat_id, t_fail(email, "kirim link", msg))
        return

    say(chat_id, t_link_sent(email))
    say(chat_id, t_want_link(email))


def step_receive_link(chat_id, text, email):
    raw = text.strip()
    if not raw:
        say(chat_id, "⚠️ linknya kosong. tempel seluruh URL dari email.\n"
                     "atau /cancel buat batal.")
        return

    oob = am.extract_oob(raw)
    if not oob:
        say(chat_id,
            "⚠️ nggak ketemu *oobCode*-nya di link itu.\n"
            "pastiin tempel URL lengkap, dari `https://` sampai akhir.\n"
            "atau /cancel buat coba ulang.".replace("*", ""))
        return

    say(chat_id, "⏳ verifikasi link + aktivasi premium...")

    st, a = am.email_signin(email, oob)
    if st != 200:
        FLOW.pop(chat_id, None)
        say(chat_id, t_fail(email, "login", am.friendly(am.why(a))))
        return

    idt = a.get("idToken")
    uid = a.get("localId")

    st, v, order = am.verify_purchase(idt)
    ok = (st == 200) and isinstance(v, dict) and v.get("result", {}).get("status") == "success"

    sesi = am.load_sessions()
    if ok:
        res = v.get("result", {})
        expiry = res.get("expiryTimeMillis")
        until = time.strftime("%d %B %Y", time.localtime(expiry / 1000)) if expiry else "-"
        sesi[email] = {
            "uid": uid,
            "refresh": a.get("refreshToken"),
            "order": order,
            "activated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "until": until,
            "label": "bot",
            "chat_id": chat_id,
        }
        am.save_sessions(sesi)
        stats = am.bump_stats()
        FLOW.pop(chat_id, None)
        say(chat_id, t_success({
            "email": email, "uid": uid, "order": order,
            "until": until, "autoRenewing": res.get("autoRenewing"),
            "stats": stats,
        }))
    else:
        FLOW.pop(chat_id, None)
        say(chat_id, t_fail(email, "aktivasi premium", am.friendly(am.why(v))))


# ---------------------------------------------------------------- router

def dispatch(chat_id, text):
    if ALLOWED and chat_id not in ALLOWED:
        say(chat_id, t_not_allowed())
        return

    text = (text or "").strip()

    # perintah
    if text.startswith("/"):
        parts = text.split(None, 1)
        cmd = parts[0].split("@")[0].lower()
        args = parts[1] if len(parts) > 1 else ""
        table = {
            "/start": lambda: handle_start(chat_id, args),
            "/generate": lambda: handle_generate(chat_id),
            "/new": lambda: handle_generate(chat_id),
            "/go": lambda: handle_generate(chat_id),
            "/cancel": lambda: handle_cancel(chat_id),
            "/stop": lambda: handle_cancel(chat_id),
            "/status": lambda: handle_status(chat_id, args),
            "/cek": lambda: handle_status(chat_id, args),
            "/list": lambda: handle_list(chat_id),
            "/riwayat": lambda: handle_list(chat_id),
            "/stats": lambda: handle_stats(chat_id),
            "/help": lambda: handle_help(chat_id),
        }
        fn = table.get(cmd)
        if fn:
            fn()
        else:
            say(chat_id, "🤔 perintah nggak dikenal.\nketik /help buat lihat daftar.")
        return

    # pesan biasa -> tergantung state
    st = FLOW.get(chat_id)
    if not st:
        say(chat_id, "🤖 ketik /generate buat mulai aktivasi,\natau /help buat lihat semua perintah.")
        return

    if st["state"] == "wait_email":
        step_receive_email(chat_id, text)
    elif st["state"] == "wait_link":
        step_receive_link(chat_id, text, st["email"])


# ---------------------------------------------------------------- polling

def run():
    if AM_ERR:
        print("✗ am.py nggak bisa diimport.")
        print(f"  {AM_ERR}")
        print("  pastikan am.py SEFOLDER sama bot.py, lalu jalankan ulang.")
        return 1
    if not BOT_TOKEN:
        print("✗ token belum ketemu. cek urutan baca:")
        print("   1) env TELEGRAM_BOT_TOKEN")
        print("   2) BOT_TOKEN literal di bot.py")
        print(f"   3) file {TOKEN_FILE}")
        print("  jalankan:  python3 bot.py --check")
        return 1
    if not am.KEY:
        print("✗ Firebase API key nggak ketemu. lihat README.")
        return 1

    me = bot("getMe")
    if not me.get("ok"):
        print(f"✗ bot nggak bisa diakses: {me.get('description')}")
        print("  token kemungkinan salah / ada karakter kelebihan.")
        print("  jalankan:  python3 bot.py --check")
        return 1
    uname = me["result"].get("username", "?")

    print(f"\n  🤖 @{uname}  online")
    print(f"  📡 polling mulai (Ctrl+C buat berhenti)\n")

    offset = 0
    while True:
        try:
            r = bot("getUpdates", offset=offset, timeout=30,
                    allowed_updates=["message"])
        except Exception as e:
            print(f"  ! polling error: {e}")
            time.sleep(5)
            continue

        if not r.get("ok"):
            print(f"  ! getUpdates gagal: {r.get('description')}")
            time.sleep(5)
            continue

        for u in r.get("result", []):
            offset = u["update_id"] + 1
            msg = u.get("message")
            if not msg:
                continue
            chat_id = msg.get("chat", {}).get("id")
            text = msg.get("text") or ""
            if not chat_id:
                continue
            try:
                dispatch(chat_id, text)
            except Exception as e:
                try:
                    say(chat_id, f"❌ error tak terduga: {str(e)[:200]}")
                except Exception:
                    pass
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    """tes logika tanpa telegram — simulasi 1 percakapan penuh."""
    print("SELFTEST — simulasi alur /generate\n")
    if not am.KEY:
        print("  ✗ KEY nggak ketemu"); return 1

    chat_id = 12345
    fake_gmail = None

    # 1. /generate
    FLOW[chat_id] = {"state": "wait_email", "email": None}
    print("  [bot]", t_want_email().split("\n")[0])

    # 2. user kirim gmail (pakai tempmail biar inbox-nya kebaca)
    addr, meta, e = am.make_mailbox()
    if not addr:
        print(f"  ✗ mailbox gagal: {e}"); return 1
    print(f"  [lu ] {addr}")
    print(f"  [bot] {t_link_sent(addr).split(chr(10))[0]}")

    st, b = am.send_magic_link(addr)
    assert st == 200, f"send link gagal {st} {b}"
    print("  [..] magic link terkirim")

    # 3. inbox
    body, _ = am.inbox_poll(meta[0], meta[1], timeout=120)
    oob = am.extract_oob(body)
    if not oob:
        print("  ✗ oobCode nggak ketemu"); return 1
    print(f"  [lu ] <link dari inbox>  oobCode={oob[:16]}...")

    # 4. aktivasi
    st, a = am.email_signin(addr, oob)
    assert st == 200, f"signin gagal {st} {a}"
    st, v, order = am.verify_purchase(a.get("idToken"))
    ok = st == 200 and v.get("result", {}).get("status") == "success"
    assert ok, f"verify gagal {st} {v}"

    res = v.get("result", {})
    expiry = res.get("expiryTimeMillis")
    until = time.strftime("%d %B %Y", time.localtime(expiry / 1000))
    sesi = am.load_sessions()
    sesi[addr] = {"uid": a.get("localId"), "refresh": a.get("refreshToken"),
                  "order": order, "activated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "until": until, "label": "selftest", "chat_id": chat_id}
    am.save_sessions(sesi)
    stats = am.bump_stats()

    print()
    print(t_success({"email": addr, "uid": a.get("localId"), "order": order,
                     "until": until, "autoRenewing": res.get("autoRenewing"),
                     "stats": stats}))
    print()
    print("  [bot] status akun:")
    print(fmt_session(addr, sesi[addr]))
    print("\n✓ selftest lulus")
    return 0


def check():
    """diagnotik: kenapa bot nggak jalan. token nggak pernah dicetak utuh."""
    ok_all = True
    print("\n  DIAGNOSTIK BOT\n  " + "─" * 40)

    # 1. python
    v = sys.version_info
    print(f"  [1] python          : {v.major}.{v.minor}.{v.micro}")
    if (v.major, v.minor) < (3, 8):
        print("        ✗ butuh python 3.8+")
        ok_all = False
    else:
        print("        OK")

    # 2. folder kerja
    here = os.path.dirname(os.path.abspath(__file__))
    print(f"  [2] folder          : {here}")

    # 3. am.py
    print(f"  [3] am.py           : ", end="")
    if AM_ERR:
        print(f"GAGAL ({AM_ERR})")
        print("        ✗ taruh am.py sefolder dengan bot.py")
        ok_all = False
    elif am is None:
        print("GAGAL (import)")
        ok_all = False
    else:
        print("OK")

    # 4. firebase key
    print("  [4] firebase key    : ", end="")
    if am is None:
        print("lewat (am.py gagal)")
        ok_all = False
    elif am.KEY:
        print(f"OK ({am.KEY[:8]}...{am.KEY[-4:]}, {len(am.KEY)} char)")
    else:
        print("NGGAK KETEMU")
        print("        ✗ set FIREBASE_KEY atau taruh am-reverse/am.js")
        ok_all = False

    # 5. token
    print("  [5] token           : ")
    if not BOT_TOKEN:
        print(f"        sumber: NGGAK ADA")
        print(f"        ✗ isi salah satu (yang paling gampang file):")
        print(f"           echo 'TOKEN' > {os.path.join(here, '.bot_token')}")
        print(f"           export TELEGRAM_BOT_TOKEN='TOKEN'")
        print(f"           atau isi BOT_TOKEN literal di bagian atas bot.py")
        ok_all = False
    else:
        print(f"        sumber : {TOKEN_SOURCE}")
        print(f"        panjang: {len(BOT_TOKEN)} char")
        print(f"        bentuk : {BOT_TOKEN[:6]}...{BOT_TOKEN[-3:]}")
        weird = re.sub(r"[A-Za-z0-9:_\-]", "", BOT_TOKEN)
        if weird:
            print(f"        ✗ ada karakter aneh: {weird!r}")
            ok_all = False
        elif len(BOT_TOKEN) < 40:
            print(f"        ✗ kependekan — token telegram asli ~46 char")
            print(f"           biasanya kena mask/shell jadi '***'")
            ok_all = False
        elif " " in BOT_TOKEN or "\n" in BOT_TOKEN or "\t" in BOT_TOKEN:
            print("        ✗ ada spasi/newline — kemungkinan kelebihan baris")
            ok_all = False
        else:
            print("        OK")

    # 6. getMe
    print("  [6] getMe           : ", end="")
    if not BOT_TOKEN:
        print("lewat (token kosong)")
        ok_all = False
    else:
        me = bot("getMe")
        if me.get("ok"):
            r = me["result"]
            print(f"OK  @{r.get('username')}  ({r.get('first_name')})")
        else:
            print(f"GAGAL — {me.get('description')}")
            ok_all = False

    print("  " + "─" * 40)
    print("  " + ("✓ SEMUA OK — jalankan: python3 bot.py" if ok_all
                   else "✗ ADA MASALIH — perbaiki dulu poin yang ✗ di atas"))
    print()
    return 0 if ok_all else 1


# ---------------------------------------------------------------- main

def main():
    if "--selftest" in sys.argv:
        if AM_ERR:
            print(f"✗ am.py gagal: {AM_ERR}")
            return 1
        return selftest()
    if "--check" in sys.argv or "-c" in sys.argv:
        return check()
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        print("pilihan:")
        print("  (tanpa argumen)   jalankan bot / menu polling")
        print("  --check           diagnotik kenapa bot gagal jalan")
        print("  --selftest        tes 1 siklus aktivasi tanpa telegram")
        print("  --help            bantuan ini")
        return 0
    return run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n  berhenti.")
        sys.exit(130)
