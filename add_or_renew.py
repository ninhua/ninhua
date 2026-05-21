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
import time
from pathlib import Path


# 兼容 WPS：支持 Context['argv'] 传参
if "Context" not in globals():
    globals()["Context"] = {"argv": None}
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    globals()["Context"]["argv"] = tuple(sys.argv[1:])


# 默认凭据（WPS 无环境变量时直接使用）
DEFAULT_PHONE = "13133733354"
DEFAULT_PASSWORD_HASH = "38344beb9bbaae7f453df89ac86bd7cd05c7beb0"
DEFAULT_ORG_ID = "1673585971079151616"

FEES_SHEET_NAME = "2026.5月招生总"

WPS_READ_FIELDS = [
    "姓名", "新/老生", "是否录入系统", "电话", "费用名称", "课次", "原课时", "有效期至",
    "额外优惠", "课程费用", "支付方式", "提成归属", "实收金额", "备注", "收入日期", "校区", "科目",
]
WPS_DEFAULT_FILTER_CRITERIA = [
    {"field": "是否录入系统", "op": "Equals", "values": ["0"]},
    {"field": "姓名", "op": "NotEmpty", "values": []},
    {"field": "新/老生", "op": "Intersected", "values": ["新生", "老生"]},
    {"field": "提成归属", "op": "Intersected", "values": ["周校", "陈老师"]},
    {"field": "校区", "op": "NotContains", "values": ["金溪"]},
    {"field": "科目", "op": "NotContains", "values": ["暑期"]},
]
WPS_FILTER_OP_LABELS = {
    "Equals": "等于",
    "NotEqu": "不等于",
    "Greater": "大于",
    "GreaterEqu": "大等于",
    "Less": "小于",
    "LessEqu": "小等于",
    "GreaterEquAndLessEqu": "介于(取等)",
    "LessOrGreater": "介于(不取等)",
    "BeginWith": "开头是",
    "EndWith": "结尾是",
    "Contains": "包含",
    "NotContains": "不包含",
    "Intersected": "指定值",
    "Empty": "为空",
    "NotEmpty": "不为空",
}

_FEE_LABELS_CACHE = {}
_FEE_LABELS_LOADED = False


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


def _get_ctx():
    """从 Context['argv'] 中提取首个字典对象作为参数源
    返回：
      - 参数字典；若无可用参数则返回 {}
    """
    try:
        ctx = globals().get("Context")
        if not isinstance(ctx, dict):
            return {}
        argv = ctx.get("argv")
        if argv is None:
            return {}
        if isinstance(argv, dict):
            return argv
        if isinstance(argv, (tuple, list)):
            for it in argv:
                if isinstance(it, dict):
                    return it
        return {}
    except Exception:
        return {}

def _build_wps_condition(ctx_name: object = None) -> dict:
    """构造 WPS dbt 筛选条件，筛选项集中在文件顶部常量维护。"""
    if ctx_name:
        return {
            "mode": "AND",
            "criteria": [
                {"field": "姓名", "op": "Intersected", "values": [str(ctx_name).strip()]}
            ],
        }
    return {"mode": "AND", "criteria": [dict(item) for item in WPS_DEFAULT_FILTER_CRITERIA]}

def _format_wps_filter_condition(condition: dict) -> list[str]:
    """把 dbt condition 转成人能快速检查的文本行。"""
    if not isinstance(condition, dict):
        return ["<无筛选条件>"]
    mode = condition.get("mode") or "AND"
    lines = [f"mode: {mode}"]
    criteria = condition.get("criteria") or []
    if not criteria:
        lines.append("- <无 criteria>")
        return lines
    for item in criteria:
        if not isinstance(item, dict):
            lines.append(f"- {item}")
            continue
        field = item.get("field")
        op = item.get("op")
        values = item.get("values", [])
        op_label = WPS_FILTER_OP_LABELS.get(str(op), "")
        op_text = f"{op}({op_label})" if op_label else str(op)
        lines.append(f"- {field} {op_text} {values}")
    return lines

def _print_wps_read_summary(records: list, sheet_name: str, fields: list[str], condition: dict, target_id=None, target_name=None) -> None:
    """在逐条处理前输出读取来源、筛选条件和学生总数。"""
    print(f"[汇总] 共{len(records)}个学生")
    print("[学生列表]")
    if records:
        for idx, rec in enumerate(records, start=1):
            name = _to_plain(rec.get("姓名")) or "<无姓名>"
            subject = _to_plain(rec.get("科目")) or "<无科目>"
            times = rec.get("课次")
            times_text = "" if _is_blank(times) else str(times)
            print(f"{idx}. {name} | 科目: {subject} | 课次: {times_text}")
    else:
        print("- 无")
    print(f"[读取目录] {Path.cwd()}")
    print(f"[读取数据表] 读取数据表: {sheet_name}")
    print(f"[读取字段] 读取字段: {', '.join(fields)}")
    if target_id:
        print(f"[二次筛选] _rid={target_id}")
    if target_name:
        print(f"[二次筛选] 姓名={target_name}")
    print("[筛选条件]")
    for line in _format_wps_filter_condition(condition):
        print(line)


def _norm_student_type(val: object) -> str:
    """标准化“新/老生”字段值，去除列表包裹与首尾空白"""
    s = "" if val is None else str(val).strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip().strip("'").strip('"')
        s = inner
    return s

def _first(v):
    """返回列表/元组的第一个元素；否则原样返回"""
    if isinstance(v, (list, tuple)) and v:
        return v[0]
    return v


def _is_blank(val) -> bool:
    """判空工具：支持 None/空串/NaN/'null'/'none'"""
    if val is None:
        return True
    if isinstance(val, float):
        try:
            import math
            return math.isnan(val)
        except Exception:
            pass
    s = str(val).strip()
    if s == "":
        return True
    if s.lower() in {"nan", "none", "null"}:
        return True
    return False

def _extract_date_str(val: object) -> str:
    """将日期字段提取为纯字符串（去除列表包裹/Null 值）"""
    s = "" if val is None else str(val).strip()
    if s.lower() in {"nan", "none", "null"}:
        return ""
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1].strip()
    return s

def _to_ms(date_str: str) -> int | None:
    """将 'YYYY/MM/DD' 或等价格式转为毫秒时间戳"""
    try:
        from datetime import datetime
        s = _extract_date_str(date_str).replace(".", "/").replace("-", "/")
        dt = datetime.strptime(s, "%Y/%m/%d")
        return int(dt.timestamp() * 1000)
    except Exception:
        return None

def _now_ms() -> int:
    """获取当前 UTC 毫秒时间戳"""
    from datetime import datetime
    return int(datetime.utcnow().timestamp() * 1000)

def _now_str_dots() -> str:
    """获取当前日期字符串：YYYY.MM.DD"""
    from datetime import datetime
    dt = datetime.now()
    return dt.strftime("%Y.%m.%d")

def _normalize_pay_way(s: object) -> str:
    """标准化支付方式：微信/支付宝/现金/其他"""
    v = (str(s).strip() if s is not None else "")
    if v.lower() in {"nan", "none", "null", ""}:
        return ""
    if v in {"微信", "支付宝", "现金"}:
        return v
    return "其他"

def _contains_ignore_case(a: str, b: str) -> bool:
    """忽略大小写的包含判断：a 是否包含于 b"""
    if a is None or b is None:
        return False
    return str(a).lower() in str(b).lower()

def _norm_match_text(val: object) -> str:
    """用于名称匹配的轻量规范化：去空白并统一大小写。"""
    s = "" if val is None else str(val).strip()
    if s.lower() in {"nan", "none", "null"}:
        return ""
    return "".join(s.split()).lower()

def _charge_name_matches(table_fee_name: object, system_charge_name: object) -> bool:
    """费用名双向包含匹配：表格“书法”可匹配系统“书法续/硬笔书法费用续”。"""
    table_name = _norm_match_text(table_fee_name)
    system_name = _norm_match_text(system_charge_name)
    if not table_name or not system_name:
        return False
    return table_name in system_name or system_name in table_name

def _extract_charge_name_from_memo(memo: object) -> str:
    text = _to_plain(memo)
    if not text or "缴费名称：" not in text:
        return ""
    tail = text.split("缴费名称：", 1)[1]
    for sep in (" 有效期至：", " 原价：", " 优惠方式：", " 实缴金额：", "\n"):
        if sep in tail:
            tail = tail.split(sep, 1)[0]
            break
    return tail.strip()

def _resolve_change_title(table_fee_name: object, system_charge_name: object, log: dict | None, fallback_id: object) -> str:
    memo_fee_name = _extract_charge_name_from_memo((log or {}).get("memo"))
    if _charge_name_matches(table_fee_name, memo_fee_name):
        return memo_fee_name
    if _charge_name_matches(table_fee_name, system_charge_name):
        return _to_plain(system_charge_name)
    return _to_plain(system_charge_name or memo_fee_name or fallback_id)

def _choose_course_id(course_list: list, fee_name: str) -> str | None:
    """根据费用/课程名称在课程列表中选择匹配的 courseId"""
    nm = str(fee_name or "").strip()
    for it in course_list:
        if not isinstance(it, dict):
            continue
        cname = it.get("courseName") or it.get("name") or it.get("className")
        cid = it.get("courseId") or it.get("id")
        if cname and cid and _charge_name_matches(nm, cname):
            return cid
    return None

def _to_plain(val):
    """将列表/集合/字符串包裹的值提取为纯文本"""
    if val is None:
        return ""
    if isinstance(val, (list, tuple, set)):
        for it in val:
            s = _to_plain(it)
            if s:
                return s
        return ""
    s = str(val).strip()
    if s.lower() in {"nan", "none", "null"}:
        return ""
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if "," in inner:
            inner = inner.split(",", 1)[0]
        inner = inner.strip().strip("'").strip('"')
        return inner
    return s

def _normalize_campus(val: str) -> str | None:
    """规范化校区：映射代码到中文校区名，取首个非空片段"""
    s = _to_plain(val)
    if not s:
        return None
    s = s.replace("，", "、")
    parts = [p.strip() for p in s.split("、") if p and p.strip()]
    token = parts[0] if parts else s.strip()
    campus_map = {
        "ON": "金溪",
        "Ol": "缤果",
        "Om": "澳尔美",
        "On": "悦书吧",
        "金溪": "金溪",
        "缤果": "缤果",
        "澳尔美": "澳尔美",
        "悦书吧": "悦书吧",
    }
    if token in campus_map:
        return campus_map[token]
    up = token.upper()
    cap = token[:1].upper() + token[1:].lower() if token else token
    if up in campus_map:
        return campus_map[up]
    if cap in campus_map:
        return campus_map[cap]
    return token or None

def _to_int_ex(val):
    """鲁棒整数解析：支持 [50]、'50.0'、单元素容器、NaN 等"""
    try:
        if val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, float):
            import math
            try:
                if math.isnan(val):
                    return None
            except Exception:
                pass
            return int(val)
        if isinstance(val, (list, tuple, set)):
            for it in val:
                ti = _to_int_ex(it)
                if ti is not None:
                    return ti
            return None
        s = str(val).strip()
        if s == "":
            return None
        if s.startswith("[") and s.endswith("]"):
            inner = s[1:-1].strip()
            if "," in inner:
                inner = inner.split(",", 1)[0]
            inner = inner.strip().strip("'").strip('"')
            if inner == "":
                return None
            try:
                return int(inner)
            except Exception:
                return int(float(inner))
        try:
            return int(s)
        except Exception:
            return int(float(s))
    except Exception:
        return None

def _to_float_ex(val):
    """鲁棒浮点解析：支持单元素容器与 '[12.3]' 字符串"""
    try:
        if val is None:
            return None
        if isinstance(val, (int, float)):
            import math
            try:
                if isinstance(val, float) and math.isnan(val):
                    return None
            except Exception:
                pass
            return float(val)
        if isinstance(val, (list, tuple, set)):
            for it in val:
                tv = _to_float_ex(it)
                if tv is not None:
                    return tv
            return None
        s = str(val).strip()
        if s == "":
            return None
        if s.startswith("[") and s.endswith("]"):
            inner = s[1:-1].strip()
            if "," in inner:
                inner = inner.split(",", 1)[0]
            inner = inner.strip().strip("'").strip('"')
            if inner == "":
                return None
            return float(inner)
        return float(s)
    except Exception:
        return None


def _create_student_archive(ticket: str, rec: dict) -> Optional[dict]:
    """为新生创建学员档案（newEnroll）
    输入：
      - ticket: 登录票据
      - rec: 表格行数据（需提供 姓名、电话 等）
    返回：
      - 包含 enrollId 的字典或 None（失败）
    """
    name = str(rec.get("姓名") or "").strip()
    phone = rec.get("电话")
    if _is_blank(phone):
        print(f"[跳过] 未填写手机号，无法建档: 姓名={name}")
        return None
    fm_name = f"{name}妈妈"
    payload = [{
        "name": "newEnroll",
        "params": {
            "chooseFillIn": {
                "fmName": fm_name,
                "originType": "到访",
                "aliasName": None,
                "headImgUrl": "http://weixin.121wty.com/default/portrait/girl01.png",
                "idNumber": None,
                "idType": None,
                "enrollBirthday": 1577808000000,
                "province": "江西省",
                "city": "抚州市",
                "area": "临川区",
                "addressInfo": "澳尔美艺术中心",
                "stuSchoolName": None,
                "stuGradeName": None,
                "stuClassName": None,
                "country": None,
                "nation": None,
                "remark": None
            },
            "mustFillIn": {
                "name": name,
                "age": 6,
                "sex": False,
                "fmPhone": str(phone).strip(),
                "relationship": "妈妈",
                "mediaId": "1446297893014085632",
                "portraitLink": "https://app-1252766259.cos.ap-guangzhou.myqcloud.com/portrait/woman02.png",
                "enrollmentTeacherId": "1959088561210785793",
                "originType": "到访"
            },
            "orgId": DEFAULT_ORG_ID
        }
    }]
    print("[调试] 准备提交 newEnroll 数据包:")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    url = "https://api.leixiaofeng.net/wcmds/execute"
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
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        print("[调试] newEnroll 响应:")
        print(json.dumps(obj, ensure_ascii=False, indent=2))
        rid = None
        try:
            res = obj.get("result", [])
            if res and isinstance(res[0], dict):
                r = res[0].get("response")
                if isinstance(r, dict):
                    if "enrollId" in r:
                        rid = r.get("enrollId")
                    else:
                        for k, v in r.items():
                            if isinstance(v, dict) and "enrollId" in v:
                                rid = v.get("enrollId")
                                break
        except Exception:
            rid = None
        if rid:
            print(f"[调试] 返回 enrollId: {rid}")
            _fetch_parent_ids(ticket, rid)
        else:
            print("[调试] 响应中未找到 enrollId 字段")
        return {"enrollId": rid, "response": obj}
    except Exception as e:
        print(f"[错误] 提交 newEnroll 失败: {e}")
        return None


def _debug_list_existing_charges(ticket: str, name: str) -> list:
    """调试查询已有费用信息：
    - 使用 getChargeInfoList 搜索学员费用
    - 输出每条费用的 chargeName 与 chargeId
    - 若 response 为空，说明没有费用，进行调试输出
    """
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getChargeInfoList",
        "params": {
            "type": "学员费用",
            "searchValue": str(name).strip(),
            "enrollStatus": "在读",
            "validStatus": "有效",
            "orgId": DEFAULT_ORG_ID
        }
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
    print(f"[调试] 查询已有费用: 姓名={name}")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        results = obj.get("result", [])
        if not results or "response" not in results[0]:
            print("[调试] 响应缺少 response 字段，视为无费用")
            return []
        resp_data = results[0]["response"]
        items = []
        if isinstance(resp_data, list):
            items = resp_data
        elif isinstance(resp_data, dict):
            if "chargeInfoList" in resp_data and isinstance(resp_data["chargeInfoList"], list):
                items = resp_data["chargeInfoList"]
            elif "list" in resp_data and isinstance(resp_data["list"], list):
                items = resp_data["list"]
        if not items:
            print("[调试] response 为空，表示该学员没有费用")
            return []
        print(f"[调试] 费用条目数: {len(items)}")
        collected = []
        for it in items:
            if isinstance(it, dict):
                cn = it.get("chargeName")
                cid = it.get("chargeId")
                rt = it.get("remainTimes")
                if rt is None:
                    rt = it.get("remainNum")
                eid = it.get("enrollId") or it.get("enrollID") or it.get("id")
                print(f"  - 费用名称: {cn} | 费用ID: {cid} | 剩余课时: {rt} | enrollId: {eid}")
                collected.append({"chargeName": cn, "chargeId": cid, "remainTimes": rt, "enrollId": eid})
            else:
                print(f"  - {it}")
        return collected
    except Exception as e:
        print(f"[错误] 查询已有费用失败: {e}")
        return []


def _fetch_course_ids(ticket: str) -> list:
    """在新增费用前获取所有课程ID，用于后续匹配使用"""
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getCourseList",
        "params": {"type": "分班", "orgId": DEFAULT_ORG_ID}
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
    print("[调试] 开始获取课程列表(分班)")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        if not res or "response" not in res[0]:
            print("[调试] 响应缺少 response 字段，视为无课程")
            return []
        resp_data = res[0]["response"]
        items = []
        if isinstance(resp_data, list):
            items = resp_data
        elif isinstance(resp_data, dict):
            for key in ("courseList", "list"):
                v = resp_data.get(key)
                if isinstance(v, list):
                    items = v
                    break
            if not items:
                for v in resp_data.values():
                    if isinstance(v, list):
                        items = v
                        break
        if not items:
            print("[调试] response 为空，表示当前无课程")
            return []
        print(f"[调试] 课程条目数: {len(items)}")
        collected = []
        for it in items:
            if not isinstance(it, dict):
                print(f"  - {it}")
                continue
            cid = it.get("courseId") or it.get("id")
            cname = it.get("courseName") or it.get("name") or it.get("className")
            print(f"  - 课程名称: {cname} | 课程ID: {cid}")
            collected.append({"courseId": cid, "courseName": cname, "raw": it})
        return collected
    except Exception as e:
        print(f"[错误] 获取课程列表失败: {e}")
        return []

def _fetch_parent_ids(ticket: str, enroll_id: str) -> list:
    """获取该学生家长的 enrollFmId 列表"""
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getPayers",
        "params": {"enrollId": str(enroll_id).strip(), "orgId": DEFAULT_ORG_ID}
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
    print(f"[调试] 获取家长列表: enrollId={enroll_id}")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        if not res or "response" not in res[0]:
            print("[调试] 响应缺少 response 字段，视为无家长信息")
            return []
        resp_data = res[0]["response"]
        items = []
        if isinstance(resp_data, list):
            items = resp_data
        elif isinstance(resp_data, dict):
            for key in ("payers", "list"):
                v = resp_data.get(key)
                if isinstance(v, list):
                    items = v
                    break
            if not items:
                for v in resp_data.values():
                    if isinstance(v, list):
                        items = v
                        break
        if not items:
            print("[调试] 家长列表为空")
            return []
        print(f"[调试] 家长条目数: {len(items)}")
        collected = []
        for it in items:
            if not isinstance(it, dict):
                print(f"  - {it}")
                continue
            fm_id = it.get("enrollFmId") or it.get("payerId") or it.get("fmId") or it.get("id")
            fm_name = it.get("fmName") or it.get("name")
            fm_phone = it.get("fmPhone") or it.get("phone")
            relation = it.get("relationship") or it.get("relation")
            print(f"  - 家长: {fm_name} | 关系: {relation} | 电话: {fm_phone} | enrollFmId: {fm_id}")
            collected.append({"enrollFmId": fm_id, "name": fm_name, "phone": fm_phone, "relationship": relation, "raw": it})
        return collected
    except Exception as e:
        print(f"[错误] 获取家长列表失败: {e}")
        return []

def _fetch_fee_labels(ticket: str) -> list:
    global _FEE_LABELS_LOADED, _FEE_LABELS_CACHE
    if _FEE_LABELS_LOADED and _FEE_LABELS_CACHE:
        return list(_FEE_LABELS_CACHE.values())
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getLabelList",
        "params": {"type": "学员费用", "orgId": DEFAULT_ORG_ID}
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
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        labels = []
        if res and isinstance(res[0], dict):
            r = res[0].get("response") or {}
            if isinstance(r, list):
                labels = r
            elif isinstance(r, dict):
                for k in ("labelList", "list"):
                    v = r.get(k)
                    if isinstance(v, list):
                        labels = v
                        break
                if not labels:
                    for v in r.values():
                        if isinstance(v, list):
                            labels = v
                            break
        cache = {}
        for it in labels:
            if not isinstance(it, dict):
                continue
            lab = it.get("label") or it.get("name")
            if lab:
                cache[str(lab).strip()] = {
                    "id": it.get("id"),
                    "label": lab,
                    "isCanDel": it.get("isCanDel", True)
                }
        _FEE_LABELS_CACHE = cache
        _FEE_LABELS_LOADED = True
        return list(cache.values())
    except Exception as e:
        print(f"[错误] 获取费用标签失败: {e}")
        _FEE_LABELS_LOADED = True
        _FEE_LABELS_CACHE = {}
        return []

def _resolve_charge_label(ticket: str, campus_text: object) -> Optional[dict]:
    lab_name = _normalize_campus(campus_text)
    if not lab_name:
        return None
    if not _FEE_LABELS_LOADED:
        _fetch_fee_labels(ticket)
    hit = _FEE_LABELS_CACHE.get(str(lab_name).strip())
    if hit:
        return hit
    return None

def _submit_new_charge(ticket: str, payload: dict) -> dict:
    url = "https://api.leixiaofeng.net/wcmds/execute"
    data = json.dumps([payload]).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "ticket": ticket,
        "Origin": "https://pc.leixiaofeng.net",
        "Referer": "https://pc.leixiaofeng.net/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 Edg/145.0.0.0",
        "Accept-Encoding": "gzip",
    }
    print("[调试] 提交新增费用数据包:")
    print(json.dumps([payload], ensure_ascii=False, indent=2))
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read()
        if resp.info().get('Content-Encoding') == 'gzip':
            body = gzip.decompress(body)
    obj = json.loads(body.decode("utf-8"))
    cid = _extract_charge_id(obj)
    if cid:
        print(f"[调试] 新增费用成功，chargeId: {cid}")
    elif _submit_response_ok(obj):
        print("[调试] 新增费用接口返回成功，但未解析到 chargeId")
    return {"obj": obj, "chargeId": cid}

def _extract_charge_id(obj: object) -> str | None:
    """从接口响应中递归提取 chargeId，兼容 response 层级变化。"""
    if isinstance(obj, dict):
        for key in ("chargeId", "id"):
            val = obj.get(key)
            if val:
                return str(val)
        for val in obj.values():
            hit = _extract_charge_id(val)
            if hit:
                return hit
    elif isinstance(obj, list):
        for item in obj:
            hit = _extract_charge_id(item)
            if hit:
                return hit
    return None

def _submit_response_ok(obj: object) -> bool:
    """判断雷小锋接口是否返回成功。"""
    if isinstance(obj, dict):
        code = obj.get("code")
        if code in (200, "200"):
            return True
        result = obj.get("result")
        if isinstance(result, list) and result:
            return any(_submit_response_ok(item) for item in result)
        response = obj.get("response")
        if response is True:
            return True
        if isinstance(response, dict) and response.get("result") is True:
            return True
    return False

def _mark_entered_after_submit(rec: dict, submit_ret: dict, charge_name: object) -> None:
    """提交成功但缺少 chargeId 时，仍把表格行标记为已录入。"""
    obj = submit_ret.get("obj") if isinstance(submit_ret, dict) else None
    if not (submit_ret.get("chargeId") if isinstance(submit_ret, dict) else None) and not _submit_response_ok(obj):
        return
    upd = globals().get("update_dbt")
    if not upd:
        return
    title = str(charge_name or "费用").strip() or "费用"
    entry = f"- 费用: {title}\n  - 状态: 接口已返回成功，未解析到 chargeId"
    try:
        upd(data={"_rid": rec.get("_rid"), "系统变动": entry, "是否录入系统": 1}, sheet_name=FEES_SHEET_NAME)
    except Exception as e:
        print(f"[调试] 写回是否录入系统失败: {e}")

def _fetch_charge_basic_info(ticket: str, charge_id: str) -> dict:
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getChargeBasicInfo",
        "params": {"chargeId": str(charge_id).strip(), "orgId": DEFAULT_ORG_ID}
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
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        if res and isinstance(res[0], dict):
            return res[0].get("response") or {}
        return {}
    except Exception as e:
        print(f"[错误] 根据 chargeId 获取费用信息失败: {e}")
        return {}

def _pick_latest_log(logs: list) -> dict | None:
    if not logs:
        return None
    def parse_dt(s):
        try:
            from datetime import datetime
            return datetime.strptime(str(s).strip(), "%Y/%m/%d %H:%M")
        except Exception:
            return None
    logs_with_dt = []
    for lg in logs:
        dt = parse_dt(lg.get("createDate"))
        if dt:
            logs_with_dt.append((dt, lg))
    if logs_with_dt:
        logs_with_dt.sort(key=lambda x: x[0], reverse=True)
        return logs_with_dt[0][1]
    return logs[-1]

def _write_system_change_by_charge(ticket: str, rec: dict, charge_id: str, charge_name: str, submit_payload: dict | None = None) -> None:
    info = _fetch_charge_basic_info(ticket, charge_id)
    logs = []
    if isinstance(info, dict):
        v = info.get("chargeLogInfoList")
        if isinstance(v, list):
            logs = v
    latest = _pick_latest_log(logs)
    def _fmt_latest(lg: dict | None) -> str:
        if not lg:
            return "  - 最近: 无日志"
        d = lg.get("createDate")
        t = lg.get("type")
        a = lg.get("amount")
        times_v = lg.get("times")
        memo = (lg.get("memo") or "").strip().replace("\n", " ")
        segs = []
        if not _is_blank(d):
            segs.append(f"[{d}]")
        if not _is_blank(t):
            segs.append(str(t))
        if a is not None and not _is_blank(a):
            segs.append(f"{a}")
        if times_v is not None and not _is_blank(times_v):
            segs.append(f"(课次:{times_v})")
        base = "  - 最近: " + (" ".join(segs) if segs else "")
        if not _is_blank(memo):
            return base + f"\n  - 摘要: {memo[:200]}"
        return base
    def _ms_to_str(ms: object) -> str:
        try:
            if ms is None:
                return ""
            msf = int(float(ms))
            from datetime import datetime
            return datetime.fromtimestamp(msf/1000).strftime("%Y.%m.%d")
        except Exception:
            return ""
    # 提交字段尽可能详细地写入系统变动
    table_name = str(rec.get("姓名") or "").strip()
    table_fee = str(rec.get("费用名称") or "").strip()
    table_times = rec.get("课次")
    table_orig_times = rec.get("原课时")
    table_real = rec.get("实收金额")
    table_payway = rec.get("支付方式")
    table_end = rec.get("有效期至")
    table_remark = rec.get("备注")
    table_campus = rec.get("校区")
    # 尝试从费用基础信息中抓取关键信息
    basic = info if isinstance(info, dict) else {}
    b_charge = (basic.get("chargeInfo") or {}) if isinstance(basic.get("chargeInfo"), dict) else {}
    # 优先使用系统查询到的字段，其次再用提交数据，最后表格数据
    p = (submit_payload or {}).get("params") if isinstance(submit_payload, dict) else None
    label_obj = b_charge.get("chargeLabel") if isinstance(b_charge.get("chargeLabel"), dict) else None
    if not label_obj and isinstance(p, dict) and isinstance(p.get("chargeLabel"), dict):
        label_obj = p.get("chargeLabel")
    label_txt = None
    if label_obj:
        lab = label_obj.get("label") or label_obj.get("name")
        lid = label_obj.get("id")
        label_txt = f"{lab}({lid})" if lab or lid else None
    lines = []
    prefer_title = _resolve_change_title(table_fee, b_charge.get("chargeName") or charge_name, latest, charge_id)
    lines.append(f"- 费用: {prefer_title}")
    # 基础信息金额与课时
    amt_fields = []
    for k in ("originAmount", "derateAmount", "afterDiscountAmount", "realChargeAmount"):
        v = b_charge.get(k) if b_charge.get(k) is not None else (p.get(k) if isinstance(p, dict) else None)
        if v is not None and not _is_blank(v):
            cname = {"originAmount":"原价","derateAmount":"减免","afterDiscountAmount":"折后","realChargeAmount":"实收"}[k]
            amt_fields.append(f"{cname}:{v}")
    times_fields = []
    for k in ("buyTimes","giveTimes","totalTimes"):
        v = b_charge.get(k) if b_charge.get(k) is not None else (p.get(k) if isinstance(p, dict) else None)
        if v is not None and not _is_blank(v):
            cname = {"buyTimes":"购买","giveTimes":"赠送","totalTimes":"总课时"}[k]
            times_fields.append(f"{cname}:{v}")
    if amt_fields:
        lines.append("  - 金额: " + "，".join(amt_fields))
    if times_fields:
        lines.append("  - 课时: " + "，".join(times_fields))
    # 支付与有效期等
    pay_way = b_charge.get("payWay") or (p.get("payWay") if isinstance(p, dict) else None)
    pay_date = _ms_to_str(b_charge.get("payDate") if b_charge.get("payDate") is not None else (p.get("payDate") if isinstance(p, dict) else None))
    end_date = _ms_to_str(b_charge.get("endTime") if b_charge.get("endTime") is not None else (p.get("endTime") if isinstance(p, dict) else None))
    payer = b_charge.get("payerName") or (p.get("payerName") if isinstance(p, dict) else None)
    sale = (b_charge.get("salePersonName") or b_charge.get("salePerson")) or (p.get("salePersonName") if isinstance(p, dict) else None)
    if pay_way:
        lines.append(f"  - 支付方式: {pay_way}")
    if payer:
        lines.append(f"  - 缴费人: {payer}")
    if sale:
        lines.append(f"  - 销售人: {sale}")
    if end_date:
        lines.append(f"  - 有效期至: {end_date}")
    if pay_date:
        lines.append(f"  - 支付日期: {pay_date}")
    if label_txt:
        lines.append(f"  - 费用标签: {label_txt}")
    # 仅显示系统/提交的标签，不显示表格标签
    # 备注
    b_remark = b_charge.get("remark") or (p.get("remark") if isinstance(p, dict) else None)
    if b_remark:
        lines.append(f"  - 备注: {str(b_remark).strip()[:300]}")
    # 最新日志
    lines.append(_fmt_latest(latest))
    entry = "\n".join(lines)
    upd = globals().get("update_dbt")
    if upd:
        try:
            upd(data={"_rid": rec.get("_rid"), "系统变动": entry, "是否录入系统": 1}, sheet_name=FEES_SHEET_NAME)
        except Exception as e:
            print(f"[调试] 写回系统变动失败: {e}")

def _to_iso_z(date_str: str) -> str:
    try:
        from datetime import datetime
        s = _extract_date_str(date_str).replace(".", "/").replace("-", "/")
        dt = datetime.strptime(s, "%Y/%m/%d")
        return dt.strftime("%Y-%m-%d") + "T00:00:00.000Z"
    except Exception:
        return ""

def _now_iso_z() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

def _fetch_charge_logs_internal(ticket: str, enroll_id: str, start_iso: str, end_iso: str) -> list:
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getChargeLogsInternalDate",
        "params": {"startDate": start_iso, "endDate": end_iso, "enrollId": str(enroll_id).strip(), "orgId": DEFAULT_ORG_ID}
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
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        if res and isinstance(res[0], dict):
            r = res[0].get("response") or {}
            v = r.get("chargeLogInfoList")
            if isinstance(v, list):
                return v
        return []
    except Exception as e:
        print(f"[错误] 获取费用区间日志失败: {e}")
        return []

def _write_system_change_from_logs(rec: dict, logs: list, charge_name_or_id: str) -> None:
    latest = None
    filtered = []
    for lg in logs:
        t = str(lg.get("type") or "")
        if ("续费" in t) or ("缴费" in t):
            filtered.append(lg)
    if filtered:
        latest = filtered[0]
    elif logs:
        latest = logs[0]
    latest_title = _resolve_change_title(rec.get("费用名称"), charge_name_or_id, latest, charge_name_or_id)
    lines = [f"- 费用: {latest_title}"]
    # 最近日志
    if latest is None:
        lines.append("  - 最近: 无日志")
    else:
        d = latest.get("createDate")
        t = latest.get("type")
        a = latest.get("amount")
        times_v = latest.get("times")
        memo = (latest.get("memo") or "").strip().replace("\n", " ")
        segs = []
        if not _is_blank(d):
            segs.append(f"[{d}]")
        if not _is_blank(t):
            segs.append(str(t))
        if a is not None and not _is_blank(a):
            segs.append(f"{a}")
        if times_v is not None and not _is_blank(times_v):
            segs.append(f"(课次:{times_v})")
        lines.append("  - 最近: " + (" ".join(segs) if segs else ""))
        if not _is_blank(memo):
            lines.append(f"  - 摘要: {memo[:200]}")
    entry = "\n".join(lines)
    upd = globals().get("update_dbt")
    if upd:
        try:
            upd(data={"_rid": rec.get("_rid"), "系统变动": entry, "是否录入系统": 1}, sheet_name=FEES_SHEET_NAME)
        except Exception as e:
            print(f"[调试] 写回系统变动失败: {e}")

def _fetch_enroll_charge_list(ticket: str, enroll_id: str) -> list:
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getEnrollChargeList",
        "params": {"enrollId": str(enroll_id).strip(), "orgId": DEFAULT_ORG_ID}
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
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        obj = json.loads(body.decode("utf-8"))
        res = obj.get("result", [])
        if res and isinstance(res[0], dict):
            r = res[0].get("response") or {}
            if isinstance(r, list):
                items = r
                filtered = [it for it in items if (isinstance(it, dict) and str(it.get("remainType") or "").strip() == "正常")]
                return filtered
            if isinstance(r, dict):
                items = []
                for key in ("chargeList", "list", "cardList"):
                    v = r.get(key)
                    if isinstance(v, list):
                        items = v
                        break
                # fallback: search any list-typed values
                if not items:
                    for v in r.values():
                        if isinstance(v, list):
                            items = v
                            break
                filtered = [it for it in items if (isinstance(it, dict) and str(it.get("remainType") or "").strip() == "正常")]
                return filtered
        return []
    except Exception as e:
        print(f"[错误] 获取学员费用列表失败: {e}")
        return []

def _build_follow_charge_payload(ticket: str, rec: dict, enroll_id: str, charge_id: str, payer: dict) -> dict:
    name = str(rec.get("姓名") or "").strip()
    fee_name = str(rec.get("费用名称") or "").strip()
    orig_times = rec.get("原课时")
    total_times = rec.get("课次")
    give_times = None
    try:
        bi = int(orig_times) if orig_times is not None else None
        ti = int(total_times) if total_times is not None else None
        give_times = (ti - bi) if (ti is not None and bi is not None) else None
    except Exception:
        give_times = None
    derate_amount = rec.get("额外优惠") or 0
    origin_amount = rec.get("课程费用")
    real_amount = rec.get("实收金额")
    end_ms = _to_ms(rec.get("有效期至"))
    pay_way = _normalize_pay_way(rec.get("支付方式"))
    pay_date = _now_ms()
    payer_name = (payer.get("name") if isinstance(payer, dict) else None) or (name + "妈妈")
    payer_fm_id = (payer.get("enrollFmId") if isinstance(payer, dict) else None)
    charge_name_final = (fee_name + "费用") if fee_name else "费用"
    sale_person_name = "小张老师"
    sale_person_id = "1959088561210785793"
    remark = rec.get("备注")
    after_discount_amount = None
    try:
        if real_amount is not None:
            after_discount_amount = f"{float(real_amount):.2f}"
    except Exception:
        after_discount_amount = None
    effective_str = _extract_date_str(rec.get("有效期至"))
    today_str = _now_str_dots()
    campus_label = _normalize_campus(rec.get("校区"))
    charge_label_obj = _resolve_charge_label(ticket, rec.get("校区"))
    base_lines = [
        f"缴费类型：按课时缴费",
        f"缴费名称：{charge_name_final if fee_name else '费用'}",
        f"有效期至：{effective_str if effective_str else ''}",
        f"原价：{origin_amount if origin_amount is not None else ''}",
        f"优惠方式：{'减免' if derate_amount not in (None, 0) else ''}",
        f"优惠后价格：{after_discount_amount if after_discount_amount is not None else ''}",
        f"实缴金额：{real_amount if real_amount is not None else ''}",
        f"续费提醒：打开",
        f"请假次数限制：2",
        f"缴费人：{payer_name if payer_name else ''}",
        f"支付方式：{pay_way if pay_way else ''}",
        f"备注：{remark if remark else ''}",
        f"购买课时：{orig_times if orig_times is not None else ''}",
        f"赠送课时：{give_times if give_times is not None else ''}",
        f"历史课时：0",
        f"总课时：{total_times if total_times is not None else ''}",
        f"销售人：{sale_person_name}",
        f"最近缴费日期：{today_str}",
        f"费用标签：{campus_label or '无'}",
    ]
    new_remark = "\n".join(base_lines)
    payload = {
        "name": "createFollowCharge",
        "params": {
            "startTime": None,
            "enrollId": str(enroll_id) if enroll_id else None,
            "chargeId": str(charge_id) if charge_id else None,
            "endTime": end_ms,
            "payerEnrollFmId": payer_fm_id,
            "payerName": payer_name,
            "chargeName": charge_name_final,
            "chargeType": "按课时缴费",
            "chargeSubType": "有期限",
            "originAmount": origin_amount,
            "derateAmount": derate_amount,
            "discount": None,
            "afterDiscountAmount": after_discount_amount,
            "realChargeAmount": real_amount,
            "buyTimes": orig_times,
            "giveTimes": give_times,
            "totalTimes": total_times,
            "isRenewalFeeWarning": True,
            "leaveTimesLimit": 2,
            "payWay": pay_way,
            "remark": remark,
            "payDate": pay_date,
            "salePerson": sale_person_name,
            "salePersonName": sale_person_name,
            "salePersonId": sale_person_id,
            "materialCosts": None,
            "chargeLabel": charge_label_obj,
            "medias": [],
            "startDate": None,
            "overflowTimes": 0,
            "overdueTimes": 0,
            "nextPsId": "1673606671068299264",
            "psId": "1673606671068299264",
            "newRemark": new_remark,
            "isDeductOverDateTimes": False,
            "isDeductOverfolwTimes": False,
            "isReservedRemainTimes": True,
            "orgId": DEFAULT_ORG_ID
        }
    }
    return payload

def _post_submit_query(ticket: str, enroll_id: str, charge_id: str, rec: dict) -> None:
    start_iso = _to_iso_z(rec.get("收入日期"))
    end_iso = _now_iso_z()
    logs = _fetch_charge_logs_internal(ticket, str(enroll_id), start_iso, end_iso)
    if not logs:
        print("[查询] 提交后未找到费用记录")
        return
    tgt = []
    for lg in logs:
        cid = str(lg.get("chargeId") or "")
        if not charge_id or cid == str(charge_id):
            tgt.append(lg)
    if not tgt:
        print("[查询] 提交后无匹配该费用ID的记录")
        return
    print(f"[查询] 提交后匹配到 {len(tgt)} 条记录")
    for lg in tgt:
        d = lg.get("createDate")
        t = lg.get("type")
        a = lg.get("amount")
        tv = lg.get("times")
        memo = (lg.get("memo") or "")[:60]
        segs = []
        if d:
            segs.append(f"[{d}]")
        if t:
            segs.append(str(t))
        if a is not None:
            segs.append(f"{a}")
        if tv is not None:
            segs.append(f"(课次:{tv})")
        tail = f" | {memo}" if memo else ""
        print("  - " + " ".join(segs) + tail)
def _handle_renew(ticket: str, archive: dict, rec: dict) -> None:
    name = str(rec.get("姓名") or "").strip()
    entered_flag = rec.get("是否录入系统")
    if not (str(entered_flag).strip() == "0" or entered_flag == 0):
        print(f"[跳过] {name} 续费：是否录入系统={entered_flag}")
        return
    eid = None
    if isinstance(archive, dict):
        for key in ("enrollId", "id", "enrollID", "enrollInfoId"):
            v = archive.get(key)
            if v:
                eid = v
                break
    if not eid:
        all_archives = fetch_all_enrolls(ticket, DEFAULT_ORG_ID)
        matched = [a for a in all_archives if (_name_of(a) == name)]
        if not matched:
            print(f"[跳过] {name} 续费：未找到学员档案")
            return
        for key in ("enrollId", "id", "enrollID", "enrollInfoId"):
            v = matched[0].get(key)
            if v:
                eid = v
                break
    if not eid:
        print(f"[跳过] {name} 续费：无法确定 enrollId")
        return
    charges = _fetch_enroll_charge_list(ticket, str(eid))
    fee_name = rec.get("费用名称")
    if not charges:
        print(f"[信息] {name} 续费：无费用列表，改为创建新费用")
        parents = _fetch_parent_ids(ticket, str(eid))
        payer = None
        for p in parents:
            rel = str(p.get("relationship") or "").strip()
            if rel in {"妈妈", "父亲", "爸爸"}:
                payer = p
                break
        if not payer and parents:
            payer = parents[0]
        courses = _fetch_course_ids(ticket)
        course_id = _choose_course_id(courses, rec.get("费用名称"))
        payload_new = _build_new_charge_payload(ticket, rec, str(eid), payer or {}, course_id)
        ret_new = _submit_new_charge(ticket, payload_new)
        cid_new = ret_new.get("chargeId")
        if cid_new:
            _write_system_change_by_charge(ticket, rec, cid_new, payload_new["params"].get("chargeName"), payload_new)
        else:
            _mark_entered_after_submit(rec, ret_new, payload_new["params"].get("chargeName"))
        _post_submit_query(ticket, str(eid), str(cid_new), rec)
        return
    print(f"[调试] {name} 费用列表条目数: {len(charges)}")
    for it in charges:
        if isinstance(it, dict):
            cn = it.get("chargeName")
            cid = it.get("chargeId") or it.get("id")
            rt = it.get("remainTimes") or it.get("remainNum")
            print(f"  - 费用名称: {cn} | 费用ID: {cid} | 剩余课时: {rt}")
        else:
            print(f"  - {it}")
    # 名称匹配逻辑已停用，改为基于日志(type含“续费”/“缴费”)与表格课次(times)匹配
    # 1) 名称匹配用于决定新建 vs 续费
    target = None
    if fee_name:
        nm = str(fee_name).strip()
        for it in charges:
            cn = (it.get("chargeName") or "")
            if _charge_name_matches(nm, cn):
                target = it
                break
    # 2) 课次匹配用于判断是否已录入系统（避免重复录入）
    rec_times_int = _to_int_ex(rec.get("课次"))
    start_iso = _to_iso_z(rec.get("收入日期"))
    end_iso = _now_iso_z()
    logs_range = _fetch_charge_logs_internal(ticket, str(eid), start_iso, end_iso)
    dup_logs = []
    for lg in logs_range:
        t = str(lg.get("type") or "")
        if (("续费" in t) or ("缴费" in t)):
            ti = _to_int_ex(lg.get("times"))
            if (rec_times_int is not None) and (ti == rec_times_int):
                dup_logs.append(lg)
    if dup_logs and target:
        print(f"[跳过] {name} 续费：区间内已存在相同课次的费用记录，避免重复录入")
        upd = globals().get("update_dbt")
        if upd:
            try:
                _write_system_change_from_logs(rec, dup_logs, (fee_name or "费用"))
                upd(data={"_rid": rec.get("_rid"), "是否录入系统": 1}, sheet_name=FEES_SHEET_NAME)
            except Exception as e:
                print(f"[调试] 更新是否录入系统失败: {e}")
        return
    # 3) 未发现重复，按名称匹配结果决定续费或新建
    if not target:
        print(f"[信息] {name} 续费：未找到匹配费用，改为创建新费用")
        parents = _fetch_parent_ids(ticket, str(eid))
        payer = None
        for p in parents:
            rel = str(p.get("relationship") or "").strip()
            if rel in {"妈妈", "父亲", "爸爸"}:
                payer = p
                break
        if not payer and parents:
            payer = parents[0]
        courses = _fetch_course_ids(ticket)
        course_id = _choose_course_id(courses, rec.get("费用名称"))
        payload_new = _build_new_charge_payload(ticket, rec, str(eid), payer or {}, course_id)
        ret_new = _submit_new_charge(ticket, payload_new)
        cid_new = ret_new.get("chargeId")
        if cid_new:
            _write_system_change_by_charge(ticket, rec, cid_new, payload_new["params"].get("chargeName"), payload_new)
        else:
            _mark_entered_after_submit(rec, ret_new, payload_new["params"].get("chargeName"))
        return
    charge_id = target.get("chargeId") or target.get("id")
    parents = _fetch_parent_ids(ticket, str(eid))
    payer = None
    for p in parents:
        rel = str(p.get("relationship") or "").strip()
        if rel in {"妈妈", "父亲", "爸爸"}:
            payer = p
            break
    if not payer and parents:
        payer = parents[0]
    payload = _build_follow_charge_payload(ticket, rec, str(eid), str(charge_id), payer or {})
    ret_follow = _submit_new_charge(ticket, payload)
    cid_follow = ret_follow.get("chargeId")
    if cid_follow:
        _write_system_change_by_charge(ticket, rec, cid_follow, payload["params"].get("chargeName"), payload)
        _post_submit_query(ticket, str(eid), str(cid_follow), rec)
    else:
        _mark_entered_after_submit(rec, ret_follow, payload["params"].get("chargeName"))

def _build_new_charge_payload(ticket: str, rec: dict, enroll_id: str, payer: dict, course_id: str) -> dict:
    name = str(rec.get("姓名") or "").strip()
    fee_name = str(rec.get("费用名称") or "").strip()
    orig_times = rec.get("原课时")
    total_times = rec.get("课次")
    give_times = None
    try:
        bi = int(orig_times) if orig_times is not None else None
        ti = int(total_times) if total_times is not None else None
        give_times = (ti - bi) if (ti is not None and bi is not None) else None
    except Exception:
        give_times = None
    derate_amount = rec.get("额外优惠")
    origin_amount = rec.get("课程费用")
    real_amount = rec.get("实收金额")
    end_ms = _to_ms(rec.get("有效期至"))
    pay_way = _normalize_pay_way(rec.get("支付方式"))
    pay_date = _now_ms()
    payer_name = (payer.get("name") if isinstance(payer, dict) else None) or (name + "妈妈")
    payer_fm_id = (payer.get("enrollFmId") if isinstance(payer, dict) else None)
    charge_name_final = (fee_name + "费用") if fee_name else "费用"
    sale_person_name = "小张老师"
    sale_person_id = "1959088561210785793"
    remark = rec.get("备注")
    after_discount_amount = None
    try:
        if real_amount is not None:
            after_discount_amount = f"{float(real_amount):.2f}"
    except Exception:
        after_discount_amount = None
    effective_str = _extract_date_str(rec.get("有效期至"))
    today_str = _now_str_dots()
    campus_label_new = _normalize_campus(rec.get("校区"))
    charge_label_obj = _resolve_charge_label(ticket, rec.get("校区"))
    base_lines = [
        f"缴费类型：按课时缴费",
        f"缴费名称：{charge_name_final if fee_name else '费用'}",
        f"有效期至：{effective_str if effective_str else ''}",
        f"原价：{origin_amount if origin_amount is not None else ''}",
        f"优惠方式：{'减免' if derate_amount is not None else ''}",
        f"优惠后价格：{after_discount_amount if after_discount_amount is not None else ''}",
        f"实缴金额：{real_amount if real_amount is not None else ''}",
        f"续费提醒：打开",
        f"请假次数限制：2",
        f"缴费人：{payer_name if payer_name else ''}",
        f"支付方式：{pay_way if pay_way else ''}",
        f"备注：{remark if remark else ''}",
        f"购买课时：{orig_times if orig_times is not None else ''}",
        f"赠送课时：{give_times if give_times is not None else ''}",
        f"历史课时：0",
        f"总课时：{total_times if total_times is not None else ''}",
        f"销售人：{sale_person_name}",
        f"最近缴费日期：{today_str}",
        f"费用标签：{campus_label_new or '无'}",
    ]
    new_remark = "\n".join(base_lines)
    payload = {
        "name": "createNewCharge",
        "params": {
            "startTime": None,
            "enrollId": str(enroll_id) if enroll_id else None,
            "courseId": str(course_id) if course_id else None,
            "priceStandardId": "1673606671068299264",
            "endTime": end_ms,
            "payerEnrollFmId": payer_fm_id,
            "payerName": payer_name,
            "chargeName": charge_name_final,
            "chargeType": "按课时缴费",
            "chargeSubType": "有期限",
            "originAmount": origin_amount,
            "derateAmount": derate_amount,
            "discount": None,
            "afterDiscountAmount": after_discount_amount,
            "realChargeAmount": real_amount,
            "buyTimes": orig_times,
            "giveTimes": give_times,
            "totalTimes": total_times,
            "isRenewalFeeWarning": True,
            "leaveTimesLimit": 2,
            "payWay": pay_way,
            "remark": remark,
            "payDate": pay_date,
            "salePerson": sale_person_name,
            "salePersonName": sale_person_name,
            "salePersonId": sale_person_id,
            "materialCosts": None,
            "chargeLabel": charge_label_obj,
            "medias": [],
            "startDate": None,
            "newRemark": new_remark,
            "orgId": DEFAULT_ORG_ID
        }
    }
    return payload


def _process_record(ticket: str, rec: dict) -> None:
    name = rec.get("姓名")
    tp = _norm_student_type(rec.get("新/老生"))
    entered_flag = rec.get("是否录入系统")
    phone = rec.get("电话")
    if not name:
        print("[跳过] 姓名为空")
        return
    if tp == "体验":
        print(f"[跳过] 体验生 {name}")
        return
    if not (str(entered_flag).strip() == "0" or entered_flag == 0):
        print(f"[跳过] {name} 是否录入系统={entered_flag}")
        return
    if tp == "老生":
        archives = fetch_all_enrolls(ticket, DEFAULT_ORG_ID)
        matched = [a for a in archives if (_name_of(a) == str(name).strip())]
        archive = matched[0] if matched else {}
        _handle_renew(ticket, archive, rec)
        return
    if tp == "新生":
        archives = fetch_all_enrolls(ticket, DEFAULT_ORG_ID)
        matched = [a for a in archives if (_name_of(a) == str(name).strip())]
        exists = len(matched) > 0
        if exists:
            print(f"[跳过] 已在档案中存在该新生: {name}")
            charge_items = _debug_list_existing_charges(ticket, str(name).strip())
            enroll_id_from_charge = None
            for it in charge_items:
                if it.get("enrollId"):
                    enroll_id_from_charge = it.get("enrollId")
                    break
            enroll_id_from_archive = None
            if matched:
                m = matched[0]
                for key in ("enrollId", "id", "enrollID", "enrollInfoId"):
                    v = m.get(key)
                    if v:
                        enroll_id_from_archive = v
                        break
            final_eid = enroll_id_from_charge or enroll_id_from_archive
            fee_name = rec.get("费用名称")
            need_add = (len(charge_items) == 0)
            if not need_add and fee_name:
                nm = str(fee_name).strip()
                need_add = not any(_charge_name_matches(nm, it.get("chargeName") or "") for it in charge_items)
            if final_eid and need_add:
                parents = _fetch_parent_ids(ticket, final_eid)
                payer = None
                for p in parents:
                    rel = str(p.get("relationship") or "").strip()
                    if rel in {"妈妈", "父亲", "爸爸"}:
                        payer = p
                        break
                if not payer and parents:
                    payer = parents[0]
                courses = _fetch_course_ids(ticket)
                course_id = _choose_course_id(courses, rec.get("费用名称"))
                payload = _build_new_charge_payload(ticket, rec, final_eid, payer or {}, course_id)
                ret = _submit_new_charge(ticket, payload)
                cid = ret.get("chargeId")
                if cid:
                    _write_system_change_by_charge(ticket, rec, cid, payload["params"].get("chargeName"), payload)
                else:
                    _mark_entered_after_submit(rec, ret, payload["params"].get("chargeName"))
            elif final_eid and (not need_add):
                start_iso = _to_iso_z(rec.get("收入日期"))
                end_iso = _now_iso_z()
                logs_range = _fetch_charge_logs_internal(ticket, str(final_eid), start_iso, end_iso)
                rec_times_int = _to_int_ex(rec.get("课次"))
                dup_logs = []
                for lg in logs_range:
                    t = str(lg.get("type") or "")
                    if (("续费" in t) or ("缴费" in t)):
                        ti = _to_int_ex(lg.get("times"))
                        if (rec_times_int is not None) and (ti == rec_times_int):
                            dup_logs.append(lg)
                if dup_logs:
                    _write_system_change_from_logs(rec, dup_logs, (fee_name or "费用"))
            elif not final_eid:
                print("[调试] 无法获取 enrollId（费用为空且档案不含ID），暂不查询家长/新增费用")
            return
        if _is_blank(phone):
            print(f"[跳过] 新生缺少手机号，不进行添加: {name}")
            return
        created = _create_student_archive(ticket, rec)
        print(f"[信息] 已提交新生建档: {name}")
        courses = _fetch_course_ids(ticket)
        enroll_id = None
        try:
            enroll_id = created.get("enrollId")
        except Exception:
            enroll_id = None
        if enroll_id:
            parents = _fetch_parent_ids(ticket, enroll_id)
            payer = parents[0] if parents else {}
            course_id = _choose_course_id(courses, rec.get("费用名称"))
            payload = _build_new_charge_payload(ticket, rec, enroll_id, payer, course_id)
            ret = _submit_new_charge(ticket, payload)
            cid = ret.get("chargeId")
            if cid:
                _write_system_change_by_charge(ticket, rec, cid, payload["params"].get("chargeName"), payload)
            else:
                _mark_entered_after_submit(rec, ret, payload["params"].get("chargeName"))
        return
    print(f"[信息] 未识别的新/老生类型: {tp} ({name})")


def main() -> None:
    """程序入口
    流程：
      1) 解析命令行参数（或从 Context 读取姓名）；
      2) 登录获取 ticket；
      3) 若在 WPS 环境：读取“收入管理”数据表并按“新/老生”分支处理；
         否则：若提供姓名仅输出匹配档案，否则输出 ticket。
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
        is_wps = "dbt" in globals() or "dbt" in locals()
        if is_wps:
            dbt_func = globals().get("dbt")
            ctx = _get_ctx()
            ctx_name = _first(ctx.get("name") or ctx.get("姓名") or args.name)
            condition = _build_wps_condition(ctx_name)
            df = dbt_func(field=WPS_READ_FIELDS, sheet_name=FEES_SHEET_NAME, condition=condition)
            records = []
            for _rid, row in df.iterrows():
                records.append({
                    "_rid": _rid,
                    "姓名": _to_plain(row.get("姓名")),
                    "新/老生": _norm_student_type(row.get("新/老生")),
                    "是否录入系统": row.get("是否录入系统"),
                    "电话": _to_plain(row.get("电话")),
                    "费用名称": _to_plain(row.get("费用名称")),
                    "课次": _to_int_ex(row.get("课次")),
                    "原课时": _to_int_ex(row.get("原课时")),
                    "有效期至": _extract_date_str(row.get("有效期至")),
                    "额外优惠": _to_float_ex(row.get("额外优惠")),
                    "课程费用": _to_float_ex(row.get("课程费用")),
                    "支付方式": _to_plain(row.get("支付方式")),
                    "实收金额": _to_float_ex(row.get("实收金额")),
                    "备注": _to_plain(row.get("备注")),
                    "收入日期": _extract_date_str(row.get("收入日期")),
                    "校区": _to_plain(row.get("校区")),
                    "科目": _to_plain(row.get("科目")),
                })
            target_id = _first(ctx.get("id") or ctx.get("_rid"))
            target_name = ctx_name
            if target_id:
                records = [r for r in records if str(r.get("_rid")).strip() == str(target_id).strip()]
            elif target_name:
                nm = str(target_name).strip()
                records = [r for r in records if (r.get("姓名") and str(r.get("姓名")).strip() == nm)]
            _print_wps_read_summary(records, FEES_SHEET_NAME, WPS_READ_FIELDS, condition, target_id, target_name)
            for rec in records:
                if not ctx_name:
                    try:
                        time.sleep(3)
                    except Exception:
                        pass
                try:
                    from datetime import datetime as _dt
                    print(f"[{_dt.now().strftime('%H:%M:%S')}] [调试] 表格数据:", json.dumps(rec, ensure_ascii=False))
                except Exception:
                    from datetime import datetime as _dt
                    print(f"[{_dt.now().strftime('%H:%M:%S')}] [调试] 表格数据: {rec}")
                _process_record(ticket, rec)
            return
        name = args.name or _get_ctx_name()
        if not name:
            if args.json:
                print(json.dumps({"ticket": ticket}, ensure_ascii=False))
            else:
                print(ticket)
            return
        all_archives = fetch_all_enrolls(ticket, DEFAULT_ORG_ID)
        nm = str(name).strip()
        matched = [rec for rec in all_archives if (_name_of(rec) == nm)]
        debug_obj = {"姓名": nm, "匹配数量": len(matched), "档案": (matched[0] if matched else {})}
        print("[调试字典]", json.dumps(debug_obj, ensure_ascii=False, indent=2))
    except Exception as e:
        print(f"登录失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
