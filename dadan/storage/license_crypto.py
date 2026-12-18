"""Client-side Ed25519 verification and canonical Base32 codes.

Machine: four 8-byte digests (52 symbols). License: a signed 38-byte v1
payload and a 64-byte Ed25519 signature (164 symbols). No signing key here.
"""

import base64
import binascii

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def ed25519_verify(public_key, signature, message):
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    except (InvalidSignature, TypeError, ValueError):
        return False
    return True


# RFC 4648 字母表是 A-Z + 2-7，不含 0/1/8/9。
# 用户手抄时代入的常见字符做一次纠正（0→O, 1→I, 8→B, 9→G），
# 避免"复制粘贴本来没问题、手抄一个字符全盘失败"。
_CONFUSE = str.maketrans({'0': 'O', '1': 'I', '8': 'B', '9': 'G'})


def b32e(data):
    return base64.b32encode(data).decode('ascii').rstrip('=')


def b32d(text):
    if not isinstance(text, str) or len(text) > 512:
        raise ValueError('请只粘贴完整的编码')
    t = text.strip().upper().translate(_CONFUSE)
    t = ''.join(c for c in t if not c.isspace() and c != '-')
    if not t:
        raise ValueError('授权码为空')
    pad = (-len(t)) % 8
    try:
        raw = base64.b32decode(t + '=' * pad)
    except (binascii.Error, ValueError) as e:
        raise ValueError(f'授权码含有非法字符或长度不对（{e}）')
    # P3: Python 的 b32decode 会**忽略非法字符与多余填充**, 例如 'A' 与 'AA'、
    # 'AAAA' 都解码成同一字节, 导致非规范码也能混进来(影响解码唯一性)。
    # 解码后回编比较: 回编结果与规范化输入不一致 → 判格式错。
    if base64.b32encode(raw).decode('ascii').rstrip('=') != t:
        raise ValueError('授权码不是规范的 base32（存在多余字符或填充）')
    return raw


# ---------------------------------------------------------------- 授权码

PAYLOAD_LEN = 38      # 4 槽指纹(32) + 到期日(4) + 档位(1) + 版本(1) = 38
SIG_LEN = 64
BLOB_LEN = PAYLOAD_LEN + SIG_LEN        # 102


def encode_license(payload, signature):
    if len(payload) != PAYLOAD_LEN:
        raise ValueError(f'payload 应为 {PAYLOAD_LEN} 字节，实为 {len(payload)}')
    if len(signature) != SIG_LEN:
        raise ValueError(f'签名应为 {SIG_LEN} 字节，实为 {len(signature)}')
    return b32e(payload + signature)


def decode_license(code):
    """拆出 (payload, signature)。只做结构校验，**不做签名校验**。

    签名校验由 verify_code 负责 —— 分开是为了让"格式错"和"签名假"
    能给出不同的用户提示（前者是抄错，后者是没授权/伪造）。
    """
    raw = b32d(code)
    if len(raw) != BLOB_LEN:
        raise ValueError(f'授权码长度不对：解出 {len(raw)} 字节，应为 {BLOB_LEN}')
    return raw[:PAYLOAD_LEN], raw[PAYLOAD_LEN:]


def group_code(code, size=5):
    """把长码按 size 分组成带连字符的形式，仅用于**显示**（粘贴时会被剔除）。"""
    return '-'.join(code[i:i + size] for i in range(0, len(code), size))
