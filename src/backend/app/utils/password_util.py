import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets

from app.core.logger import logger

_PBKDF2_ALGO = "sha256"
_PBKDF2_LABEL = "pbkdf2-sha256"
_PBKDF2_ITERATIONS = 600_000
_PBKDF2_SALT_LEN = 16
_PBKDF2_PREFIX = f"${_PBKDF2_LABEL}$"

# 联审允许的哈希算法（评审 T-04 定调）：PBKDF2-HMAC-SHA256（≥600,000 次）、bcrypt、Argon2id。
# 存量哈希带算法标识校验；bcrypt/argon2 依赖为可选安装，缺失时对应哈希校验 fail closed。
_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")
_ARGON2_PREFIXES = ("$argon2id$", "$argon2i$", "$argon2d$")

# 剔除易混淆字符 0/O/o/1/l/I，降低现场人工抄录/首次登录输错率
_UNAMBIGUOUS_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_UNAMBIGUOUS_LOWER = "abcdefghijkmnpqrstuvwxyz"
_UNAMBIGUOUS_DIGITS = "23456789"
_STRONG_PWD_CHARS = _UNAMBIGUOUS_UPPER + _UNAMBIGUOUS_LOWER + _UNAMBIGUOUS_DIGITS + "!@#$%^&*"

# 口令字符类别：大写 / 小写 / 数字，统一复杂度口径（三类必须同时满足，符号可选）
_PASSWORD_CLASSES = (re.compile(r"[A-Z]"), re.compile(r"[a-z]"), re.compile(r"\d"))


def mask_mobile(mobile: str | None) -> str | None:
    """对手机号进行中间 4 位脱敏（用于导出等只读视图，禁止全量明文外泄）。"""
    if not mobile:
        return mobile
    raw = str(mobile).strip()
    if len(raw) >= 7:
        return f"{raw[:3]}****{raw[-4:]}"
    return raw


class PwdUtil:
    @staticmethod
    def hash_password(password: str) -> str:
        salt = os.urandom(_PBKDF2_SALT_LEN)
        dk = hashlib.pbkdf2_hmac(_PBKDF2_ALGO, password.encode(), salt, _PBKDF2_ITERATIONS)
        return f"{_PBKDF2_PREFIX}{_PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"

    @staticmethod
    async def ahash_password(password: str) -> str:
        """hash_password 的异步版本：在线程池中执行派生。

        PBKDF2 默认 60 万次迭代是纯 CPU 计算（单次约数百毫秒），直接在
        async 接口里调用会把事件循环独占，导致同进程内所有并发请求一起卡顿；
        登录、建用户、改密等路径必须走本方法。
        """
        return await asyncio.to_thread(PwdUtil.hash_password, password)

    @staticmethod
    def verify_password(plain_password: str, password_hash: str) -> bool:
        """校验口令（按算法标识分发，兼容联审允许的算法清单）。

        - ``$pbkdf2-sha256$``：内置实现，常量时间比较；
        - ``$2a$/$2b$/$2y$``（bcrypt）与 ``$argon2*$``（Argon2id 等）：可选依赖
          （``bcrypt`` / ``argon2-cffi``）存在时校验，缺失时 fail closed 并留日志；
        - 未知标识/格式损坏：记录日志并返回 False（绝不静默放行）。
        """
        if password_hash.startswith(_BCRYPT_PREFIXES):
            try:
                import bcrypt
            except ImportError:
                logger.error("bcrypt 口令哈希缺少可选依赖 bcrypt，校验拒绝（请安装或重置密码）")
                return False
            try:
                return bool(bcrypt.checkpw(plain_password.encode(), password_hash.encode()))
            except ValueError as e:
                logger.error(f"bcrypt 口令哈希格式非法，无法校验: {e}")
                return False
        if password_hash.startswith(_ARGON2_PREFIXES):
            try:
                from argon2 import PasswordHasher
                from argon2.exceptions import Argon2Error, InvalidHashError
            except ImportError:
                logger.error("Argon2 口令哈希缺少可选依赖 argon2-cffi，校验拒绝（请安装或重置密码）")
                return False
            try:
                return bool(PasswordHasher().verify(password_hash, plain_password))
            except InvalidHashError as e:
                logger.error(f"Argon2 口令哈希格式非法，无法校验: {e}")
                return False
            except Argon2Error as e:
                logger.error(f"Argon2 口令校验失败: {e}")
                return False
        try:
            _, label, iters_str, salt_b64, hash_b64 = password_hash.split("$")
            if label != _PBKDF2_LABEL:
                raise ValueError(f"未知的口令算法标识: {label!r}")
            iterations = int(iters_str)
            if not 1_000 <= iterations <= 10_000_000:
                raise ValueError(f"非法的迭代次数: {iterations}")
            salt = base64.b64decode(salt_b64, validate=True)
            expected = base64.b64decode(hash_b64, validate=True)
            derived = hashlib.pbkdf2_hmac(_PBKDF2_ALGO, plain_password.encode(), salt, iterations)
            return hmac.compare_digest(derived, expected)
        except (ValueError, TypeError) as e:
            logger.error(f"口令格式非法，无法校验（该用户需重置密码）: {e}")
            return False

    @staticmethod
    def needs_rehash(password_hash: str) -> bool:
        """渐进迁移判定：PBKDF2 迭代次数低于当前策略时，登录成功后按当前策略再哈希。

        bcrypt/Argon2id 属联审认可的终态算法，不强制迁移；未知格式不重哈希
        （校验本身已 fail closed）。
        """
        if not password_hash.startswith(_PBKDF2_PREFIX):
            return False
        try:
            _, _, iters_str, _, _ = password_hash.split("$")
            return int(iters_str) < _PBKDF2_ITERATIONS
        except (ValueError, TypeError):
            return False

    @staticmethod
    async def averify_password(plain_password: str, password_hash: str) -> bool:
        """verify_password 的异步版本：在线程池中执行派生。

        与 ``ahash_password`` 同理，校验同样要跑满哈希里记录的迭代次数，
        属阻塞计算；所有 async 调用点必须使用本方法。
        """
        return await asyncio.to_thread(PwdUtil.verify_password, plain_password, password_hash)

    @staticmethod
    def check_password_strength(password: str) -> str | None:
        """口令复杂度（PRD 7.2 / 评审 T-04 统一口径）：必须同时包含大写字母、小写字母与数字。

        弱口令（``123456``、``abcdef``、``Abcdefgh``）会被字典与撞库首轮直接命中，
        必须在写库前挡掉；长度区间由 settings.PASSWORD_MIN/MAX_LENGTH 在接口字段约束，
        两处各说一套只会互相矛盾。

        返回:
        - str | None: 不满足时返回可直接展示给用户的提示语，满足时返回 ``None``。
        """
        if any(not pattern.search(password) for pattern in _PASSWORD_CLASSES):
            return "密码必须同时包含大写字母、小写字母和数字"
        return None

    @staticmethod
    def generate_strong_password(length: int = 12) -> str:
        """生成符合强度要求的强随机密码（大写+小写+数字+特殊符号）。

        使用 ``secrets`` 而非 ``random``，避免伪随机带来的安全风险。

        参数:
        - length (int): 密码长度，默认 12，最小 8。

        返回:
        - str: 生成的明文密码。
        """
        if length < 8:
            raise ValueError("密码长度至少 8 位")

        # 保证每类字符至少出现一次（均来自无混淆字符集）
        uppercase = secrets.choice(_UNAMBIGUOUS_UPPER)
        lowercase = secrets.choice(_UNAMBIGUOUS_LOWER)
        digit = secrets.choice(_UNAMBIGUOUS_DIGITS)
        special = secrets.choice("!@#$%^&*")

        remaining_length = length - 4
        rest = [secrets.choice(_STRONG_PWD_CHARS) for _ in range(remaining_length)]

        chars = list(rest) + [uppercase, lowercase, digit, special]
        secrets.SystemRandom().shuffle(chars)
        return "".join(chars)
