# -*- coding: utf-8 -*-
"""bot.py —— Telegram Bot 入口

职责非常单一：把用户引导到 Mini App 网页。
真正的业务全在 app.py（Flask）里，这个 bot 只回消息 + 发按钮。

为什么用 webhook 而不是 polling：
  · 服务器已有 nginx + HTTPS，webhook 更省资源
  · 但为了不依赖公网回调可用性，这里做成二选一，默认 polling（更简单可靠）
"""
import os
import time
import json
import requests

BOT_TOKEN = os.environ.get("WATER_BOT_TOKEN") or ""
WEBAPP_URL = os.environ.get("WATER_WEBAPP_URL") or "https://419ft.com/water/"

API = "https://api.telegram.org/bot" + BOT_TOKEN

WELCOME = """👋 欢迎使用 **AI 水群**

点下面的按钮打开控制台，可以：

• 绑定你自己的 TG 账号
• 填你自己的 AI Key（DeepSeek / OpenAI / 智谱 / 通义 等全支持）
• 选要水哪些群
• 调发言频率

打开后按「检查清单」一步步配就行。
"""


def call(method, **params):
    try:
        r = requests.post(API + "/" + method, json=params, timeout=30)
        return r.json()
    except Exception as e:
        print("[bot] %s 失败: %r" % (method, e), flush=True)
        return {"ok": False}


def send_menu(chat_id, text=None):
    """发一条带 WebApp 按钮的消息。"""
    kb = {
        "inline_keyboard": [[
            {"text": "🚀 打开控制台", "web_app": {"url": WEBAPP_URL}}
        ]]
    }
    return call("send_message",
                chat_id=chat_id,
                text=text or WELCOME,
                parse_mode="Markdown",
                reply_markup=kb)


def set_menu_button():
    """给 bot 设置常驻菜单按钮（聊天框左侧那个）。
    注意：Telegram Bot API 的方法名是驼峰 setChatMenuButton，
    写成 set_chat_menu_button 会静默失败（返回 ok:false 但不报错）。
    """
    return call("setChatMenuButton",
                menu_button={"type": "web_app", "text": "AI水群",
                             "web_app": {"url": WEBAPP_URL}})


def main():
    print("[bot] 启动，webapp=" + WEBAPP_URL, flush=True)
    # 清 webhook，用 polling
    call("deleteWebhook", drop_pending_updates=False)
    r = set_menu_button()
    print("[bot] 设置菜单按钮: %s" % (r.get("ok")), flush=True)

    offset = 0
    while True:
        try:
            r = requests.get(API + "/getUpdates",
                             params={"offset": offset, "timeout": 30},
                             timeout=40).json()
            if not r.get("ok"):
                time.sleep(3)
                continue
            for up in r.get("result") or []:
                offset = up["update_id"] + 1
                msg = up.get("message") or up.get("edited_message")
                if not msg:
                    continue
                chat_id = msg["chat"]["id"]
                text = (msg.get("text") or "").strip()

                if text.startswith("/start"):
                    send_menu(chat_id)
                elif text.startswith("/help"):
                    send_menu(chat_id, "点下面按钮打开控制台即可配置。")
                elif text:
                    if text.startswith("/"):
                        send_menu(chat_id)
        except requests.exceptions.Timeout:
            continue
        except Exception as e:
            print("[bot] 循环异常: %r" % e, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    main()