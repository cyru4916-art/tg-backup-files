#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reCAPTCHA-V2-solver.py — solver reCAPTCHA v2 lokal, keyless, tanpa API key.

File entry-point tunggal untuk engine reCaptchaV2 yang sudah teruji
(10/10 mint pada run referensi, mean 17.0 s — lihat README engine).

Engine tidak diduplikasi di file ini: skrip OTOMATIS menemukan paket
`recaptchav2` (path env RECAPTCHA_V2_SRC, folder skrip ini, atau
/root/tools/reCaptchaV2) dan otomatis pindah ke interpreter venv yang punya
dep browser (patchright) kalo interpreter sekarang belum punya.

Perintah
--------
  health                          cek engine, dep, proxy (redacted), state file
  mint    --url URL [--attempts N] [--save FILE] [--json]
                                  solve sampai token, token di-save / di-stdout
  solve   --url URL [--fill SEL=VAL ...] [--submit-selector S] [--attempts N] [--json]
                                  end-to-end: mint -> isi form -> submit -> verdict
                                  browser (SERVER_ACCEPTED cuma kalo target sendiri
                                  yang pindah halaman)
  spend   --url URL --token-file F|TOKEN [--page P] [--field F] [--data k=v ...]
                                  [--expect STR] [--reject STR] [--json]
                                  konsumsi token mentah via HTTP (stdlib):
                                  GET page (cookie+csrf) -> POST urlencoded
  test    --url URL [--n N] [--cap S] [--stop-on-fail] [--json-out F]
                                  harness reliabilitas + histogram kegagalan

Exit code: 0 ok/token/accepted · 2 usage · 3 NO_TOKEN · 4 server rejected
           5 inconclusive (spend) · 6 dep/engine hilang

Aturan wajib (dari README engine)
---------------------------------
* Same-egress: IP yang MENYUAPIN token harus IP yang MENGELUARKANNYA.
  Proxy (kalo dipakai) via env RECAPTCHA_V2_PROXY, JANGAN beda saat spend.
* Token hidup ~120 s dan sekali pakai — spend SEGERA setelah mint.
* Audio butuh faster-whisper lokal (int8 cpu, $0); image grid butuh stack
  voter (rcap-core / recognizer / ultralytics). `health` menunjukkan mana
  yang hilang.
* Headless default; RECAPTCHA_V2_HEADLESS=0 buka jendela.

Contoh
------
  python3 reCAPTCHA-V2-solver.py health
  python3 reCAPTCHA-V2-solver.py mint --url https://target/register --save tok.txt
  python3 reCAPTCHA-V2-solver.py solve --url https://target/register \\
      --fill '#email=a@b.c' --fill '#password=x' --attempts 5
  python3 reCAPTCHA-V2-solver.py spend --url https://target/auth/register \\
      --page https://target/register --token-file tok.txt \\
      --data captcha=recaptchav2 --reject 'Invalid Captcha'
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
KNOWN_SRC = [
    os.environ.get("RECAPTCHA_V2_SRC", ""),
    str(HERE),
    "/root/tools/reCaptchaV2",
    str(Path.home() / "tools" / "reCaptchaV2"),
]
KNOWN_VENV_PY = [
    os.environ.get("RECAPTCHA_V2_PYTHON", ""),
    "/root/venvs/recognizer/bin/python",
    str(Path.home() / "venvs/recognizer/bin/python"),
]
REEXEC_FLAG = "RECAPTCHA_V2_SOLVER_REEXEC"

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


# --------------------------------------------------------------- bootstrap
def _have(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:
        return False


def _find_engine() -> str | None:
    try:
        import recaptchav2  # noqa: F401
        return "<installed>"
    except Exception:
        pass
    for c in KNOWN_SRC:
        if c and (Path(c) / "recaptchav2" / "__init__.py").exists():
            return c
    return None


def bootstrap(need_browser: bool = True) -> None:
    """Pastikan engine ke-load + (kalo perlu) interpreter yang punya dep."""
    if need_browser and not _have("patchright") and not os.environ.get(REEXEC_FLAG):
        for py in KNOWN_VENV_PY:
            if py and Path(py).exists():
                os.environ[REEXEC_FLAG] = "1"
                print(f"[bootstrap] re-exec di {py}", file=sys.stderr)
                os.execv(py, [py, str(Path(__file__).resolve())] + sys.argv[1:])
        print("ERROR: patchright tidak ada dan venv tidak ditemukan. "
              "Jalankan dengan interpreter venv engine, mis. "
              "/root/venvs/recognizer/bin/python "
              f"{Path(__file__).name} ...", file=sys.stderr)
        raise SystemExit(6)
    src = _find_engine()
    if src is None:
        print("ERROR: paket engine `recaptchav2` tidak ditemukan. Set "
              "RECAPTCHA_V2_SRC=/path/ke/reCaptchaV2 (folder yang berisi "
              "paket recaptchav2/) lalu jalankan ulang.", file=sys.stderr)
        raise SystemExit(6)
    if src != "<installed>" and src not in sys.path:
        sys.path.insert(0, src)


def _close_engine() -> None:
    try:
        from recaptchav2 import engine
        engine.close()
    except Exception:
        pass


# ------------------------------------------------- preflight + self-reboot
def preflight(url: str) -> str | None:
    """Cek egress BISA capai target sebelum bakar attempt solve.

    Return pesan error (exit 6) atau None kalau target terjangkau.
    Kegagalan TLS 'wrong version number' + redirect cujo.io = blokir ISP.
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as r:
            r.read(512)
        return None
    except urllib.error.HTTPError:
        return None  # HTTP error = server jawab = jalur TLS sehat
    except Exception as exc:
        detail = str(exc)
        # buktikan blokir ISP: port 80 biasanya di-redirect ke block page
        isp_block = ""
        try:
            req80 = urllib.request.Request(
                "http://" + urllib.parse.urlparse(url).netloc + "/",
                headers={"User-Agent": UA})
            opener = urllib.request.build_opener()
            opener.addheaders = [("User-Agent", UA)]
            # jangan ikut redirect ke domain block
            class _No(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):  # noqa: N802
                    return None
            op = urllib.request.build_opener(_No)
            op.open(req80, timeout=10)
        except urllib.error.HTTPError as he:
            loc = he.headers.get("Location", "") or ""
            if "cujo.io" in loc or "warn.html" in loc:
                isp_block = " -> EGRESS DIBLOKIR ISP (block page cujo.io)"
        except Exception:
            pass
        if "wrong version number" in detail or "SSL" in detail or isp_block:
            return (f"egress tidak bisa TLS ke {url}: {detail}{isp_block}\n"
                    "Fix: set RECAPTCHA_V2_PROXY=scheme://user:pass@host:port "
                    "(token & spend dari egress yang SAMA) atau ganti IP host.")
        return None  # masalah sementara biar engine yang coba


def _dead_state(exc: BaseException) -> bool:
    """Engine bug terdokumentasi: rebuild setelah browser mati manggil
    sync_playwright().start() pas loop hijau pertama masih 'running' ->
    Error 'Sync API inside the asyncio loop'. State mati total di proses
    ini; sisa attempt harus jalan di proses BERSIH (cookie ada di disk)."""
    return "Sync API inside the asyncio loop" in str(exc)


def _reboot(reason: str) -> None:
    """Re-exec diri sendiri untuk sisa attempt. Bounded: max 2 reboot."""
    n = int(os.environ.get("RECAPTCHA_V2_SOLVER_REBOOT", "0"))
    if n >= 2:
        raise SystemExit(3)
    env = dict(os.environ)
    env["RECAPTCHA_V2_SOLVER_REBOOT"] = str(n + 1)
    env.pop(REEXEC_FLAG, None)
    print(f"[solver] state browser mati ({reason}) -> reboot proses "
          f"{n + 1}/2, sisa attempt lanjut di proses bersih",
          file=sys.stderr)
    os.execve(sys.executable,
              [sys.executable, str(Path(__file__).resolve())] + sys.argv[1:],
              env)


# ----------------------------------------------------------------- commands
def cmd_health(a: argparse.Namespace) -> int:
    # re-exec ke venv engine kalo perlu, supaya dep yang dilaporkan = dep
    # asli yang DIPAKAI solver (bukan python3 sistem).
    bootstrap(need_browser=True)
    from recaptchav2 import config
    try:
        from recaptchav2 import engine
        print(f"engine        : {engine.engine_name()}")
    except Exception as exc:
        print(f"engine        : ERROR ({type(exc).__name__}: {exc})")
    print(f"headless      : {config.HEADLESS}")
    if config.PROXY:
        m = config.PROXY.split("@")[-1]
        scheme = config.PROXY.split("://", 1)[0] if "://" in config.PROXY else "http"
        print(f"proxy         : {scheme}://{m} [credentials redacted]")
    else:
        print("proxy         : none (same-egress default)")
    print(f"state file    : {config.STATE_FILE} "
          f"({'exists' if os.path.exists(config.STATE_FILE) else 'new'})")
    print(f"tile cache    : {config.CACHE_FILE}")
    print(f"page url      : {a.url or config.PAGE_URL or '(set --url)'}")
    missing = 0
    for mod, hint in (("patchright", "pip install patchright"),
                      ("faster_whisper", "pip install faster-whisper  # jalur audio"),
                      ("rcap_core", "pip install rcap-core  # voter image"),
                      ("recognizer", "pip install recognizer  # voter image"),
                      ("ultralytics", "pip install ultralytics  # voter image")):
        ok = _have(mod)
        missing += 0 if ok else 1
        print(f"dep {mod:<15}: {'ok' if ok else 'MISSING -> ' + hint}")
    return 0 if missing == 0 else 6


def cmd_mint(a: argparse.Namespace) -> int:
    bootstrap(need_browser=True)
    from recaptchav2 import engine
    blocked = preflight(a.url)
    if blocked:
        print(f"PREFLIGHT GAGAL:\n{blocked}", file=sys.stderr)
        return 6
    t0 = time.time()
    try:
        res = engine.mint(a.url, attempts=a.attempts)
    except Exception as exc:
        if _dead_state(exc):
            _reboot(f"{type(exc).__name__}")
        raise
    res["wall_seconds"] = round(time.time() - t0, 1)
    token = res.get("token") or ""
    out = {"ok": bool(token), "len": len(token), "seconds": res.get("seconds"),
           "wall_seconds": res["wall_seconds"], "engine": res.get("engine"),
           "error": res.get("error"), "attempt": res.get("attempt")}
    if a.json:
        out["token"] = token
        print(json.dumps(out, indent=1))
    else:
        print(f"RESULT: {'TOKEN' if token else 'NO_TOKEN'} len={len(token)} "
              f"wall={res['wall_seconds']}s engine={res.get('engine')} "
              f"error={res.get('error')}", file=sys.stderr)
        if token:
            print(token)
    if token and a.save:
        Path(a.save).write_text(token)
        print(f"saved -> {a.save}", file=sys.stderr)
    return 0 if token else 3


def cmd_solve(a: argparse.Namespace) -> int:
    """Mint segar -> isi form -> submit di browser -> verdict target."""
    bootstrap(need_browser=True)
    from recaptchav2 import consumer
    blocked = preflight(a.url)
    if blocked:
        print(f"PREFLIGHT GAGAL:\n{blocked}", file=sys.stderr)
        return 6
    try:
        out = consumer.spend(a.url, fills=a.fill, mint_attempts=a.attempts,
                             submit_selector=a.submit_selector)
    except Exception as exc:
        if _dead_state(exc):
            _reboot(f"{type(exc).__name__}")
        raise
    pick = {k: out.get(k) for k in
            ("verdict", "token_len", "token_age_s", "url", "alerts", "error")}
    if a.json:
        print(json.dumps(pick, indent=1, ensure_ascii=False))
    else:
        print("RESULT:", json.dumps(pick, indent=1, ensure_ascii=False))
    v = out.get("verdict")
    return 0 if v == "SERVER_ACCEPTED" else (4 if v == "SERVER_REJECTED" else 3)


def _extract_csrf(html: str) -> str:
    m = re.search(r'name="csrf_token_name"\s+value="([a-f0-9]+)"', html)
    return m.group(1) if m else ""


def _extract_alerts(html: str) -> list[str]:
    alerts = re.findall(r'class="[^"]*alert[^"]*"[^>]*>(.*?)</div>',
                        html, re.S | re.I)
    cleaned = []
    for block in alerts[:6]:
        txt = re.sub(r"<[^>]+>", " ", block)
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            cleaned.append(txt[:200])
    if not cleaned:
        cleaned = [re.sub(r"\s+", " ", t).strip()[:200]
                   for t in re.findall(r"<p>([^<]{1,200})</p>", html)[:5]]
    return cleaned


def cmd_spend(a: argparse.Namespace) -> int:
    """Konsumsi token via HTTP murni (stdlib) — buka cookie+csrf dulu, POST,
    lalu nilai respons pakai heuristik reject/expect/redirect."""
    token = a.token
    if a.token_file:
        token = Path(a.token_file).read_text().strip()
    if not token:
        print("ERROR: butuh --token atau --token-file", file=sys.stderr)
        return 2

    data: dict[str, str] = {}
    for kv in a.data:
        if "=" not in kv:
            print(f"ERROR: --data harus k=v, dapat {kv!r}", file=sys.stderr)
            return 2
        k, v = kv.split("=", 1)
        data[k] = v
    data[a.field] = token

    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.addheaders = [("User-Agent", UA),
                     ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")]

    page = a.page or a.url
    csrf = ""
    try:
        with op.open(page, timeout=a.timeout) as r:
            html = r.read().decode("utf-8", "replace")
        csrf = _extract_csrf(html)
    except Exception as exc:
        print(f"[spend] GET {page} gagal: {type(exc).__name__}: {exc}",
              file=sys.stderr)
    if csrf and "csrf_token_name" not in data:
        data["csrf_token_name"] = csrf

    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(a.url, data=body, headers={"Referer": page})
    t0 = time.time()
    status, final_url, text, err = 0, "", "", ""
    try:
        with op.open(req, timeout=a.timeout) as r:
            status, final_url = r.status, r.url
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status, final_url = e.code, getattr(e, "url", "") or a.url
        try:
            text = e.read().decode("utf-8", "replace")
        except Exception:
            text = ""
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"

    rejected = bool(a.reject) and a.reject in text
    expected = bool(a.expect) and a.expect in text
    redirected = bool(final_url) and final_url.rstrip("/") != a.url.rstrip("/")
    if rejected:
        verdict = "SERVER_REJECTED"
    elif expected or (redirected and not a.expect):
        verdict = "NO_REJECT_MARKER"
    elif err or status == 0:
        verdict = "ERROR"
    else:
        verdict = "INCONCLUSIVE"

    out = {"ok": verdict in ("NO_REJECT_MARKER",), "verdict": verdict,
           "status": status, "final_url": final_url, "redirected": redirected,
           "elapsed_s": round(time.time() - t0, 2), "reject_marker": a.reject,
           "expect_marker": a.expect or None, "alerts": _extract_alerts(text),
           "error": err or None, "body_len": len(text)}
    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))
    else:
        print(json.dumps(out, indent=1, ensure_ascii=False))
    return {"NO_REJECT_MARKER": 0, "SERVER_REJECTED": 4,
            "INCONCLUSIVE": 5, "ERROR": 3}[verdict]


def cmd_test(a: argparse.Namespace) -> int:
    bootstrap(need_browser=True)
    from recaptchav2 import config, harness
    timeout = (config.default_timeout_s(a.n) if a.timeout is None
               else a.timeout)
    print(f"[test] n={a.n} cap={a.cap}s timeout={timeout}s "
          f"stop-on-fail={a.stop_on_fail}", flush=True)
    summary = harness.run(a.url, n=a.n, cap_s=a.cap,
                          stop_on_fail=a.stop_on_fail, timeout_s=timeout)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(summary, indent=1))
        print(f"wrote {a.json_out}")
    if a.json:
        print(json.dumps(summary, indent=1))
    return 0 if summary.get("tokens", 0) > 0 else 3


# -------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass
    ap = argparse.ArgumentParser(
        prog="reCAPTCHA-V2-solver.py",
        description="Solver reCAPTCHA v2 lokal & keyless (engine reCaptchaV2). "
                    "Same-egress, token sekali pakai ~120 s, tanpa API key.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("health", help="cek engine + dependency")
    h.add_argument("--url", default=os.environ.get("RECAPTCHA_V2_PAGE_URL", ""))
    h.set_defaults(func=cmd_health)

    m = sub.add_parser("mint", help="solve sampai dapat token")
    m.add_argument("--url", default=os.environ.get("RECAPTCHA_V2_PAGE_URL", ""))
    m.add_argument("--attempts", type=int, default=5)
    m.add_argument("--save", default="")
    m.add_argument("--json", action="store_true")
    m.set_defaults(func=cmd_mint)

    s = sub.add_parser("solve", help="mint + isi form + submit (browser) -> verdict")
    s.add_argument("--url", default=os.environ.get("RECAPTCHA_V2_PAGE_URL", ""))
    s.add_argument("--attempts", type=int, default=5)
    s.add_argument("--fill", action="append", default=[], metavar="SELECTOR=VALUE")
    s.add_argument("--submit-selector", default="form button[type=submit]")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_solve)

    p = sub.add_parser("spend", help="konsumsi token via HTTP (cookie+csrf otomatis)")
    p.add_argument("--url", required=True, help="endpoint POST (mis. .../auth/register)")
    p.add_argument("--page", default="", help="halaman form utk cookie+csrf (default: --url)")
    p.add_argument("--token", default="")
    p.add_argument("--token-file", default="")
    p.add_argument("--field", default="g-recaptcha-response",
                   help="nama field token di form (default: g-recaptcha-response)")
    p.add_argument("--data", action="append", default=[], metavar="K=V",
                   help="field form tambahan (boleh diulang)")
    p.add_argument("--expect", default="", help="string yang BUKTIKAN lolos")
    p.add_argument("--reject", default="",
                   help="string yang berarti ditolak (mis. 'Invalid Captcha')")
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_spend)

    t = sub.add_parser("test", help="harness reliabilitas")
    t.add_argument("--url", default=os.environ.get("RECAPTCHA_V2_PAGE_URL", ""))
    t.add_argument("--n", type=int, default=10)
    t.add_argument("--cap", type=int, default=120)
    t.add_argument("--timeout", type=int, default=None)
    t.add_argument("--stop-on-fail", action="store_true")
    t.add_argument("--json-out", default="")
    t.add_argument("--json", action="store_true")
    t.set_defaults(func=cmd_test)

    args = ap.parse_args(argv)
    need_url = args.cmd in ("mint", "solve", "test")
    if need_url and not args.url:
        print("error: --url wajib (atau set RECAPTCHA_V2_PAGE_URL)", file=sys.stderr)
        return 2
    if args.cmd == "spend" and not (args.token or args.token_file):
        print("error: spend butuh --token atau --token-file", file=sys.stderr)
        return 2
    try:
        return args.func(args)
    finally:
        _close_engine()


if __name__ == "__main__":
    sys.exit(main())
