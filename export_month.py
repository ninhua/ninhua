import sys
import re
from datetime import datetime, date, timedelta

try:
    import pandas as pd
except Exception:
    pd = None

if "Context" not in globals():
    globals()["Context"] = {"argv": None}
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    globals()["Context"]["argv"] = tuple(sys.argv[1:])

BOOK_URL = "https://www.kdocs.cn/l/chMkqKXQSlDo"
SHEET_NAME_PREFIX = "导出"
SOURCE_SHEET = "收入管理"

# 可修改的默认导出月份（格式：YYYY-MM 或 YYYY/MM）。为空则默认当月
DEFAULT_MONTH = "2026-03"

EXPORT_FIELDS = [
    "姓名",
    "收入日期",
    "新/老生",
    "电话",
    "科目",
    "实收金额",
    "欠尾款",
    "课次",
    "支付方式",
    "提成归属",
    "校区",
    "有效期至",
    "备注",
    "有效期",
    "是否录入系统",
]

SUBJECT_MAP = {
    "WE": "英语",
    "WF": "书法",
    "WJ": "口才",
    "WI": "美术",
    "WG": "写作",
    "WH": "数学",
    "eG": "故事会",
}

OWNER_MAP = {
    "Bl": "周笑",
    "Bm": "卢园",
    "B1": "甜甜",
    "B2": "芳芳",
    "B7": "小熊",
    "GT": "龚梦姿",
    "GV": "金金",
    "GX": "刘璇",
    "GY": "糖糖",
    "GZ": "小胡",
    "Gb": "真真",
    "Gc": "一一",
    "Gd": "小张",
    "Ge": "周明英",
    "Gf": "王林琳",
    "I6": "小鱼",
    "Ju": "陈蓉",
    "MH": "书法陈老师",
    "MM": "栗子",
    "NA": "英语邹老师",
    "YD": "数学吴老师",
}

CAMPUS_MAP = {
    "Bj": "缤果备用金",
    "CK": "澳尔美备用金",
    "OK": "悦书吧备用金",
    "OM": "金溪备用金",
    "ON": "金溪",
    "Ol": "缤果",
    "Om": "澳尔美",
    "On": "悦书吧",
}


def _first(v):
    if isinstance(v, (list, tuple)) and v:
        return v[0]
    return v


def _get_ctx():
    argv = globals().get("Context", {}).get("argv")
    if isinstance(argv, dict):
        return argv
    if isinstance(argv, (list, tuple)) and argv and isinstance(argv[0], dict):
        return argv[0]
    return {}


def _parse_month(s: str):
    if not s:
        today = date.today()
        return today.year, today.month
    s = str(s).strip()
    m = re.match(r"^(\d{4})[-/]?(\d{1,2})$", s)
    if m:
        y = int(m.group(1))
        mo = int(m.group(2))
        return y, mo
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/]\d{1,2}$", s)
    if m:
        y = int(m.group(1))
        mo = int(m.group(2))
        return y, mo
    today = date.today()
    return today.year, today.month


def _month_range(y: int, m: int):
    start = date(y, m, 1)
    if m == 12:
        end = date(y + 1, 1, 1)
    else:
        end = date(y, m + 1, 1)
    return start, end


def _extract_date_str(v):
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y/%m/%d")
    s = str(v).strip()
    if not s:
        return None
    s = s.replace("-", "/")
    m = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).strftime("%Y/%m/%d")
        except Exception:
            return None
    return None


def _to_dt(s):
    try:
        return datetime.strptime(s, "%Y/%m/%d").date()
    except Exception:
        return None

def _is_blank(v):
    if v is None:
        return True
    try:
        import math as _m
        if isinstance(v, float) and _m.isnan(v):
            return True
    except Exception:
        pass
    return str(v).strip() == ""


def _norm_item(x):
    if isinstance(x, dict):
        # 优先返回可读文本，其次返回代码
        for k in ("text", "name", "label", "title", "value"):
            if x.get(k):
                return str(x.get(k)).strip()
        if x.get("id"):
            return str(x.get("id")).strip()
        return str(x)
    return str(x).strip()


def _norm_code(x):
    if isinstance(x, dict):
        for k in ("id", "value", "code"):
            if x.get(k):
                return str(x.get(k)).strip()
        for k in ("text", "name", "label", "title"):
            if x.get(k):
                return str(x.get(k)).strip()
        return str(x)
    return str(x).strip()


def _join_list(val, mapper=None, is_date_list=False):
    if val is None:
        return ""
    tokens = []
    def push_token(tok):
        t = (tok or "").strip()
        if not t:
            return
        if mapper is not None and not is_date_list:
            t = mapper.get(t, t)
        elif is_date_list:
            t = _extract_date_str(t) or t
        if t and t not in tokens:
            tokens.append(t)

    # 容器类型：逐个解析
    if isinstance(val, (list, tuple, set)):
        for it in val:
            if is_date_list:
                txt = _extract_date_str(_norm_item(it)) or _norm_item(it)
                push_token(txt)
            else:
                code = _norm_code(it)
                # 若包含 [ ... ]，拆分内部项
                m = re.findall(r"\[([^\]]+)\]", code)
                if m:
                    for seg in m:
                        for tok in seg.strip().split():
                            push_token(tok)
                else:
                    push_token(code if mapper is not None else _norm_item(it))
    else:
        s = str(val).strip()
        # 支持 "[A B]" 或 "[文本]" 形式；若无中括号则按空白切分
        m = re.findall(r"\[([^\]]+)\]", s)
        if m:
            for seg in m:
                for tok in seg.strip().split():
                    push_token(tok)
        else:
            parts = s.split()
            if not parts:
                push_token(s)
            else:
                for tok in parts:
                    push_token(tok)
    # 使用中文顿号连接
    return "、".join(tokens)


def main():
    ctx = _get_ctx()
    month_arg = _first(ctx.get("month") or ctx.get("月份") or DEFAULT_MONTH)
    if len(sys.argv) > 1 and not month_arg:
        for it in sys.argv[1:]:
            if isinstance(it, str) and ("-" in it or "/" in it or len(it) == 6):
                month_arg = it
                break
    y, m = _parse_month(month_arg)
    start_d, end_d = _month_range(y, m)

    dbt_func = globals().get("dbt")
    write_xl_func = globals().get("write_xl")
    delete_xl_func = globals().get("delete_xl")

    fields = EXPORT_FIELDS[:]
    # 源端筛选：新/老生 非空 + 收入日期在目标月份内（介于：取等）
    start_str = start_d.strftime("%Y/%m/%d")
    end_inclusive = (end_d - timedelta(days=1)).strftime("%Y/%m/%d")
    condition = {
        "mode": "AND",
        "criteria": [
            {"field": "新/老生", "op": "NotEmpty", "values": []},
            {"field": "收入日期", "op": "GreaterEquAndLessEqu", "values": [start_str, end_inclusive]},
        ],
    }
    df = dbt_func(field=fields, sheet_name=SOURCE_SHEET, condition=condition)

    # 映射与扁平化多值字段
    if "科目" in df.columns:
        df["科目"] = df["科目"].apply(lambda v: _join_list(v, mapper=SUBJECT_MAP))
    if "提成归属" in df.columns:
        df["提成归属"] = df["提成归属"].apply(lambda v: _join_list(v, mapper=OWNER_MAP))
    if "校区" in df.columns:
        df["校区"] = df["校区"].apply(lambda v: _join_list(v, mapper=CAMPUS_MAP))
    if "支付方式" in df.columns:
        df["支付方式"] = df["支付方式"].apply(lambda v: _join_list(v, mapper=None))
    if "有效期" in df.columns:
        df["有效期"] = df["有效期"].apply(lambda v: _join_list(v, mapper=None, is_date_list=True))

    for col in fields:
        if col not in df.columns:
            df[col] = ""

    # 清理“姓名”空字符并过滤空姓名
    if "姓名" in df.columns:
        df["姓名"] = df["姓名"].apply(lambda v: "" if _is_blank(v) else str(v).strip())
        df = df[df["姓名"].apply(lambda v: not _is_blank(v))]

    # 源端已按月份筛选，直接选取所需列
    out_df = df.loc[:, fields].copy()

    # 新增列：提成比例、提成金额
    if "提成比例" not in out_df.columns:
        out_df["提成比例"] = ""
    if "提成金额" not in out_df.columns:
        out_df["提成金额"] = ""

    # 将多负责人行按备注中的比例拆分为多行
    def _to_float(v):
        try:
            s = str(v).replace(",", "")
            return float(s)
        except Exception:
            try:
                return float(v)
            except Exception:
                return 0.0

    split_rows = []
    for _, row in out_df.iterrows():
        owners_str = str(row.get("提成归属") or "").strip()
        owners = [x.strip() for x in owners_str.split("、") if x.strip()]
        remark = str(row.get("备注") or "")
        amount = _to_float(row.get("实收金额"))

        # 构建姓名->百分比映射（从备注中提取）
        perc_by_name = {}
        for nm in owners:
            if not nm:
                continue
            try:
                # 支持紧邻、空格、任意附加文本；兼容半角/全角百分号；忽略其它括号内容
                pattern = re.compile(rf"{re.escape(nm)}\s*(\d+(?:\.\d+)?)\s*[%％]")
                m = pattern.search(remark)
                if m:
                    perc_by_name[nm] = float(m.group(1))
            except Exception:
                continue

        # 单人：默认5%
        if len(owners) == 1:
            nm = owners[0]
            pct = perc_by_name.get(nm, 5.0)
            ratio_str = f"{pct}%"
            commission = round(amount * (pct / 100.0), 2)
            r = row.copy()
            r["提成归属"] = nm
            r["提成比例"] = ratio_str
            r["提成金额"] = commission
            split_rows.append(r)
        # 多人：按备注中提取的百分比拆分；若无比例信息则保持原行不拆分
        elif len(owners) >= 2:
            if perc_by_name:
                for nm in owners:
                    pct = perc_by_name.get(nm)
                    if pct is None:
                        # 未在备注中找到该人的比例，则跳过该人
                        continue
                    ratio_str = f"{pct}%"
                    commission = round(amount * (pct / 100.0), 2)
                    r = row.copy()
                    r["提成归属"] = nm
                    r["提成比例"] = ratio_str
                    r["提成金额"] = commission
                    split_rows.append(r)
            else:
                # 未找到任何比例，保持原行
                split_rows.append(row)
        else:
            # 无负责人，保持原行
            split_rows.append(row)

    out_df = (pd.DataFrame(split_rows) if pd is not None else split_rows)
    if pd is not None:
        desired = []
        for col in EXPORT_FIELDS:
            desired.append(col)
            if col == "提成归属":
                desired.append("提成比例")
                desired.append("提成金额")
        present = [c for c in desired if c in out_df.columns]
        others = [c for c in out_df.columns if c not in present]
        out_df = out_df[present + others]

    # 工作表名与筛选的月份保持一致（使用 start_d）
    sheet_name = f"{SHEET_NAME_PREFIX}{start_d.year}-{str(start_d.month).zfill(2)}"
    try:
        if delete_xl_func:
            delete_xl_func(sheet_name=sheet_name, book_url=BOOK_URL, drop_sheet=True)
    except Exception:
        pass

    if write_xl_func:
        data_to_write = out_df if pd is not None else out_df
        write_xl_func(
            data_to_write,
            "A1",
            new_sheet=True,
            sheet_name=sheet_name,
            book_url=BOOK_URL,
        )


if __name__ == "__main__":
    main()
