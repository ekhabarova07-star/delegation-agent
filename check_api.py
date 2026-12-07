"""Диагностика доступа к языковой модели.

Поддерживает два способа подключения:
  - OpenRouter (переменная OPENROUTER_API_KEY) — работает без VPN;
  - Anthropic напрямую (переменная ANTHROPIC_API_KEY) — требует доступ к api.anthropic.com.

Печатает вердикт: ключ не задан / сеть недоступна / ключ отклонён / всё работает.
Внешних зависимостей нет.

Запуск:
    python check_api.py
"""

import json
import os
import socket
import ssl
import sys
import urllib.error
import urllib.request

ANTHROPIC_HOST = "api.anthropic.com"
ANTHROPIC_URL = f"https://{ANTHROPIC_HOST}/v1/messages"
OPENROUTER_HOST = "openrouter.ai"
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/auth/key"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "anthropic/claude-haiku-4.5")


def mask(key):
    if not key:
        return "(не задан)"
    if len(key) <= 10:
        return key[:2] + "***"
    return key[:10] + "..." + key[-4:]


def http_json(url, key, payload=None, header_style="bearer", timeout=25):
    headers = {"Content-Type": "application/json"}
    if header_style == "bearer":
        headers["Authorization"] = "Bearer " + key
    else:
        headers["x-api-key"] = key
        headers["anthropic-version"] = "2023-06-01"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload else None,
        method="POST" if payload else "GET",
        headers=headers,
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, body
    except urllib.error.URLError as e:
        return None, str(e.reason)
    except (socket.timeout, TimeoutError):
        return None, "timeout"


def network_ok(host):
    print(f"   доступность {host}:443 ...", end=" ")
    try:
        with socket.create_connection((host, 443), timeout=8):
            pass
        print("OK")
        return True
    except socket.gaierror:
        print("НЕТ (DNS)")
        return False
    except (socket.timeout, TimeoutError):
        print("НЕТ (таймаут)")
        return False
    except OSError as exc:
        print(f"НЕТ ({exc})")
        return False


def check_openrouter(key):
    print(f"   ключ OpenRouter: {mask(key)}")
    print("   доступность сервиса:")
    if not network_ok(OPENROUTER_HOST):
        print("   Сервис недоступен из сети. Попробуйте другой канал доступа.")
        return False

    print("   проверка ключа (/auth/key):", end=" ")
    status, data = http_json(OPENROUTER_KEY_URL, key)
    if status is None:
        print("НЕТ,", data)
        return False
    print("HTTP", status)
    if status == 200 and isinstance(data, dict):
        d = data.get("data", data)
        print(f"   лимит: {d.get('limit')}  остаток: {d.get('limit_remaining')}  "
              f"использовано: {d.get('usage')}")
    else:
        print("   ответ:", str(data)[:200])

    print(f"   тестовый запрос к {OPENROUTER_MODEL}:", end=" ")
    status, data = http_json(OPENROUTER_CHAT_URL, key, {
        "model": OPENROUTER_MODEL,
        "max_tokens": 20,
        "messages": [{"role": "user", "content": "Ответь одним словом: работает?"}],
    })
    if status == 200:
        try:
            print("OK —", data["choices"][0]["message"]["content"][:80])
        except Exception:
            print("OK")
        return True
    print("HTTP", status)
    if status == 401:
        print("   Ключ отклонён: неверный или отозван.")
    elif status == 402:
        print("   Недостаточно средств на балансе OpenRouter.")
    elif status == 403:
        print("   Доступ к модели запрещён для этого ключа.")
    elif status == 429:
        print("   Превышен лимит запросов.")
    else:
        print("   Детали:", str(data)[:250])
    return False


def check_anthropic(key):
    print(f"   ключ Anthropic: {mask(key)}")
    print("   доступность сервиса:")
    if not network_ok(ANTHROPIC_HOST):
        print("   Сервис недоступен из сети — нужен VPN.")
        return False
    print("   тестовый запрос:", end=" ")
    status, data = http_json(ANTHROPIC_URL, key, {
        "model": "claude-haiku-4-5",
        "max_tokens": 10,
        "messages": [{"role": "user", "content": "test"}],
    }, header_style="x-api-key")
    if status == 200:
        print("OK")
        return True
    print("HTTP", status)
    if status == 401:
        print("   Ключ недействителен: отозван или указан с ошибкой.")
    elif status == 403:
        print("   Доступ запрещён: ограничение по региону.")
    elif status == 429:
        print("   Превышен лимит или не оплачен баланс.")
    else:
        print("   Детали:", str(data)[:250])
    return False


def main():
    print("=" * 70)
    print("ДИАГНОСТИКА ДОСТУПА К ЯЗЫКОВОЙ МОДЕЛИ")
    print("=" * 70)
    or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    an_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()

    if or_key:
        print("1. OpenRouter (без VPN)")
        if check_openrouter(or_key):
            print("\nИТОГ: полный режим через OpenRouter работает.")
            return 0
        print("\nИТОГ: OpenRouter недоступен. См. сообщение выше.")
        return 1

    if an_key:
        print("1. Anthropic напрямую")
        if check_anthropic(an_key):
            print("\nИТОГ: полный режим через Anthropic работает.")
            return 0
        print("\nИТОГ: Anthropic недоступен. См. сообщение выше.")
        return 1

    print("Ключи не заданы.")
    print("Windows:  $env:OPENROUTER_API_KEY = \"sk-or-v1-...\"")
    print("Linux:    export OPENROUTER_API_KEY=\"sk-or-v1-...\"")
    print("\nБез ключа доступен демонстрационный режим: python demo_offline.py --auto")
    return 2


if __name__ == "__main__":
    sys.exit(main())
