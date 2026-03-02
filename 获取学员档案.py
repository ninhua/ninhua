"""
新增/续费脚本（登录 + 获取学员档案）
------------------------------------------------
功能：
1) 登录雷小锋系统，获取 ticket；
2) 可根据姓名请求“全部学员档案”，并筛选输出该学员的档案调试信息；
3) 支持 Context['argv'] 读取姓名（WPS 调用习惯）或命令行 --name；

使用：
- 仅打印 ticket：
    python add_or_renew.py
- 登录并按姓名筛选档案（输出字典）：
    python add_or_renew.py --name "张三"
- WPS 传参：
    Context['argv'] = {"name": ["张三"]} 或 {"name": "张三"}
"""
import argparse
import json
import sys
import gzip
import urllib.request
import urllib.error
from typing import Optional


# 兼容 WPS：支持 Context['argv'] 传参
if "Context" not in globals():
    globals()["Context"] = {"argv": None}
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    globals()["Context"]["argv"] = tuple(sys.argv[1:])


# 默认凭据（WPS 无环境变量时直接使用）
DEFAULT_PHONE = "13133733354"
DEFAULT_PASSWORD_HASH = "38344beb9bbaae7f453df89ac86bd7cd05c7beb0"
DEFAULT_ORG_ID = "1673585971079151616"


def request_ticket(phone: str, password_hash: str, timeout: int = 15) -> str:
    """登录接口，请求 ticket
    参数：
      - phone: 手机号
      - password_hash: 密码哈希
      - timeout: 超时时间(秒)
    返回：
      - 登录成功的 ticket 字符串
    """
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


def _get_ctx_name():
    """从 Context['argv'] 解析姓名
    兼容：{"name": ["张三"]}、{"name": "张三"}、{"姓名": "..."}、{"student": "..."}
    返回：
      - 姓名字符串 或 None
    """
    try:
        ctx = globals().get("Context")
        if not isinstance(ctx, dict):
            return None
        argv = ctx.get("argv")
        if argv is None:
            return None
        data = {}
        if isinstance(argv, dict):
            data = argv
        elif isinstance(argv, (tuple, list)) and argv and isinstance(argv[0], dict):
            data = argv[0]
        elif isinstance(argv, (tuple, list)):
            for it in argv:
                if isinstance(it, dict):
                    data = it
                    break
        if not isinstance(data, dict):
            return None
        v = data.get("name") or data.get("姓名") or data.get("student")
        if isinstance(v, (list, tuple)) and v:
            return v[0]
        return v
    except Exception:
        return None


def fetch_all_enrolls(ticket: str, org_id: str = DEFAULT_ORG_ID, timeout: int = 20):
    """请求“全部学员档案”列表
    仅需替换 ticket，其余参数保持抓包一致：
      {"name":"getEnrollInfoList","params":{"type":"学员档案","enrollStatus":"不限","orgId": org_id}}
    返回：
      - 学员档案列表（list[dict]）
    """
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getEnrollInfoList",
        "params": {"type": "学员档案", "enrollStatus": "不限", "orgId": org_id}
    }]
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "ticket": ticket,
        "Origin": "https://pc.leixiaofeng.net",
        "Referer": "https://pc.leixiaofeng.net/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 Edg/145.0.0.0",
        "Accept-Encoding": "gzip",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        if resp.info().get('Content-Encoding') == 'gzip':
            body = gzip.decompress(body)
    obj = json.loads(body.decode("utf-8"))
    res = obj.get("result", [])
    if res and isinstance(res[0], dict) and "response" in res[0]:
        r = res[0]["response"]
        if isinstance(r, dict) and "enrollInfoList" in r:
            v = r.get("enrollInfoList")
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                return [v]
        if isinstance(r, list):
            return r
        if isinstance(r, dict) and "list" in r:
            return r["list"]
        if isinstance(r, dict) and r:
            return [r]
    return []


def _name_of(rec: dict):
    """从学员档案记录中抽取姓名字段
    按顺序尝试：enrollName、aliasName、name、studentName、学生姓名、姓名
    """
    for k in ("enrollName", "aliasName", "name", "studentName", "学生姓名", "姓名"):
        v = rec.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def main() -> None:
    """程序入口
    流程：
      1) 解析命令行参数（或从 Context 读取姓名）；
      2) 登录获取 ticket；
      3) 若提供姓名：请求全部学员档案 -> 精确匹配该姓名 -> 输出该学员档案字典；
         否则：仅输出 ticket（可选 JSON 包装）。
    """
    parser = argparse.ArgumentParser(description="新增/续费脚本(登录功能)")
    parser.add_argument("--phone", help="手机号")
    parser.add_argument("--password-hash", help="密码哈希值")
    parser.add_argument("--name", help="学员姓名")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args, _ = parser.parse_known_args()

    phone = args.phone or DEFAULT_PHONE
    pwd_hash = args.password_hash or DEFAULT_PASSWORD_HASH
    try:
        ticket = request_ticket(phone, pwd_hash)
        name = args.name or _get_ctx_name()
        if name:
            all_archives = fetch_all_enrolls(ticket, DEFAULT_ORG_ID)
            nm = str(name).strip()
            matched = [rec for rec in all_archives if (_name_of(rec) == nm)]
            debug_obj = {
                "姓名": nm,
                "匹配数量": len(matched),
                "档案": (matched[0] if matched else {})
            }
            print("[调试字典]", json.dumps(debug_obj, ensure_ascii=False, indent=2))
        else:
            if args.json:
                print(json.dumps({"ticket": ticket}, ensure_ascii=False))
            else:
                print(ticket)
    except Exception as e:
        print(f"登录失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
