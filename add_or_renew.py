import argparse
import json
import sys
import urllib.request
from typing import Optional


if "Context" not in globals():
    globals()["Context"] = {"argv": None}
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    globals()["Context"]["argv"] = tuple(sys.argv[1:])


DEFAULT_PHONE = "13133733354"
DEFAULT_PASSWORD_HASH = "38344beb9bbaae7f453df89ac86bd7cd05c7beb0"
DEFAULT_ORG_ID = "1673585971079151616"


def request_ticket(phone: str, password_hash: str, timeout: int = 15) -> str:
    url = "https://api.leixiaofeng.net/wcmdNTs/execute"
    payload = [{"name": "userLogin", "params": {"phone": phone, "password": password_hash}}]
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://pc.leixiaofeng.net",
        "Referer": "https://pc.leixiaofeng.net/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 Edg/145.0.0.0",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
    obj = json.loads(body.decode("utf-8"))
    try:
        return obj["result"][0]["response"]["ticket"]
    except Exception:
        raise RuntimeError(body.decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="新增/续费脚本(登录功能)")
    parser.add_argument("--phone", help="手机号")
    parser.add_argument("--password-hash", help="密码哈希值")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args, _ = parser.parse_known_args()

    phone = args.phone or DEFAULT_PHONE
    pwd_hash = args.password_hash or DEFAULT_PASSWORD_HASH
    try:
        ticket = request_ticket(phone, pwd_hash)
        if args.json:
            print(json.dumps({"ticket": ticket}, ensure_ascii=False))
        else:
            print(ticket)
    except Exception as e:
        print(f"登录失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
