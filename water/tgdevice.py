# -*- coding: utf-8 -*-
"""tgdevice.py —— 统一的 Telegram 客户端构造参数

============================================================
为什么需要这个文件
============================================================
线上真实案例（用户截图）：

    New login. Dear 灭, we detected a login into your account
    from a new device on 21/11/2026 at 03:30:17 UTC.
    Device: tgziddengl, 1.45.0, PC 64bit, Android 7.0.0
    Location: Columbus, United States

`tgziddengl` 是 Telethon 的默认 device_model，`PC 64bit` / `Android 7.0.0`
也是默认值。这种「PC 64bit + Android 7.0.0」自相矛盾的组合，
外加机房 IP（AWS us-east-2 Columbus），Telegram 风控很容易判定为可疑，
表现出来就是——**验证码请求返回 200，但手机收不到**。

另外 Telegram 还有硬性政策：
同一个号码短时间内反复请求 code，它会静默不发（防刷）。
所以除了改设备信息，还必须加频率限制。

============================================================
改法
============================================================
· device_model   用一个像手机型号的值
· system_version 用当前常见 Android 版本
· app_version    用 Telegram 客户端的真实版本号格式
· lang_code / system_language_code 设为 zh
· 关键：**保持稳定**。同一个账号每次登录必须用同一套参数，
       否则 Telegram 会认为「同一个人频繁换设备」，更容易风控。
"""
import hashlib

# 设备指纹池：都是常见机型，按 uid 稳定选取
# （不能用随机的，否则同一账号每次登录设备都变，更容易触发风控）
_DEVICES = [
    ("SM-G998B", "12"),      # 三星 S21 Ultra
    ("SM-S918B", "13"),      # 三星 S23 Ultra
    ("Pixel 7 Pro", "13"),
    ("Pixel 8", "14"),
    ("M2102J20SG", "11"),    # 红米
    ("V2134A", "12"),        # vivo
    ("CPH2381", "12"),       # OPPO
    ("2201123G", "13"),      # 小米 12
    ("RMX3551", "12"),       # realme
    ("ONEPLUS A6013", "11"),
]

# Telegram Android 客户端版本号（格式：x.y.z (n)）
_APP_VERSIONS = ["10.9.1 (4611)", "10.12.0 (4781)", "10.14.5 (4911)",
                 "11.1.0 (5100)", "11.2.3 (5200)"]


def device_args(uid=0):
    """按 uid 稳定地选一套设备参数。

    同一个 uid 每次都会拿到同一套，
    这样用户重登时 Telegram 看到的是「熟悉的设备」，
    而不是「又来一个新设备」。
    """
    try:
        uid = int(uid)
    except Exception:
        uid = 0
    h = hashlib.md5(("water-tg-device-%d" % uid).encode()).hexdigest()
    n = int(h[:8], 16)

    model, sysv = _DEVICES[n % len(_DEVICES)]
    appv = _APP_VERSIONS[(n // 7) % len(_APP_VERSIONS)]

    # 注意：Telethon 1.45 的 TelegramClient 只接受 lang_code，
    # 不接受 system_language_code（那是 Telethon 2.x 的参数）。
    # 传了会直接 TypeError: unexpected keyword argument。
    return {
        "device_model": model,
        "system_version": "Android %s" % sysv,
        "app_version": appv,
        "lang_code": "zh",
    }


def client_kwargs(uid=0):
    """给 TelegramClient(...) 用的 kwargs。"""
    kw = device_args(uid)
    kw["connection_retries"] = 3
    kw["retry_delay"] = 2
    kw["timeout"] = 30
    return kw


if __name__ == "__main__":
    for uid in (0, 1, 1000000001, 1000000011, 1000000012):
        print(uid, device_args(uid))