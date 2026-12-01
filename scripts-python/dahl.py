"""
Dahl Inference (inference.dahl.global) Provider Implementation
Location: firefly_harvester.providers.dahl
"""

from typing import Optional

from .base import BaseProvider, HarvestResult
from ..core.http import new_session
from ..core.identity import generate_username


class DahlProvider(BaseProvider):
    name: str = "dahl"
    base_url: str = "https://inference.dahl.global/v1"
    description: str = "Dahl Inference - Decentralized GPU Network (100M-200M Free Tokens per account)"
    use_proxy: bool = True

    WEB_BASE: str = "https://inference.dahl.global"
    UA: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )

    def harvest_one(self, proxy: Optional[str] = None) -> HarvestResult:
        # Dahl Inference: proxy SOCKS5 aktif (use_proxy=True).
        # Jika target mulai gagal SSL lewat WARP (SSLEOFError), flip use_proxy ke False.
        effective_proxy = proxy if self.use_proxy else None
        s = new_session(effective_proxy, headers={
            "User-Agent": self.UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": self.WEB_BASE,
            "Referer": f"{self.WEB_BASE}/account",
        })

        # Username harus 3-20 karakter alfanumerik / underscore.
        # Human-like (siswantoutomo7763) instead of bot pattern (usr_<random>)
        # to avoid mass-deletion clustering on username format.
        username = generate_username()

        try:
            # 1. Registrasi akun via pure HTTP JSON
            print(f"[{self.name}] 1/4 Mendaftarkan akun username={username}...")
            r_reg = s.post(
                f"{self.WEB_BASE}/v1/auth/signup",
                json={"username": username},
                timeout=20
            )

            if r_reg.status_code == 429:
                return HarvestResult(
                    provider=self.name,
                    status="rate_limited",
                    error_message="Rate limit terdeteksi pada /v1/auth/signup"
                )

            if r_reg.status_code != 201:
                return HarvestResult(
                    provider=self.name,
                    status="failed",
                    error_message=f"Signup gagal ({r_reg.status_code}): {r_reg.text[:120]}"
                )

            reg_data = r_reg.json()
            fingerprint = reg_data.get("fingerprint")
            key_obj = reg_data.get("api_key") or {}
            key_id = key_obj.get("id")
            api_key = key_obj.get("token")
            user_info = reg_data.get("user") or {}

            if not api_key:
                return HarvestResult(
                    provider=self.name,
                    status="failed",
                    error_message="Respons signup tidak memuat API key"
                )

            # 2. Cek saldo kuota selamat datang (welcome grant)
            print(f"[{self.name}] 2/4 Memeriksa saldo welcome grant...")
            r_acc = s.get(f"{self.WEB_BASE}/v1/account", timeout=20)
            token_balance = 0
            if r_acc.status_code == 200:
                acc_data = r_acc.json()
                token_balance = acc_data.get("token_balance", 0)

            # 3. Alokasikan saldo akun ke API key
            allocated_tokens = 0
            if token_balance > 0 and key_id:
                print(f"[{self.name}] 3/4 Mengalokasikan {token_balance:,} token ke API key {key_id}...")
                r_alloc = s.post(
                    f"{self.WEB_BASE}/v1/account/allocate",
                    json={"key_id": key_id, "amount": token_balance},
                    timeout=20
                )
                if r_alloc.status_code == 200:
                    alloc_data = r_alloc.json()
                    allocated_tokens = alloc_data.get("key", {}).get("available_tokens", token_balance)

            # Bonus: Klaim token landing page ke akun (jika tersedia)
            claimed_bonus_key = None
            try:
                r_tok = s.post(f"{self.WEB_BASE}/tokens", timeout=10)
                if r_tok.status_code == 201:
                    landing_token = r_tok.json().get("token")
                    if landing_token:
                        r_claim = s.post(
                            f"{self.WEB_BASE}/v1/account/keys/claim",
                            json={"token": landing_token},
                            timeout=10
                        )
                        if r_claim.status_code == 200:
                            claimed_bonus_key = landing_token
                            print(f"[{self.name}] Bonus: Berhasil mengklaim extra 100M token ke akun!")
            except Exception:
                pass

            # 4. Verifikasi key dengan endpoint /v1/models
            print(f"[{self.name}] 4/4 Memverifikasi validitas key via /v1/models...")
            r_models = s.get(
                f"{self.WEB_BASE}/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=20
            )

            models = []
            if r_models.status_code == 200:
                data = r_models.json().get("data", [])
                models = [m.get("id") for m in data if isinstance(m, dict) and "id" in m]
            else:
                return HarvestResult(
                    provider=self.name,
                    status="failed",
                    error_message=f"Verifikasi key gagal ({r_models.status_code}): {r_models.text[:120]}"
                )

            account_meta = {
                "username": username,
                "fingerprint": fingerprint,
                "user_id": user_info.get("user_id"),
                "allocated_tokens": allocated_tokens,
                "models": models,
            }
            if claimed_bonus_key:
                account_meta["secondary_api_key"] = claimed_bonus_key

            print(f"[{self.name}] Panen sukses! Key: {api_key[:10]}... ({allocated_tokens:,} tokens)")
            return HarvestResult(
                provider=self.name,
                status="success",
                api_key=api_key,
                account_metadata=account_meta
            )

        except Exception as e:
            return HarvestResult(
                provider=self.name,
                status="failed",
                error_message=f"Kesalahan tak terduga: {str(e)}"
            )
