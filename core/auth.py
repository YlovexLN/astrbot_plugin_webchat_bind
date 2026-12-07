"""鉴权：账号表 -> 哈希、cookie 签名、登录限速、Origin 校验。

- 账号表配置格式：每行 `账号:密码:QQ号:昵称`
- 密码不存明文：首次启动把配置里的密码转成 pbkdf2_hmac('sha256')，写入
  plugin_data/astrbot_plugin_webchat_bind/accounts.json，之后只比对哈希
- 已存在的账号不会因为配置变了而覆盖密码；改密码请删掉 accounts.json 里那一项
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

PBKDF2_ITER = 240_000
COOKIE_NAME = "wcb_session"
FAIL_DELAY = 0.35  # 登录失败时稍微拖一下，配合限速
UID_MAX_LEN = 64


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def hash_password(password: str, salt: bytes | None = None, iterations: int = PBKDF2_ITER) -> dict[str, Any]:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return {
        "algo": "pbkdf2_sha256",
        "iterations": iterations,
        "salt": _b64e(salt),
        "hash": _b64e(digest),
    }


def verify_password(password: str, record: dict[str, Any]) -> bool:
    try:
        salt = _b64d(str(record["salt"]))
        expect = _b64d(str(record["hash"]))
        iterations = int(record.get("iterations") or PBKDF2_ITER)
    except (KeyError, ValueError, TypeError):
        return False
    got = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(got, expect)


def _password_fingerprint(password: str) -> str:
    """配置密码的不可逆指纹，只用于判断配置里的密码有没有被改过。"""
    return hashlib.sha256(("wcb-cfg:" + password).encode("utf-8")).hexdigest()[:32]


def parse_accounts_table(text: str) -> list[dict[str, str]]:
    """解析配置里的账号表。空行与 # 开头的行忽略。"""
    out: list[dict[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # 昵称里允许出现冒号，所以只用前三个冒号切分
        fields = line.split(":", 3)
        if len(fields) < 3:
            continue
        account, password, uid = fields[0].strip(), fields[1], fields[2].strip()
        nickname = fields[3].strip() if len(fields) > 3 else ""
        if not account or not password or not uid:
            continue
        out.append(
            {
                "account": account,
                "password": password,
                "uid": uid[:UID_MAX_LEN],
                "nickname": nickname or account,
            }
        )
    return out


class AuthManager:
    def __init__(
        self,
        data_dir: Path,
        secret_path: Path,
        accounts_file: Path,
        logger,
        session_days: int = 30,
        cookie_secure: bool = False,
        public_origin: str = "",
        rate_limit: int = 5,
    ) -> None:
        self.data_dir = data_dir
        self.secret_path = secret_path
        self.accounts_file = accounts_file
        self.logger = logger
        self.session_days = max(1, int(session_days or 30))
        self.cookie_secure = bool(cookie_secure)
        self.public_origin = (public_origin or "").rstrip("/")
        self.rate_limit = max(1, int(rate_limit or 5))
        self._secret: bytes = b""
        self._accounts: dict[str, dict[str, Any]] = {}
        self._failures: dict[str, list[float]] = {}

    # ---------- 生命周期 ----------

    def load(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._secret = self._load_secret()
        self._accounts = self._load_accounts_file()
        if self._accounts:
            self.logger.info(f"[webchat_bind] 已加载 {len(self._accounts)} 个账号")
        else:
            self.logger.warning("[webchat_bind] 账号表为空：Web 端暂时无法登录，请在配置里填写 accounts")

    def _load_secret(self) -> bytes:
        try:
            raw = self.secret_path.read_bytes()
            if len(raw) >= 32:
                return raw
        except OSError:
            pass
        secret = secrets.token_bytes(48)
        try:
            self.secret_path.write_bytes(secret)
            try:
                os.chmod(self.secret_path, 0o600)
            except OSError:
                pass
        except OSError as exc:
            self.logger.warning(f"[webchat_bind] cookie 密钥无法写入磁盘，本次运行使用临时密钥：{exc}")
        return secret

    def _load_accounts_file(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.accounts_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): v for k, v in data.items() if isinstance(v, dict)}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            self.logger.warning(f"[webchat_bind] accounts.json 读取失败，按空表处理：{exc}")
        return {}

    def sync_accounts(self, table: str) -> None:
        """把配置里的明文密码转成哈希；已存在的账号只更新 uid/昵称，不动密码。"""
        parsed = parse_accounts_table(table)
        if not parsed:
            if not self._accounts:
                self.logger.warning("[webchat_bind] 账号表为空：Web 端暂时无法登录，请在配置里填写 accounts")
            return
        changed = False
        for entry in parsed:
            account = entry["account"]
            uid = entry["uid"]
            rec = self._accounts.get(account)
            if rec is not None and rec.get("hash"):
                # 用户在 WebUI 里改过（cfg_fp 为空）：以 WebUI 的为准，配置不再覆盖
                if rec.get("cfg_fp") == "":
                    continue
                # 已有账号：同步绑定信息；配置里的密码变了就重新计算哈希。
                # 只存配置密码的指纹（不可逆），用来判断“用户改了密码”。
                fp = _password_fingerprint(entry["password"])
                if rec.get("cfg_fp") and rec.get("cfg_fp") != fp:
                    record = hash_password(entry["password"])
                    record.update({"uid": uid, "nickname": entry["nickname"], "cfg_fp": fp})
                    self._accounts[account] = record
                    changed = True
                    self.logger.info(f"[webchat_bind] 账号 {account} 的密码已在配置中更新，已重新写入")
                    continue
                if not rec.get("cfg_fp"):
                    rec["cfg_fp"] = fp
                    changed = True
                if rec.get("uid") != uid or rec.get("nickname") != entry["nickname"]:
                    rec["uid"] = uid
                    rec["nickname"] = entry["nickname"]
                    changed = True
                continue
            if not uid:
                self.logger.warning(f"[webchat_bind] 账号 {account} 没有填 QQ 号，已跳过")
                continue
            record = hash_password(entry["password"])
            record.update(
                {"uid": uid, "nickname": entry["nickname"], "cfg_fp": _password_fingerprint(entry["password"])}
            )
            self._accounts[account] = record
            changed = True
        if changed:
            self._save_accounts()
            self.logger.info(f"[webchat_bind] 账号表已更新，共 {len(self._accounts)} 个账号")

    def _save_accounts(self) -> None:
        try:
            self.accounts_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.accounts_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._accounts, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.accounts_file)
            try:
                os.chmod(self.accounts_file, 0o600)
            except OSError:
                pass
        except OSError as exc:
            self.logger.error(f"[webchat_bind] accounts.json 写入失败：{exc}")

    # ---------- 登录 ----------

    def blocked(self, ip: str) -> bool:
        now = time.time()
        hits = [t for t in self._failures.get(ip, []) if now - t < 60]
        self._failures[ip] = hits
        return len(hits) >= self.rate_limit

    def note_failure(self, ip: str) -> None:
        self._failures.setdefault(ip, []).append(time.time())
        if len(self._failures) > 4096:  # 防止无限增长
            now = time.time()
            self._failures = {k: [t for t in v if now - t < 60] for k, v in self._failures.items() if v}

    def authenticate(self, account: str, password: str) -> dict[str, str] | None:
        rec = self._accounts.get((account or "").strip())
        if not rec:
            # 账号不存在时也做一次哈希，避免用时间差枚举账号
            hash_password(password or "")
            return None
        if not verify_password(password or "", rec):
            return None
        return {"account": account.strip(), "uid": str(rec["uid"]), "nickname": str(rec.get("nickname") or "")}

    # ---------- 账号自助修改 ----------

    def profile(self, account: str) -> dict[str, Any] | None:
        rec = self._accounts.get(account)
        if not rec:
            return None
        return {
            "account": account,
            "uid": str(rec.get("uid") or ""),
            "nickname": str(rec.get("nickname") or ""),
        }

    def bound_uids(self) -> set[str]:
        """所有已绑定账号的 QQ 号；QQ 私聊同步只认这些发送者。"""
        out: set[str] = set()
        for rec in self._accounts.values():
            uid = str(rec.get("uid") or "").strip()
            if uid:
                out.add(uid)
        return out

    def update_profile(
        self,
        account: str,
        *,
        current_password: str,
        new_password: str | None = None,
        uid: str | None = None,
        nickname: str | None = None,
    ) -> tuple[bool, str]:
        """修改自己的昵称 / 绑定 QQ / 密码。

        必须先验证当前密码，避免登录态被盗后被直接改走。
        改密码会清掉配置指纹，这样插件重载时不会用配置里的旧密码把它覆盖回去。
        """
        rec = self._accounts.get(account)
        if not rec or not verify_password(current_password or "", rec):
            return False, "当前密码不正确"
        if uid is not None:
            uid = uid.strip()
            if not uid or len(uid) > UID_MAX_LEN or not uid.isdigit():
                return False, "QQ 号只能是数字"
            rec["uid"] = uid
        if nickname is not None:
            rec["nickname"] = nickname.strip()[:32] or account
        if new_password:
            if len(new_password) < 8:
                return False, "新密码至少 8 位"
            record = hash_password(new_password)
            record.update(
                {
                    "uid": rec.get("uid"),
                    "nickname": rec.get("nickname"),
                    "cfg_fp": "",
                    "cfg_origin": "",
                }
            )
            self._accounts[account] = record
        self._save_accounts()
        return True, ""

    # ---------- cookie ----------

    def _sign(self, payload: str) -> str:
        return _b64e(hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).digest())

    def issue_cookie(self, uid: str, account: str, nickname: str) -> str:
        exp = int(time.time() + self.session_days * 86400)
        claims = {"uid": uid, "account": account, "name": nickname, "exp": exp}
        payload = _b64e(json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        return f"{payload}.{self._sign(payload)}"

    def read_cookie(self, raw: str | None) -> dict[str, Any] | None:
        if not raw or "." not in raw:
            return None
        payload, sig = raw.rsplit(".", 1)
        if not hmac.compare_digest(sig, self._sign(payload)):
            return None
        try:
            claims = json.loads(_b64d(payload))
        except (ValueError, TypeError):
            return None
        if not isinstance(claims, dict) or int(claims.get("exp") or 0) < time.time():
            return None
        uid = str(claims.get("uid") or "")
        account = str(claims.get("account") or "")
        rec = self._accounts.get(account)
        if not uid or rec is None or str(rec.get("uid")) != uid:
            return None  # 账号被删或改绑后旧 cookie 立即失效
        return {
            "uid": uid,
            "account": account,
            "name": str(claims.get("name") or rec.get("nickname") or ""),
        }

    def cookie_kwargs(self) -> dict[str, Any]:
        return {
            "max_age": self.session_days * 86400,
            "secure": self.cookie_secure,
        }

    # ---------- CSRF ----------

    def origin_ok(self, origin: str | None, host: str | None) -> bool:
        """写接口的跨站校验。配置了 public_origin 就严格比对；未配置则退化为同源比对。"""
        if not origin:
            return True  # 非浏览器客户端（curl 等）不带 Origin，靠 SameSite=Strict + 签名 cookie 兜底
        origin = origin.rstrip("/")
        if self.public_origin:
            return origin == self.public_origin
        if not host:
            return False
        for scheme in ("http", "https"):
            if origin == f"{scheme}://{host}":
                return True
        return False