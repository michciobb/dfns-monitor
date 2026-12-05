import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CONF = Path(__file__).with_name("telegram.conf")
API = "https://api.telegram.org/bot{token}/sendMessage"


def load_config():
    values = {}
    for line in CONF.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    missing = [k for k in ("token", "chat_id") if not values.get(k)]
    if missing:
        raise RuntimeError(f"Brak w telegram.conf: {', '.join(missing)}")
    return values["token"], values["chat_id"]


def send(text):
    token, chat_id = load_config()
    payload = urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    request = Request(API.format(token=token), data=payload)
    try:
        with urlopen(request, timeout=20) as response:
            body = json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Brak połączenia: {error.reason}") from error
    if not body.get("ok"):
        raise RuntimeError(f"Telegram odrzucił: {body.get('description')}")
    return True
