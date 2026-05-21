"""
脚本功能概述
--------------
1) 获取雷小锋系统登录 Ticket；查询学员费用与费用变动记录；
2) 兼容两种运行环境：
   - WPS 环境：通过 dbt/update_dbt 与表格“收入管理”联动
   - 命令行环境：通过参数查询并打印结果（或仅输出 ticket）
3) 统一支持 Context['argv'] 传参（WPS 调用习惯），解析规则：
   - 仅解析字典中的键值；不再使用位置参数
   - 支持键：name/姓名/student、start_date/收入日期、times/课次、id/_rid（表格记录ID）
4) 行为约定：
   - 未传参：默认批量读取“收入管理”表格，处理符合条件的多行
   - 传参：
       * 若含“编号”：只处理该编号所在行
       * 否则含“姓名”：只处理该姓名所在行（若表内无该姓名，则仅在线查询不写回）
5) 写回规则（sheet_name="收入管理"）：
   - 生成“系统变动”摘要（按最近变动）；仅当“表格课次”存在于“系统课次列表”时写入“是否录入系统=1”
   - 不匹配时不修改该列
"""

import argparse
import gzip
import json
import os
import time
import sys
import urllib.request
import urllib.error
from datetime import datetime
import math
from pathlib import Path

def _now_str():
    try:
        return datetime.now().strftime("%H:%M:%S")
    except Exception:
        return ""


# 初始化 Context 以支持参数传递适配 (模仿 WPS 环境)
if "Context" not in globals():
    globals()["Context"] = {"argv": None}

# 适配命令行传参到 Context['argv'] (tuple 格式)
# 默认 Context['argv'] 为 None，传入脚本后的参数会转换为 tuple 格式
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    # 过滤掉脚本名称，将后续参数转为 tuple
    globals()["Context"]["argv"] = tuple(sys.argv[1:])


# 配置账号信息
DEFAULT_PHONE = "13133733354"
DEFAULT_PASSWORD_HASH = "38344beb9bbaae7f453df89ac86bd7cd05c7beb0"
DEFAULT_ORG_ID = "1673585971079151616"

WPS_SHEET_NAME = "收入管理"
WPS_READ_FIELDS = [
    "姓名", "收入日期", "是否录入系统", "课次", "费用名称", "新/老生", "备注", "校区",
    "支付方式", "有效期至", "实收金额", "课程费用", "原课时", "科目",
]
WPS_DEFAULT_FILTER_CRITERIA = [
    {"field": "是否录入系统", "op": "Equals", "values": ["0"]},
    {"field": "姓名", "op": "NotEmpty", "values": []},
    {"field": "新/老生", "op": "Intersected", "values": ["新生", "老生"]},
]
WPS_SUMMARY_EDGE_COUNT = 10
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


def request_ticket(phone: str, password_hash: str, timeout: int = 15) -> str:
    """获取登录 Ticket
    参数:
      - phone: 手机号
      - password_hash: 密码哈希
      - timeout: 请求超时时间(秒)
    返回:
      - ticket 字符串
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
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"登录失败或响应格式错误: {body.decode('utf-8')}")


def search_charge_info(ticket: str, search_value: str, org_id: str = DEFAULT_ORG_ID, timeout: int = 15) -> list:
    """参考抓包数据，搜索学员费用信息"""
    url = "https://api.leixiaofeng.net/wcmds/execute"
    payload = [{
        "name": "getChargeInfoList",
        "params": {
            "type": "学员费用",
            "searchValue": search_value,
            "enrollStatus": "在读",
            "validStatus": "有效",
            "orgId": org_id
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
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        
        res_obj = json.loads(body.decode("utf-8"))
        # 获取响应中的列表
        results = res_obj.get("result", [])
        if results and "response" in results[0]:
            resp_data = results[0]["response"]
            # 如果 response 是一个列表，直接返回
            if isinstance(resp_data, list):
                return resp_data
            # 如果包含 chargeInfoList，返回其中的列表
            if isinstance(resp_data, dict) and "chargeInfoList" in resp_data:
                return resp_data["chargeInfoList"]
            # 如果 response 是一个字典且包含 list 键，返回该 list
            if isinstance(resp_data, dict) and "list" in resp_data:
                return resp_data["list"]
            # 如果是一个非空字典，将其作为一个单项列表返回
            if isinstance(resp_data, dict) and resp_data:
                return [resp_data]
        return []
    except Exception as e:
        print(f"搜索 {search_value} 失败: {e}", file=sys.stderr)
        return []


def format_to_iso_date(date_str: str) -> str:
    """将 2026/02/24 格式转换为 ISO 格式 2026-02-24T00:00:00.000Z"""
    if not date_str:
        return "2025-01-01T00:00:00.000Z"
    try:
        # 处理可能的多种分隔符
        clean_date = date_str.replace("/", "-").strip()
        dt = datetime.strptime(clean_date, "%Y-%m-%d")
        return dt.strftime("%Y-%m-%dT00:00:00.000Z")
    except Exception:
        return "2026-01-01T00:00:00.000Z"


def get_charge_logs(ticket: str, enrollId: str, start_date_str: str = None, org_id: str = DEFAULT_ORG_ID, timeout: int = 15) -> list:
    """参考抓包数据，获取费用操作记录"""
    url = "https://api.leixiaofeng.net/wcmds/execute"
    
    # 构造时间范围
    start_date = format_to_iso_date(start_date_str)
    end_date = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    
    payload = [{
        "name": "getChargeLogsInternalDate",
        "params": {
            "startDate": start_date,
            "endDate": end_date,
            "enrollId": enrollId,
            "orgId": org_id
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
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if resp.info().get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
        
        res_obj = json.loads(body.decode("utf-8"))
        results = res_obj.get("result", [])
        if results and "response" in results[0]:
            resp_data = results[0]["response"]
            if isinstance(resp_data, dict) and "chargeLogInfoList" in resp_data:
                return resp_data["chargeLogInfoList"]
        return []
    except Exception as e:
        print(f"获取 enrollId {enrollId} 的费用记录失败: {e}", file=sys.stderr)
        return []


def _parse_income_dt(date_str: str):
    if not date_str:
        return None
    try:
        s = str(date_str).strip().replace(".", "/").replace("-", "/")
        return datetime.strptime(s, "%Y/%m/%d")
    except Exception:
        return None


def _parse_log_dt(date_str: str):
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str, "%Y/%m/%d %H:%M")
    except Exception:
        return None


def _nearest_log_after(start_dt, logs: list, only_modify: bool = False):
    """从费用日志中选择最近的一条
    规则：
      - 若 only_modify=True，仅考虑 type=='修改'
      - 若提供 start_dt：优先选择大于等于 start_dt 的最小时间；否则选择时间差绝对值最近的
      - 若未提供 start_dt：返回首条或首个修改记录
    """
    if not logs:
        return None
    if not start_dt:
        if only_modify:
            for log in logs:
                if log.get("type") == "修改":
                    return log
            return logs[0]
        return logs[0]
    candidates_after = []
    candidates_all = []
    for log in logs:
        if only_modify and log.get("type") != "修改":
            continue
        dt = _parse_log_dt(log.get("createDate", ""))
        if not dt:
            continue
        delta = (dt - start_dt).total_seconds()
        candidates_all.append((abs(delta), log))
        if delta >= 0:
            candidates_after.append((delta, log))
    if candidates_after:
        candidates_after.sort(key=lambda x: x[0])
        return candidates_after[0][1]
    if candidates_all:
        candidates_all.sort(key=lambda x: x[0])
        return candidates_all[0][1]
    return None


def _to_int(val):
    """将各种格式的数值表示转换为 int
    支持:
      - 纯数字/字符串数字: 50 / "50" / "50.0"
      - 单元素容器: [50] / ("50",)
      - 字符串包裹的列表: "[50]" / "['50']"
      - float/NaN 处理: NaN -> None
    解析失败返回 None
    """
    try:
        if val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, float):
            try:
                if math.isnan(val):
                    return None
            except Exception:
                pass
            return int(val)
        if isinstance(val, (list, tuple, set)):
            for it in val:
                ti = _to_int(it)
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


def _to_str(val):
    """将表格读取到的“列表样字符串/单元素列表”提取为纯字符串
    示例:
      - "[课程包A]" -> "课程包A"
      - ["课程包A"] -> "课程包A"
      - "课程包A"   -> "课程包A"
    """
    if val is None:
        return ""
    if isinstance(val, (list, tuple, set)):
        for it in val:
            s = _to_str(it)
            if s:
                return s
        return ""
    s = str(val).strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if "," in inner:
            inner = inner.split(",", 1)[0]
        inner = inner.strip().strip("'").strip('"')
        return inner
    return s

def _norm_match_text(val: object) -> str:
    s = _to_str(val)
    if s.lower() in {"nan", "none", "null"}:
        return ""
    return "".join(s.split()).lower()

def _charge_name_matches(sheet_fee_name: object, system_fee_name: object) -> bool:
    sheet_name = _norm_match_text(sheet_fee_name)
    system_name = _norm_match_text(system_fee_name)
    if not sheet_name or not system_name:
        return False
    return sheet_name in system_name or system_name in sheet_name

def _extract_charge_name_from_memo(memo: object) -> str:
    text = _to_str(memo)
    if not text or "缴费名称：" not in text:
        return ""
    tail = text.split("缴费名称：", 1)[1]
    for sep in (" 有效期至：", " 原价：", " 优惠方式：", " 实缴金额：", "\n"):
        if sep in tail:
            tail = tail.split(sep, 1)[0]
            break
    return tail.strip()

def _fee_candidate_matches(sheet_fee_name: object, item: dict, logs: list) -> bool:
    """逐个费用匹配：有日志时以日志中的缴费名称为准，无日志时才回退到 chargeName。"""
    if _is_blank(sheet_fee_name):
        return True
    logs = list(logs or [])
    if logs:
        for log in logs:
            memo_fee_name = _extract_charge_name_from_memo(log.get("memo"))
            if _charge_name_matches(sheet_fee_name, memo_fee_name):
                return True
        return False
    if _charge_name_matches(sheet_fee_name, item.get("chargeName")):
        return True
    for log in logs:
        memo_fee_name = _extract_charge_name_from_memo(log.get("memo"))
        if _charge_name_matches(sheet_fee_name, memo_fee_name):
            return True
    return False

def _filter_logs_for_sheet_fee(sheet_fee_name: object, item: dict, logs: list) -> list:
    """同一费用下只保留真正匹配表格费用名的日志。"""
    if _is_blank(sheet_fee_name):
        return list(logs or [])
    matched = []
    for log in logs or []:
        memo_fee_name = _extract_charge_name_from_memo(log.get("memo"))
        candidate_name = memo_fee_name or item.get("chargeName")
        if _charge_name_matches(sheet_fee_name, candidate_name):
            matched.append(log)
    return matched

def _resolve_log_title(sheet_fee_name: object, item: dict, log: dict | None) -> str:
    memo_fee_name = _extract_charge_name_from_memo((log or {}).get("memo"))
    if _charge_name_matches(sheet_fee_name, memo_fee_name):
        return memo_fee_name
    charge_name = item.get("chargeName")
    if _charge_name_matches(sheet_fee_name, charge_name):
        return _to_str(charge_name)
    return _to_str(memo_fee_name or charge_name or (log or {}).get("chargeId"))


def _normalize_campus(val: str) -> str:
    s = _to_str(val)
    if not s:
        return ""
    s = s.replace("，", "、")
    token = s.split("、")[0].strip()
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
    return token

def _is_blank(val) -> bool:
    """判空工具：支持 None、空串、'nan'/'none'/'null' 字符串与 NaN"""
    if val is None:
        return True
    if isinstance(val, float):
        try:
            return math.isnan(val)
        except Exception:
            pass
    s = str(val).strip()
    if s == "":
        return True
    if s.lower() in {"nan", "none", "null"}:
        return True
    return False

def _build_wps_condition(ctx_name: object = None) -> dict:
    """构造 WPS dbt 筛选条件，默认筛选项集中在文件顶部常量维护。"""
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

def _print_wps_read_summary(records: list, sheet_name: str, fields: list[str], condition: dict, ctx_args: dict | None = None) -> None:
    """在逐条查询前输出读取来源、筛选条件和学生总数。"""
    ctx_args = ctx_args or {}
    print(f"[汇总] 共{len(records)}个学生")
    print("[学生列表]")
    if records:
        total = len(records)
        if total > WPS_SUMMARY_EDGE_COUNT * 2:
            display_rows = (
                list(enumerate(records[:WPS_SUMMARY_EDGE_COUNT], start=1))
                + [(None, None)]
                + list(enumerate(records[-WPS_SUMMARY_EDGE_COUNT:], start=total - WPS_SUMMARY_EDGE_COUNT + 1))
            )
        else:
            display_rows = list(enumerate(records, start=1))
        for idx, rec in display_rows:
            if idx is None:
                omitted = total - WPS_SUMMARY_EDGE_COUNT * 2
                print(f"... 中间省略 {omitted} 个学生 ...")
                continue
            name = _to_str(rec.get("姓名")) or "<无姓名>"
            subject = _to_str(rec.get("科目")) or "<无科目>"
            times = rec.get("课次")
            times_text = "" if _is_blank(times) else str(times)
            print(f"{idx}. {name} | 科目: {subject} | 课次: {times_text}")
    else:
        print("- 无")
    print(f"[读取目录] {Path.cwd()}")
    print(f"[读取数据表] 读取数据表: {sheet_name}")
    print(f"[读取字段] 读取字段: {', '.join(fields)}")
    if ctx_args:
        print(f"[Context筛选] {json.dumps(ctx_args, ensure_ascii=False)}")
    print("[筛选条件]")
    for line in _format_wps_filter_condition(condition):
        print(line)

def _update_field_preview(val) -> str:
    if _is_blank(val):
        return ""
    s = str(val).replace("\n", "\\n")
    return s[:80]

def _update_dbt_row(upd_func, update_item: dict, name: str = "") -> bool:
    """单行写回：优先 dict 关键字写入，失败时逐字段降级并输出诊断。"""
    rid = update_item.get("_rid") if isinstance(update_item, dict) else None
    if not upd_func or not isinstance(update_item, dict) or _is_blank(rid):
        print(f"[{_now_str()}] [写入跳过] 缺少 update_dbt 或 _rid: {update_item}", file=sys.stderr)
        return False
    fields = [k for k in update_item.keys() if k != "_rid"]
    try:
        upd_func(data=update_item, sheet_name=WPS_SHEET_NAME)
        who = name or update_item.get("姓名") or ""
        print(f"[{_now_str()}] [写入] 已更新 1 行系统变动 ({who})")
        return True
    except Exception as e:
        diag = []
        for k in fields:
            v = update_item.get(k)
            diag.append(f"{k}:len={len(str(v)) if v is not None else 0},preview={_update_field_preview(v)}")
        print(
            f"[{_now_str()}] [写入失败] 单行整体写回失败 rid={rid} name={name} fields={fields} detail={'; '.join(diag)} error={e}",
            file=sys.stderr,
        )
    ok_any = False
    for k in fields:
        one_field = {"_rid": rid, k: update_item.get(k)}
        try:
            upd_func(data=one_field, sheet_name=WPS_SHEET_NAME)
            ok_any = True
            print(f"[{_now_str()}] [写入] 已单独更新 {k} ({name or rid})")
        except Exception as e:
            v = update_item.get(k)
            print(
                f"[{_now_str()}] [写入失败] 单字段写回失败 rid={rid} name={name} field={k} len={len(str(v)) if v is not None else 0} preview={_update_field_preview(v)} error={e}",
                file=sys.stderr,
            )
    return ok_any


def _select_log_by_times_or_nearest(start_dt, logs: list, target_times):
    """按课次优先匹配日志，否则退化为最近日志
    - 若 target_times 可解析为整数：优先匹配 times==target_times 的日志（多条时取距离 start_dt 最近）
    - 否则：调用 _nearest_log_after 选择最近的一条
    """
    # 优先：找到 times 等于目标课次的记录；多条时选择离收入日期最近的一条
    ti = _to_int(target_times)
    if ti is not None:
        equals = []
        for log in logs:
            li = _to_int(log.get("times"))
            if li is None:
                continue
            if li == ti:
                equals.append(log)
        if equals:
            if not start_dt:
                return equals[0]
            # 选择与 start_dt 时间差绝对值最近的
            best, best_delta = None, None
            for log in equals:
                dt = _parse_log_dt(log.get("createDate", ""))
                if not dt:
                    continue
                delta = abs((dt - start_dt).total_seconds())
                if best_delta is None or delta < best_delta:
                    best, best_delta = log, delta
            if best:
                return best
    # 否则：退化为离收入日期最近的一条（不限类型）
    return _nearest_log_after(start_dt, logs, only_modify=False)


def _get_context_args():
    """解析 Context['argv'] 入参（仅键值，不解析位置参数）
    返回:
      {
        "name": 姓名或 None,
        "start_date": 开始日期或 None,
        "times": 课次或 None,
        "id": 表格记录ID(_rid)或 None
      }
    说明:
      - 支持 dict/tuple/list，但仅提取其中的 dict
      - 支持键：name/姓名/student、start_date/收入日期、times/课次、id/_rid
    """
    try:
        ctx = globals().get("Context")
        if not isinstance(ctx, dict):
            return {}
        argv = ctx.get("argv")
        if argv is None:
            return {}
        data = {}
        if isinstance(argv, dict):
            data = argv
        elif isinstance(argv, (tuple, list)):
            if len(argv) > 0 and isinstance(argv[0], dict):
                data = argv[0]
            else:
                # 尝试在元组中寻找字典
                for it in argv:
                    if isinstance(it, dict):
                        data = it
                        break
        
        if not isinstance(data, dict):
            return {}
        def _first(v):
            if isinstance(v, (list, tuple)) and v:
                return v[0]
            return v
        name = _first(data.get("name") or data.get("学生姓名") or data.get("姓名") or data.get("student"))
        start_date = _first(data.get("start_date") or data.get("收入日期"))
        times = _first(data.get("times") or data.get("课次"))
        rid = _first(data.get("id") or data.get("_rid"))
        return {"name": name, "start_date": start_date, "times": times, "id": rid}
    except Exception:
        return {}


def main() -> None:
    """程序入口
    步骤:
      1) 解析命令行参数并获取 Ticket
      2) 判断运行环境:
         - WPS: 读取“收入管理”表格 -> (id|姓名)过滤 -> 查询系统 -> 计算系统课次列表 -> 条件写回
         - 非 WPS: 从 Context/命令行读取姓名 -> 查询并打印
    """
    parser = argparse.ArgumentParser(description="获取雷小锋登录 Ticket 并搜索费用信息")
    parser.add_argument("--phone", help="手机号")
    parser.add_argument("--password-hash", help="密码哈希值")
    parser.add_argument("--search", help="搜索学员姓名")
    parser.add_argument("--start-date", help="开始日期(收入日期)，格式 YYYY/MM/DD", dest="start_date")
    parser.add_argument("--times", type=int, help="目标课次，用于优先匹配对应次数的变动")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    # 使用 parse_known_args 以允许 Context['argv'] 兼容位置参数
    args, unknown = parser.parse_known_args()

    # 优先使用命令行参数，其次环境变量，最后默认值
    phone = args.phone if (args.phone and args.phone.isdigit()) else (os.getenv("LX_PHONE") or DEFAULT_PHONE)
    pwd_hash = args.password_hash or os.getenv("LX_PASSWORD_HASH") or DEFAULT_PASSWORD_HASH

    if not phone or not pwd_hash:
        print(
            "错误: 缺少手机号或密码哈希。\n"
            "用法: python get_ticket.py --phone <手机号> --password-hash <哈希>\n"
            "或者设置环境变量 LX_PHONE 和 LX_PASSWORD_HASH",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        ticket = request_ticket(phone, pwd_hash)
        
        # 检查是否在 WPS 环境（存在 dbt 函数）
        is_wps = "dbt" in globals() or "dbt" in locals()
        
        if is_wps:
            try:
                # 尝试从“收入管理”数据表读取姓名、收入日期、是否录入系统、课次列
                dbt_func = globals().get("dbt")
                ctx_args = _get_context_args()
                ctx_name = ctx_args.get("name")
                condition = _build_wps_condition(ctx_name)
                df = dbt_func(
                    field=WPS_READ_FIELDS,
                    sheet_name=WPS_SHEET_NAME,
                    condition=condition,
                )
                records = []
                for _rid, row in df.iterrows():
                    records.append({
                        "_rid": _rid,
                        "姓名": row.get("姓名"),
                        "收入日期": row.get("收入日期"),
                        "是否录入系统": row.get("是否录入系统"),
                        "课次": row.get("课次"),
                        "费用名称": _to_str(row.get("费用名称")),
                        "新/老生": _to_str(row.get("新/老生")),
                        "备注": _to_str(row.get("备注")),
                        "校区": _to_str(row.get("校区")),
                        "支付方式": _to_str(row.get("支付方式")),
                        "有效期至": _to_str(row.get("有效期至")),
                        "实收金额": row.get("实收金额"),
                        "课程费用": row.get("课程费用"),
                        "原课时": row.get("原课时"),
                        "科目": _to_str(row.get("科目")),
                    })
                
                # 若 Context['argv'] 指定了姓名/日期/课次，则按姓名过滤并覆盖字段
                ctx_args = ctx_args or _get_context_args()
                print(f"[{_now_str()}] [调试] Context['argv']: {ctx_args}")
                ctx_rid = ctx_args.get("id")
                print(f"[调试] Context['argv'] 记录ID: {ctx_rid}")
                ctx_name = ctx_args.get("name")
                ctx_start = ctx_args.get("start_date")
                ctx_times = ctx_args.get("times")
                # 若传入记录ID优先按 _rid 筛选，只保留该行；并可覆盖日期/课次
                if ctx_rid:
                    filtered = []
                    for rec in records:
                        rid_val = rec.get("_rid")
                        if not _is_blank(rid_val) and str(rid_val).strip() == str(ctx_rid).strip():
                            if not _is_blank(ctx_start):
                                rec["收入日期"] = ctx_start
                            if not _is_blank(ctx_times):
                                rec["课次"] = ctx_times
                            filtered.append(rec)
                    records = filtered
                    print(f"[{_now_str()}] [调试] 使用 Context['argv'] 按记录ID筛选: id={ctx_rid}, 覆盖日期={ctx_start}, 覆盖课次={ctx_times}")
                    if not records:
                        print(f"[{_now_str()}] [调试] 未在表格中找到记录ID: {ctx_rid}")
                        return
                # 若未传入记录ID，仅传入姓名则按姓名筛选；表内未找到时只做在线查询不写回
                if not ctx_rid and ctx_name:
                    filtered = []
                    for rec in records:
                        n = rec.get("姓名")
                        if not _is_blank(n) and str(n).strip() == str(ctx_name).strip():
                            if not _is_blank(ctx_start):
                                rec["收入日期"] = ctx_start
                            if not _is_blank(ctx_times):
                                rec["课次"] = ctx_times
                            filtered.append(rec)
                    records = filtered
                    print(f"[{_now_str()}] [调试] 使用 Context['argv'] 覆盖: 姓名={ctx_name}, 收入日期={ctx_start}, 课次={ctx_times}")
                    if not records:
                        print(f"[{_now_str()}] [调试] 未在表格中找到姓名: {ctx_name}，仅执行查询不更新表格")
                        search_res = search_charge_info(ticket, str(ctx_name))
                        if args.json:
                            print(json.dumps(search_res, ensure_ascii=False, indent=2))
                        else:
                            if not search_res:
                                print(f"没有找到关于 '{ctx_name}' 的搜索结果。")
                            seen_pairs = set()
                            logs_cache = {}
                            for item in search_res:
                                if isinstance(item, dict):
                                    enrollId = item.get('enrollId')
                                    chargeId = item.get("chargeId")
                                    chargeName = item.get("chargeName")
                                    print(f"找到 enrollId: {enrollId}")
                                    
                                    if enrollId:
                                        key_pair = (enrollId, chargeId)
                                        if key_pair in seen_pairs:
                                            continue
                                        seen_pairs.add(key_pair)
                                        if enrollId not in logs_cache:
                                            logs_cache[enrollId] = get_charge_logs(ticket, enrollId, start_date_str=ctx_start)
                                        logs_all = logs_cache[enrollId]
                                        logs = [log for log in logs_all if (not chargeId) or log.get("chargeId") == chargeId]
                                        print(f"[{_now_str()}] --- 费用操作记录 ({ctx_name}) 费用: {chargeName or chargeId} ---")
                                        if not logs:
                                            print("  没有找到费用记录。")
                                        for log in logs:
                                            date = log.get("createDate")
                                            l_type = log.get("type")
                                            amount = log.get("amount")
                                            times_v = log.get("times")
                                            memo = (log.get("memo") or "")[:50]
                                            segs = []
                                            if not _is_blank(date):
                                                segs.append(f"[{date}]")
                                            if not _is_blank(l_type):
                                                segs.append(f"类型:{l_type}")
                                            if not _is_blank(amount):
                                                segs.append(f"金额:{amount}")
                                            if not _is_blank(times_v):
                                                segs.append(f"课次:{times_v}")
                                            msg = " ".join(segs) if segs else "记录"
                                            tail = f" 备注:{memo}" if not _is_blank(memo) else ""
                                            print(f"[{_now_str()}]   {msg}{tail}")
                                else:
                                    print(f"收到非字典格式数据: {item}")
                        return
                
                _print_wps_read_summary(records, WPS_SHEET_NAME, WPS_READ_FIELDS, condition, ctx_args)
                print(f"[{_now_str()}] [调试] 数据表内容:\n{df}")
                print(f"[{_now_str()}] 找到 {len(records)} 条待处理记录...")
                all_results = []
                experience_notes = {}
                reason_by_rid = {}
                status_by_rid = {}  # {rid: {"name": 姓名, "recorded": bool, "reason": str}}
                name_by_rid_map = {rec.get("_rid"): rec.get("姓名") for rec in records}
                for rec in records:
                    if not ctx_name:
                        try:
                            time.sleep(3)
                        except Exception:
                            pass
                    name = rec.get("姓名")
                    income_date = rec.get("收入日期")
                    rid = rec.get("_rid")
                    entered_flag = rec.get("是否录入系统")
                    target_times = rec.get("课次")
                    sheet_charge_name = rec.get("费用名称")
                    sheet_fee_name = _to_str(sheet_charge_name)
                    student_type = str(rec.get("新/老生") or "").strip()
                    if student_type == "体验":
                        print(f"[跳过] {name} 行：新/老生=体验，不进行搜索")
                        experience_notes[rid] = "体验生不录系统"
                        continue
                    if not (str(entered_flag).strip() == "0" or entered_flag == 0):
                        print(f"[跳过] {name} 行：是否录入系统={entered_flag}")
                        continue
                    if _is_blank(name):
                        print(f"[跳过] 行{rid}: 姓名为空值")
                        continue
                    if _is_blank(income_date) and _is_blank(target_times):
                        print(f"[跳过] {name} 行：收入日期与课次均为空值")
                        continue
                    
                    if not name: continue
                    
                    print(f"\n[{_now_str()}] [调试] 正在处理: {name} (收入日期: {income_date})")
                
                    search_res = search_charge_info(ticket, str(name))
                    if not search_res:
                        print(f"[{_now_str()}]   [调试] 未找到学员信息")
                        reason_by_rid[rid] = "未找到学员信息"
                        continue
                        
                    seen_pairs = set()
                    logs_cache = {}
                    found_any_change = False
                    had_any_enroll = False
                    had_any_logs = False
                    had_any_filtered_logs = False
                    for item in search_res:
                        enrollId = item.get("enrollId")
                        chargeId = item.get("chargeId")
                        chargeName = item.get("chargeName")
                        # 若表格提供了“费用名称”，仅保留系统费用名称包含该值的记录
                        # 费用名称匹配逻辑已停用，改为在日志层按 type 进行筛选（续费/缴费）
                        if not enrollId: 
                            print(f"  [调试] 找到学员但无 enrollId: {item}")
                            continue
                        key_pair = (enrollId, chargeId)
                        if key_pair in seen_pairs:
                            continue
                        seen_pairs.add(key_pair)
                        
                        print(f"  [调试] 找到 enrollId: {enrollId} 费用: {chargeName or chargeId}")
                        had_any_enroll = True
                        
                        if enrollId not in logs_cache:
                            logs_cache[enrollId] = get_charge_logs(ticket, enrollId, start_date_str=str(income_date) if income_date else None)
                        charge_logs_all = logs_cache[enrollId]
                        charge_logs = [log for log in charge_logs_all if (not chargeId) or log.get("chargeId") == chargeId]
                        all_logs = charge_logs
                        filtered_logs = []
                        for lg in all_logs:
                            t = str(lg.get("type") or "")
                            if ("续费" in t) or ("缴费" in t):
                                filtered_logs.append(lg)
                        matched_filtered_logs = _filter_logs_for_sheet_fee(sheet_fee_name, item, filtered_logs)
                        if not _fee_candidate_matches(sheet_fee_name, item, filtered_logs):
                            print(f"  [调试] 跳过费用候选: 表格费用={sheet_fee_name} 系统费用={chargeName or chargeId}，名称不匹配")
                            continue
                        if all_logs:
                            had_any_logs = True
                        if matched_filtered_logs:
                            had_any_filtered_logs = True
                        
                        if all_logs:
                            print(f"[{_now_str()}]   [调试] 找到 {len(all_logs)} 条费用记录(全部):")
                            for log in all_logs:
                                date = log.get('createDate')
                                l_type = log.get('type')
                                amount = log.get('amount')
                                times_v = log.get('times')
                                memo = (log.get('memo') or "")[:60]
                                segs = []
                                if not _is_blank(date):
                                    segs.append(f"[{date}]")
                                if not _is_blank(l_type):
                                    segs.append(f"{l_type}")
                                if not _is_blank(amount):
                                    segs.append(f"{amount}元")
                                if not _is_blank(times_v):
                                    segs.append(f"课次:{times_v}")
                                msg = " ".join(segs) if segs else "记录"
                                tail = f" | {memo}" if memo else ""
                                print(f"[{_now_str()}]     - {msg}{tail}")
                        else:
                            print(f"[{_now_str()}]   [调试] 该时间段后无费用记录")
                        if matched_filtered_logs:
                            print(f"[{_now_str()}]   [调试] 已筛选费用记录(按 type 包含'续费'或'缴费'且费用名匹配): {len(matched_filtered_logs)} 条")
                            for log in matched_filtered_logs:
                                date = log.get('createDate')
                                l_type = log.get('type')
                                amount = log.get('amount')
                                times_v = log.get('times')
                                memo = (log.get('memo') or "")[:60]
                                segs = []
                                if not _is_blank(date):
                                    segs.append(f"[{date}]")
                                if not _is_blank(l_type):
                                    segs.append(f"{l_type}")
                                if not _is_blank(amount):
                                    segs.append(f"{amount}元")
                                if not _is_blank(times_v):
                                    segs.append(f"课次:{times_v}")
                                msg = " ".join(segs) if segs else "记录"
                                tail = f" | {memo}" if memo else ""
                                print(f"[{_now_str()}]     - {msg}{tail}")
                            
                        lesson_info = {
                            "totalTimes": item.get("totalTimes"),
                            "remainNum": item.get("remainNum"),
                            "finishedTimes": item.get("finishedTimes"),
                            "giveTimes": item.get("giveTimes")
                        }
                        income_dt = _parse_income_dt(income_date) if income_date else None
                        nearest_log = _select_log_by_times_or_nearest(income_dt, matched_filtered_logs, target_times)
                        nearest_dict = None
                        if nearest_log:
                            nearest_dict = {
                                "createDate": nearest_log.get("createDate"),
                                "type": nearest_log.get("type"),
                                "amount": nearest_log.get("amount"),
                                "times": nearest_log.get("times"),
                                "memo": nearest_log.get("memo"),
                                "chargeId": chargeId
                            }
                            # 组装系统课次列表与表格课次的调试信息
                            sys_times_list = sorted({ti for ti in (_to_int(lg.get("times")) for lg in charge_logs) if ti is not None})
                            rec_times_int = _to_int(target_times)
                            found_any_change = True
                            # print(f"[{_now_str()}] [调试字典] " + json.dumps({
                            #     "姓名": name,
                            #     "收入日期": income_date,
                            #     "enrollId": enrollId,
                            #     "费用名称": chargeName,
                            #     "课时统计": lesson_info,
                            #     "最近变动": nearest_dict,
                            #     "系统课次列表": sys_times_list,
                            #     "表格课次": rec_times_int
                            # }, ensure_ascii=False, indent=2))
                        else:
                            print(f"[{_now_str()}]   [调试] 未找到最近变动记录")
                        
                        # 即时写回当前行，避免内存累积
                        upd_func = globals().get("update_dbt")
                        if upd_func:
                            # 系统课次集合
                            sys_times_set = set()
                            for lg in (matched_filtered_logs or []):
                                ti = _to_int(lg.get("times"))
                                if ti is not None:
                                    sys_times_set.add(ti)
                            update_item = {"_rid": rid}
                            rec_times_int = _to_int(target_times)
                            rec_flag = False
                            rec_reason = None
                            if nearest_dict:
                                title = _resolve_log_title(sheet_fee_name, item, nearest_log).strip()
                                if title:
                                    d = nearest_dict.get("createDate")
                                    t = nearest_dict.get("type")
                                    a = nearest_dict.get("amount")
                                    times_v = nearest_dict.get("times")
                                    memo = (nearest_dict.get("memo") or "").strip().replace("\n", " ")
                                    lines = []
                                    lines.append(f"- {title}")
                                    sys_origin = item.get("originAmount")
                                    sys_derate = item.get("derateAmount")
                                    sys_after = item.get("afterDiscountAmount")
                                    sys_real = item.get("realChargeAmount")
                                    amt_parts = []
                                    if not _is_blank(sys_origin):
                                        amt_parts.append(f"原价:{sys_origin}")
                                    if not _is_blank(sys_derate):
                                        amt_parts.append(f"减免:{sys_derate}")
                                    if not _is_blank(sys_after):
                                        amt_parts.append(f"折后:{sys_after}")
                                    if not _is_blank(sys_real):
                                        amt_parts.append(f"实收:{sys_real}")
                                    if amt_parts:
                                        lines.append("  - 金额: " + "，".join(amt_parts))
                                    sys_total = item.get("totalTimes")
                                    sys_give = item.get("giveTimes")
                                    sys_remain = item.get("remainNum")
                                    sys_finished = item.get("finishedTimes")
                                    ks_parts = []
                                    if not _is_blank(sys_total):
                                        ks_parts.append(f"总:{sys_total}")
                                    if not _is_blank(sys_give):
                                        ks_parts.append(f"赠送:{sys_give}")
                                    if not _is_blank(sys_remain):
                                        ks_parts.append(f"剩余:{sys_remain}")
                                    if not _is_blank(sys_finished):
                                        ks_parts.append(f"已用:{sys_finished}")
                                    if ks_parts:
                                        lines.append("  - 课时: " + "，".join(ks_parts))
                                    segs = []
                                    if not _is_blank(d):
                                        segs.append(f"[{d}]")
                                    if not _is_blank(t):
                                        segs.append(t)
                                    if not _is_blank(a):
                                        segs.append(f"{a}")
                                    if not _is_blank(times_v):
                                        segs.append(f"(课次:{times_v})")
                                    recent_line = "  - 最近: " + (" ".join(segs) if segs else "")
                                    lines.append(recent_line)
                                    if not _is_blank(memo):
                                        lines.append(f"  - 摘要: {memo[:200]}")
                                    update_item["系统变动"] = "\n".join(lines)
                                    # 是否录入系统置1：课次命中且费用名称匹配
                                    sheet_charge_name_norm = (_to_str(sheet_charge_name or "").strip().lower())
                                    title_norm = (title or "").strip().lower()
                                    name_match = (not sheet_charge_name_norm) or (sheet_charge_name_norm in title_norm) or (title_norm in sheet_charge_name_norm)
                                    if name_match and rec_times_int is not None and rec_times_int in sys_times_set:
                                        update_item["是否录入系统"] = 1
                                        rec_flag = True
                                        rec_reason = "课次与名称匹配"
                                    else:
                                        rec_flag = False
                                        rec_reason = "未命中系统课次或名称不匹配"
                            else:
                                # 写入原因
                                reason_msg = "未找到最近变动记录"
                                update_item["系统变动"] = f"- 未找到系统变动\n  - 原因: {reason_msg}"
                                rec_flag = False
                                rec_reason = "未找到最近变动记录"
                            if len(update_item.keys()) > 1:
                                try:
                                    time.sleep(0.3)
                                except Exception:
                                    pass
                                try:
                                    write_ok = _update_dbt_row(upd_func, update_item, name or "")
                                    if not write_ok:
                                        continue
                                    status_by_rid[rid] = {"name": name or "", "recorded": rec_flag, "reason": rec_reason or ""}
                                except Exception as e:
                                    print(f"[{_now_str()}] [写入失败] {e}", file=sys.stderr)
                            else:
                                print(f"[{_now_str()}] [信息] 无需更新: {name} (RID:{rid})")
                        try:
                            time.sleep(0.3)
                        except Exception:
                            pass
                    # 若该行没有任何可写入的变动，记录原因
                    if rid not in reason_by_rid and not found_any_change:
                        if not had_any_enroll:
                            reason_by_rid[rid] = "未找到学员信息"
                        elif not had_any_logs:
                            reason_by_rid[rid] = "该时间段后无费用记录"
                        elif not had_any_filtered_logs:
                            reason_by_rid[rid] = "无续费/缴费类费用记录"
                        else:
                            reason_by_rid[rid] = "未找到最近变动记录"
                # 将未写入状态但有原因的行加入汇总
                for rid, msg in reason_by_rid.items():
                    if rid not in status_by_rid:
                        nm = name_by_rid_map.get(rid) or ""
                        status_by_rid[rid] = {"name": nm, "recorded": False, "reason": msg}
                # 打印“已录入系统”汇总表（单一处输出）
                if status_by_rid:
                    # 聚合到姓名维度，保留第一个原因
                    recorded_map = {}
                    unrecorded_map = {}
                    for v in status_by_rid.values():
                        nm = (v.get("name") or "").strip()
                        if not nm:
                            continue
                        if v.get("recorded"):
                            if nm not in recorded_map:
                                recorded_map[nm] = v.get("reason") or "课次匹配"
                        else:
                            if nm not in unrecorded_map:
                                unrecorded_map[nm] = v.get("reason") or "未命中系统课次"
                    print(f"\n[{_now_str()}] [已录入系统] 汇总")
                    print("姓名 | 状态 | 原因")
                    for nm, rs in recorded_map.items():
                        print(f"{nm} | 已录入 | {rs}")
                    for nm, rs in unrecorded_map.items():
                        print(f"{nm} | 未录入 | {rs}")
                
                if args.json:
                    # 转换 datetime 对象以支持 JSON 序列化
                    def json_default(obj):
                        if isinstance(obj, datetime):
                            return obj.strftime('%Y-%m-%d %H:%M:%S')
                        return str(obj)
                    print(json.dumps(all_results, ensure_ascii=False, indent=2, default=json_default))
                else:
                    for res in all_results:
                        log_count = len(res.get('费用记录', []))
                        print(f"姓名: {res['姓名']} (日期: {res['收入日期']}), enrollId: {res['enrollId']}, 课时: {res['课时详情']}, 费用记录: {log_count}条")
                upd_func = globals().get("update_dbt")
                if upd_func:
                    name_by_rid = {rec.get("_rid"): rec.get("姓名") for rec in records}
                    by_rid = {}
                    times_by_rid = {}
                    for res in all_results:
                        rid = res.get("_rid")
                        if rid is None:
                            continue
                        # 收集系统课次列表（来自全部费用记录）——用于与“表格课次”匹配
                        sys_times = times_by_rid.setdefault(rid, set())
                        for lg in (res.get("费用记录") or []):
                            ti = _to_int(lg.get("times"))
                            if ti is not None:
                                sys_times.add(ti)
                        # 组装“系统变动”摘要（若存在最近变动）
                        nd = res.get("最近变动") or {}
                        if nd:
                            vlist = by_rid.setdefault(rid, [])
                            title_raw = res.get("费用名称") or nd.get("chargeId")
                            if _is_blank(title_raw):
                                continue
                            title = str(title_raw).strip()
                            line1 = f"- {title}"
                            d = nd.get("createDate")
                            t = nd.get("type")
                            a = nd.get("amount")
                            memo = (nd.get("memo") or "").strip().replace("\n", " ")
                            times_v = nd.get("times")
                            parts = []
                            if not _is_blank(d):
                                parts.append(f"[{d}]")
                            if not _is_blank(t):
                                parts.append(t)
                            if not _is_blank(a):
                                parts.append(f"{a}")
                            if not _is_blank(times_v):
                                parts.append(f"(课次:{times_v})")
                            recent_line = "  - 最近: " + (" ".join(parts) if parts else "")
                            det_lines = [recent_line] if parts else []
                            if not _is_blank(memo):
                                det_lines.append(f"  - 摘要: {memo[:120]}")
                            if det_lines:
                                vlist.append("\n".join([line1] + det_lines))
                    # 根据规则生成待写回 updates：
                    # - 若存在最近变动则写入“系统变动”文本
                    # - 仅当 表格课次 ∈ 系统课次列表 才写入 “是否录入系统 = 1”
                    updates = []
                    for rec in records:
                        rid = rec.get("_rid")
                        parts = by_rid.get(rid, [])
                        # 系统课次集合与表格课次
                        sys_times_sorted = sorted(times_by_rid.get(rid, set()))
                        rec_times_int = _to_int(rec.get("课次"))
                        # 准备更新字典：若有系统变动，写入“系统变动”字段；是否录入按匹配决定
                        update_item = {"_rid": rid}
                        exp_msg = experience_notes.get(rid)
                        if exp_msg:
                            update_item["系统变动"] = exp_msg
                        elif parts:
                            md = "\n\n".join(parts)  # 费用块之间空一行
                            update_item["系统变动"] = md
                        else:
                            # 没有系统变动时写入原因（若有）
                            reason_msg = reason_by_rid.get(rid)
                            if reason_msg:
                                update_item["系统变动"] = f"- 未找到系统变动\n  - 原因: {reason_msg}"
                        # 仅当系统中存在与表格相同课次且费用名称匹配时才设置“是否录入系统”为1
                        sheet_charge_name_norm = (_to_str(rec.get("费用名称") or "").strip().lower())
                        joined_md = "\n".join(parts).lower() if parts else ""
                        name_match_batch = (not sheet_charge_name_norm) or (sheet_charge_name_norm in joined_md)
                        if not experience_notes.get(rid) and name_match_batch and rec_times_int is not None and rec_times_int in sys_times_sorted:
                            update_item["是否录入系统"] = 1
                        # 仅当确有需要更新的字段时才推送
                        if len(update_item.keys()) > 1:
                            updates.append(update_item)
                        else:
                            print(f"[信息] 无需更新: {rec.get('姓名')} (RID:{rid})")
                    if not updates:
                        print("[写入] 本次无匹配费用，未更新任何行")
                    else:
                        try:
                            #print(updates)
                            upd_func(updates, sheet_name=WPS_SHEET_NAME)
                            print(f"[写入] 已更新 {len(updates)} 行系统变动")
                            # 批量分支不再重复输出“已录入系统”汇总，避免重复
                        except Exception as e:
                            print(f"[写入失败] {e}", file=sys.stderr)
            except Exception as e:
                print(f"WPS 数据表操作失败: {e}", file=sys.stderr)
        else:
            # 非 WPS 环境，优先从 Context['argv'] 获取，其次是命令行参数
            ctx_args = _get_context_args()
            print(f"[调试] Context['argv']: {ctx_args}")
            search_name = ctx_args.get("name") or args.search or (args.phone if (args.phone and not args.phone.isdigit()) else None)
            cli_income_date = ctx_args.get("start_date") or args.start_date
            cli_times = ctx_args.get("times") or args.times
            
            if not search_name:
                if args.json:
                    print(json.dumps({"ticket": ticket}, ensure_ascii=False))
                else:
                    print(ticket) # 默认只输出 ticket
                return

            search_res = search_charge_info(ticket, search_name)
            if args.json:
                print(json.dumps(search_res, ensure_ascii=False, indent=2))
            else:
                if not search_res:
                    print(f"没有找到关于 '{search_name}' 的搜索结果。")
                seen_pairs = set()
                logs_cache = {}
                for item in search_res:
                    if isinstance(item, dict):
                        enrollId = item.get('enrollId')
                        chargeId = item.get("chargeId")
                        chargeName = item.get("chargeName")
                        print(f"找到 enrollId: {enrollId}")
                        
                        if enrollId:
                            key_pair = (enrollId, chargeId)
                            if key_pair in seen_pairs:
                                continue
                            seen_pairs.add(key_pair)
                            if enrollId not in logs_cache:
                                logs_cache[enrollId] = get_charge_logs(ticket, enrollId, start_date_str=cli_income_date)
                            logs_all = logs_cache[enrollId]
                            logs = [log for log in logs_all if (not chargeId) or log.get("chargeId") == chargeId]
                            all_logs = logs
                            filtered_logs = []
                            for lg in all_logs:
                                t = str(lg.get("type") or "")
                                if ("续费" in t) or ("缴费" in t):
                                    filtered_logs.append(lg)
                            print(f"--- 费用操作记录 ({search_name}) 费用: {chargeName or chargeId} ---")
                            if not all_logs:
                                print("  没有找到费用记录。")
                            for log in all_logs:
                                date = log.get("createDate")
                                l_type = log.get("type")
                                amount = log.get("amount")
                                times_v = log.get("times")
                                memo = (log.get("memo") or "")[:50]
                                segs = []
                                if not _is_blank(date):
                                    segs.append(f"[{date}]")
                                if not _is_blank(l_type):
                                    segs.append(f"类型:{l_type}")
                                if not _is_blank(amount):
                                    segs.append(f"金额:{amount}")
                                if not _is_blank(times_v):
                                    segs.append(f"课次:{times_v}")
                                msg = " ".join(segs) if segs else "记录"
                                tail = f" 备注:{memo}" if not _is_blank(memo) else ""
                                print(f"  {msg}{tail}")
                            if filtered_logs:
                                print(f"--- 已筛选费用记录 (type 包含'续费'或'缴费'): {len(filtered_logs)} 条 ---")
                                for log in filtered_logs:
                                    date = log.get("createDate")
                                    l_type = log.get("type")
                                    amount = log.get("amount")
                                    times_v = log.get("times")
                                    memo = (log.get("memo") or "")[:50]
                                    segs = []
                                    if not _is_blank(date):
                                        segs.append(f"[{date}]")
                                    if not _is_blank(l_type):
                                        segs.append(f"类型:{l_type}")
                                    if not _is_blank(amount):
                                        segs.append(f"金额:{amount}")
                                    if not _is_blank(times_v):
                                        segs.append(f"课次:{times_v}")
                                    msg = " ".join(segs) if segs else "记录"
                                    tail = f" 备注:{memo}" if not _is_blank(memo) else ""
                                    print(f"  {msg}{tail}")
                            
                            # 调试输出：课时统计 + 最近变动字典
                            lesson_info = {
                                "totalTimes": item.get("totalTimes"),
                                "remainNum": item.get("remainNum"),
                                "finishedTimes": item.get("finishedTimes"),
                                "giveTimes": item.get("giveTimes")
                            }
                            income_dt = _parse_income_dt(cli_income_date) if cli_income_date else None
                            nearest_log = _select_log_by_times_or_nearest(income_dt, filtered_logs, cli_times)
                            nearest_dict = None
                            if nearest_log:
                                nearest_dict = {
                                    "createDate": nearest_log.get("createDate"),
                                    "type": nearest_log.get("type"),
                                    "amount": nearest_log.get("amount"),
                                    "times": nearest_log.get("times"),
                                    "memo": nearest_log.get("memo"),
                                    "chargeId": chargeId
                                }
                                sys_times_list = sorted({ti for ti in (_to_int(lg.get("times")) for lg in logs) if ti is not None})
                                cli_times_int = _to_int(cli_times)
                                print("[调试字典]", json.dumps({
                                    "姓名": search_name,
                                    "收入日期": cli_income_date,
                                    "enrollId": enrollId,
                                    "费用名称": chargeName,
                                    "课时统计": lesson_info,
                                    "最近变动": nearest_dict,
                                    "系统课次列表": sys_times_list,
                                    "表格课次": cli_times_int
                                }, ensure_ascii=False, indent=2))
                            else:
                                print("  [调试] 未找到最近变动记录")
                        else:
                            print(f"信息: {item}")
                    else:
                        print(f"收到非字典格式数据: {item}")
                    
    except Exception as e:
        print(f"执行出错: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
