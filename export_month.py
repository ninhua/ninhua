import sys
import re
from datetime import datetime, date, timedelta
import time
import logging

try:
    import pandas as pd
except Exception as _e:
    raise RuntimeError("缺少 pandas 运行环境，无法继续执行") from _e

if "Context" not in globals():
    globals()["Context"] = {"argv": None}
if len(sys.argv) > 1 and globals()["Context"].get("argv") is None:
    globals()["Context"]["argv"] = tuple(sys.argv[1:])

BOOK_URL = "https://www.kdocs.cn/l/chMkqKXQSlDo"
SHEET_NAME_PREFIX = "导出"
SOURCE_SHEET = "收入管理"

# 可修改的默认导出月份（格式：YYYY-MM 或 YYYY/MM）。为空则默认当月
DEFAULT_MONTH = "2026-03"

# 常规阶梯提成规则：整月成交金额达到阈值后，整月常规提成按高比例计算
LADDER_COMMISSION_THRESHOLD = 10000
LOW_LADDER_COMMISSION_RATE = 0.03
HIGH_LADDER_COMMISSION_RATE = 0.05

# 多人备注比例拆分规则：备注里的 2%、3% 按总量 5% 折算成交金额占比
MULTI_OWNER_RATIO_TOTAL_PERCENT = 5.0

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
    "gM": "幼小衔接",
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

OWNER_ALIASES = {
    "周笑": ["周校", "周校长"],
}

ALIAS_REVERSE = {}
for _canon, _als in OWNER_ALIASES.items():
    for _a in _als:
        _a = str(_a or "").strip()
        if _a:
            ALIAS_REVERSE[_a] = _canon
            _a2 = _a.replace("老师", "").strip()
            if _a2:
                ALIAS_REVERSE[_a2] = _canon
    _c2 = str(_canon).replace("老师", "").strip()
    if _c2:
        ALIAS_REVERSE[_c2] = _canon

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

SPECIAL_RULES = [
    {"title": "100元4次特殊提成", "amount_eq": 100.0, "times_eq": 4, "type": "fixed", "value": 20.0},
    {"title": "寒假收心班100/3次", "amount_eq": 100.0, "times_eq": 3, "type": "fixed", "value": 20.0},
    {"title": "29.9元1次课不计提成", "amount_eq": 29.9, "times_eq": 1, "type": "fixed", "value": 0.0},
]

""" - title：规则名称（用于明细标题，如“100元4次特殊提成”）
- amount_eq：实收金额匹配值（可为空表示不限制）
- times_eq：课次匹配值（可为空表示不限制）
- type：fixed 或 percent
- value：fixed 为固定金额；percent 为百分比（支持 0.03 或 3 都可识别为 3%） """


def _ladder_commission_rate(total: float) -> float:
    return HIGH_LADDER_COMMISSION_RATE if total >= LADDER_COMMISSION_THRESHOLD else LOW_LADDER_COMMISSION_RATE


def _ladder_commission(amount: float, teacher_month_total: float) -> float:
    return round(amount * _ladder_commission_rate(teacher_month_total), 2)


def _campus_ladder_commission_totals(teacher_campus_totals: dict, teacher_totals: dict) -> dict:
    campus_commission_totals = {}
    for nm, tct in teacher_campus_totals.items():
        rate = _ladder_commission_rate(teacher_totals.get(nm, 0.0))
        for c, a in tct.items():
            campus_commission_totals[c] = campus_commission_totals.get(c, 0.0) + a * rate
    return campus_commission_totals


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


def _is_nan_like(v):
    if v is None:
        return False
    if isinstance(v, float):
        try:
            import math as _m
            return _m.isnan(v)
        except Exception:
            return False
    if isinstance(v, str):
        return v.strip().lower() in ("nan", "none", "null", "")
    return False


def _norm_item(x):
    if _is_nan_like(x):
        return ""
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
    if _is_nan_like(x):
        return ""
    if isinstance(x, dict):
        for k in ("id", "value", "code"):
            if x.get(k):
                return str(x.get(k)).strip()
        for k in ("text", "name", "label", "title"):
            if x.get(k):
                return str(x.get(k)).strip()
        return str(x)
    return str(x).strip()


def _canon_owner(n: str) -> str:
    s = str(n or "").strip()
    if not s:
        return ""
    if s in ALIAS_REVERSE:
        return ALIAS_REVERSE[s]
    if s in OWNER_MAP.values():
        return s
    s2 = s.replace("老师", "").strip()
    if s2 in ALIAS_REVERSE:
        return ALIAS_REVERSE[s2]
    if s2 in OWNER_MAP.values():
        return s2
    return s


def _normalize_owner_field(s: str) -> str:
    parts = [p.strip() for p in str(s or "").split("、") if str(p or "").strip()]
    out = []
    for p in parts:
        c = _canon_owner(p)
        if c and c not in out:
            out.append(c)
    return "、".join(out)


def _join_list(val, mapper=None, is_date_list=False):
    if val is None or _is_blank(val) or _is_nan_like(val):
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

def _extract_deposit_sum(text: str) -> float:
    try:
        s = str(text or "")
        cand = set()
        for m in re.findall(r"(?:定金|订金)\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)", s):
            cand.add(m)
        for m in re.findall(r"([0-9]+(?:\.[0-9]+)?)\s*元?\s*(?:定金|订金)", s):
            cand.add(m)
        for m in re.findall(r"(?:之前|已交|交了|预交|预付)\s*([0-9]+(?:\.[0-9]+)?)\s*元?\s*(?:定金|订金)", s):
            cand.add(m)
        total = 0.0
        for n in cand:
            try:
                total += float(n)
            except Exception:
                continue
        return total
    except Exception:
        return 0.0

def _name_tokens(name: str) -> list[str]:
    toks = set()
    nm = (name or "").strip()
    if nm:
        toks.add(nm)
        toks.add(nm.replace("老师", "").strip())
        for subj in SUBJECT_MAP.values():
            if subj and subj in nm:
                toks.add(nm.replace(subj, "").strip())
    toks = {t for t in toks if t and len(t) >= 2}
    return list(toks)

def _find_ratio_in_remark(remark: str, name: str):
    s = str(remark or "")
    for tok in _name_tokens(name):
        try:
            pat = re.compile(rf"{re.escape(tok)}\s*(\d+(?:\.\d+)?)\s*[%％]")
            m = pat.search(s)
            if m:
                return float(m.group(1))
        except Exception:
            continue
    return None


def _extract_commission_base_from_remark(remark: str):
    """从备注中提取"提成按XXX算"中的金额值"""
    if not remark:
        return None
    try:
        s = str(remark).strip()
        # 匹配"提成按" 后面跟数字和小数点，然后是"算"
        m = re.search(r'提成按\s*([0-9]+(?:\.[0-9]+)?)\s*算', s)
        if m:
            return float(m.group(1))
    except Exception:
        pass
    return None


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ctx = _get_ctx()
    month_arg = _first(ctx.get("month") or ctx.get("月份") or DEFAULT_MONTH)
    if len(sys.argv) > 1 and not month_arg:
        for it in sys.argv[1:]:
            if isinstance(it, str) and ("-" in it or "/" in it or len(it) == 6):
                month_arg = it
                break
    y, m = _parse_month(month_arg)
    start_d, end_d = _month_range(y, m)
    logging.info(f"开始导出月份 {y}-{str(m).zfill(2)}")

    dbt_func = globals().get("dbt")
    write_xl_func = globals().get("write_xl")
    delete_xl_func = globals().get("delete_xl")
    xl_func = globals().get("xl")

    fields = EXPORT_FIELDS[:]
    # 源端筛选：新/老生 非空 + 收入日期在目标月份内（介于：取等）
    start_str = start_d.strftime("%Y/%m/%d")
    end_inclusive = (end_d - timedelta(days=1)).strftime("%Y/%m/%d")
    condition = {
        "mode": "AND",
        "criteria": [
            {"field": "新/老生", "op": "Intersected", "values": ["新生","老生","体验"]},
            {"field": "收入日期", "op": "GreaterEquAndLessEqu", "values": [start_str, end_inclusive]},
        ],
    }
    df = dbt_func(field=fields, sheet_name=SOURCE_SHEET, condition=condition)
    try:
        logging.info(f"源数据行数 {len(df)}")
    except Exception:
        pass

    # 映射与扁平化多值字段
    if "科目" in df.columns:
        df["科目"] = df["科目"].apply(lambda v: _join_list(v, mapper=SUBJECT_MAP))
    if "提成归属" in df.columns:
        df["提成归属"] = df["提成归属"].apply(lambda v: _join_list(v, mapper=OWNER_MAP)).apply(_normalize_owner_field)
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
        try:
            logging.info(f"过滤空姓名后行数 {len(df)}")
        except Exception:
            pass

    # 源端已按月份筛选，直接选取所需列
    out_df = df.loc[:, fields].copy()

    # 新增列：提成比例、成交金额（原“提成金额”更名为“成交金额”用于导出）
    if "提成比例" not in out_df.columns:
        out_df["提成比例"] = ""
    if "成交金额" not in out_df.columns:
        out_df["成交金额"] = ""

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
        owners_str = _normalize_owner_field(str(row.get("提成归属") or "").strip())
        owners = [x.strip() for x in owners_str.split("、") if x.strip() and not _is_nan_like(x)]
        remark = str(row.get("备注") or "")
        amount = _to_float(row.get("实收金额"))
        deposit_sum = _extract_deposit_sum(remark)
        detected_in_remark = {}
        try:
            names_check = set(owners) | set(OWNER_MAP.values())
            for _als in OWNER_ALIASES.values():
                for _nm in _als:
                    names_check.add(_nm)
            for nm_known in names_check:
                if not nm_known:
                    continue
                val = _find_ratio_in_remark(remark, nm_known)
                if val is not None:
                    canonical = _canon_owner(nm_known)
                    detected_in_remark[canonical] = val
        except Exception:
            pass
        owners_set = list({*owners, *detected_in_remark.keys()})
        owner_count = len(owners_set)

        perc_by_name = dict(detected_in_remark)
        for nm in owners_set:
            if nm in perc_by_name:
                continue
            try:
                val = _find_ratio_in_remark(remark, nm)
                if val is not None:
                    perc_by_name[nm] = val
            except Exception:
                continue

        # 单人：默认 100% 计入该老师的成交金额（含定金），忽略备注中的百分比
        if len(owners_set) == 1:
            nm = owners_set[0]
            pct = 100.0
            ratio_str = "100%"
            base_total = amount + deposit_sum
            commission = round(base_total, 2)
            r = row.copy()
            r["提成归属"] = nm
            r["提成比例"] = ratio_str
            r["成交金额"] = commission
            r["OwnerCount"] = owner_count
            r["SplitFromMulti"] = False
            split_rows.append(r)
        # 多人：按备注中提取的百分比拆分；若无比例信息则保持原行不拆分
        elif len(owners_set) >= 2:
            if perc_by_name:
                # 核心修改：总量固定为5%，不再用备注比例总和
                total_pct_fixed = MULTI_OWNER_RATIO_TOTAL_PERCENT
                for nm in owners_set:
                    pct_raw = perc_by_name.get(nm)
                    if pct_raw is None:
                        continue
                    # 权重 = 备注中老师的比例 / 固定总量5%
                    weight = pct_raw / total_pct_fixed if total_pct_fixed > 0 else 0.0
                    # 比例显示：(备注比例/5%)*100%（如2%/5%=40%，3%/5%=60%）
                    ratio_str = f"{round(weight*100,2)}%"
                    base_total = amount + deposit_sum
                    # 成交金额 = 成交总额 * (备注比例/5%)
                    commission = round(base_total * weight, 2)
                    r = row.copy()
                    r["提成归属"] = nm
                    r["提成比例"] = ratio_str
                    r["成交金额"] = commission
                    r["OwnerCount"] = owner_count
                    r["SplitFromMulti"] = True
                    split_rows.append(r)
            else:
                # 未找到任何比例，保持原行
                split_rows.append(row)
        else:
            # 无负责人或提成归属不可用，记录日志并保留实收明细，但不计入提成
            try:
                ds = _extract_date_str(row.get("收入日期")) or ""
                nm0 = str(row.get("姓名") or "")
                subj0 = str(row.get("科目") or "")
                campus0 = str(row.get("校区") or "")
                amt0 = amount
                times0 = row.get("课次")
                reasons = []
                if not owners_str:
                    reasons.append("提成归属字段为空")
                if not detected_in_remark:
                    reasons.append("备注未匹配出老师占比")
                logging.warning(f"提成归属不可用: 日期={ds} 姓名={nm0} 科目={subj0} 校区={campus0} 实收={amt0} 课次={times0} 原归属='{owners_str}' 原备注='{remark}' 原因={'、'.join(reasons) if reasons else '未知'}")
            except Exception:
                pass
            r = row.copy()
            r["提成归属"] = ""
            r["提成比例"] = ""
            r["成交金额"] = 0.0
            r["OwnerCount"] = 0
            r["SplitFromMulti"] = False
            split_rows.append(r)

    out_df = (pd.DataFrame(split_rows) if pd is not None else split_rows)
    if pd is not None:
        desired = []
        for col in EXPORT_FIELDS:
            desired.append(col)
            if col == "提成归属":
                desired.append("提成比例")
                desired.append("成交金额")
        present = [c for c in desired if c in out_df.columns]
        others = [c for c in out_df.columns if c not in present]
        out_df = out_df[present + others]
    try:
        logging.info(f"拆分后行数 {len(out_df)}")
    except Exception:
        pass

    # 特殊记录导出表的成交金额置 0（仅影响导出表，不影响后续按规则计算的特殊提成）
    try:
        def _is_special_row_for_export(_r):
            try:
                amt = _to_float(_r.get("实收金额"))
            except Exception:
                amt = 0.0
            tv = _r.get("课次")
            t_int = None
            try:
                s = str(tv).strip()
                if s != "":
                    t_int = int(float(s))
            except Exception:
                t_int = None
            for _rule in SPECIAL_RULES:
                ae = _rule.get("amount_eq")
                te = _rule.get("times_eq")
                ok_amt = True if ae is None else (abs(float(ae) - float(amt)) < 1e-6)
                ok_t = True if te is None else (t_int == te)
                if ok_amt and ok_t:
                    return True
            return False
        out_df.loc[out_df.apply(_is_special_row_for_export, axis=1), "成交金额"] = 0.0
    except Exception:
        pass

    def _write_with_retry(sheet_name, data):
        try:
            exists = False
            if xl_func:
                try:
                    res = xl_func(sheet_name=[sheet_name], book_url=BOOK_URL)
                    if isinstance(res, pd.DataFrame):
                        exists = True
                except Exception:
                    exists = False
            if exists:
                try:
                    if delete_xl_func:
                        delete_xl_func(sheet_name=sheet_name, book_url=BOOK_URL, drop_sheet=True)
                except Exception:
                    pass
                t0 = time.time()
                while xl_func and time.time() - t0 < 5.0:
                    try:
                        res = xl_func(sheet_name=[sheet_name], book_url=BOOK_URL)
                        if not (isinstance(res, pd.DataFrame)):
                            break
                    except Exception:
                        break
                    try:
                        time.sleep(0.3)
                    except Exception:
                        pass
                try:
                    logging.info(f"检测到已存在工作表 {sheet_name}，已删除，不再写入")
                except Exception:
                    pass
                return "deleted"
        except Exception:
            pass
        for i in range(4):
            try:
                time.sleep(1.0 + 0.5 * i)
            except Exception:
                pass
            try:
                if write_xl_func:
                    write_xl_func(data, "A1", new_sheet=True, sheet_name=sheet_name, book_url=BOOK_URL)
                if xl_func:
                    t1 = time.time()
                    ok = False
                    while time.time() - t1 < 5.0:
                        try:
                            res = xl_func(sheet_name=[sheet_name], book_url=BOOK_URL)
                            if isinstance(res, pd.DataFrame):
                                ok = True
                                break
                        except Exception:
                            pass
                        try:
                            time.sleep(0.3)
                        except Exception:
                            pass
                    if not ok:
                        raise RuntimeError("sheet not visible after write")
                try:
                    logging.info(f"已写入工作表 {sheet_name}")
                except Exception:
                    pass
                return "written"
            except Exception as e:
                s = str(e).lower()
                try:
                    time.sleep(1.0 + 0.5 * i)
                except Exception:
                    pass
                if ("duplicated" in s and "sheet" in s) or "duplicate" in s:
                    continue
                else:
                    continue
        try:
            logging.error(f"写入工作表 {sheet_name} 失败")
        except Exception:
            pass
        return "failed"

    sheet_name = f"{SHEET_NAME_PREFIX}{start_d.year}-{str(start_d.month).zfill(2)}"
    data_to_write = out_df if pd is not None else out_df
    _res_main = _write_with_retry(sheet_name, data_to_write)
    if _res_main == "deleted":
        logging.info(f"跳过写入工作表 {sheet_name}（已存在并已删除）")
    elif _res_main == "written":
        logging.info(f"写入工作表 {sheet_name} 完成")
    else:
        logging.info(f"写入工作表 {sheet_name} 未完成")

    # 生成“提成汇总”表：提成老师 | 总成交金额 | 阶梯比例 + 下方明细小行（当有多笔或含特殊备注时）
    df_rows = out_df

    teacher_totals = {}
    teacher_details = {}
    teacher_campus_totals = {}
    campus_totals = {}

    def _has_ratio_note(text: str) -> bool:
        try:
            return re.search(r"\d+(?:\.\d+)?\s*[%％]", text or "") is not None
        except Exception:
            return False
    def _share_amt_from_row(r):
        try:
            v = r.get("成交金额")
            if v is not None and str(v).strip() != "":
                return _to_float(v)
        except Exception:
            pass
        try:
            return _to_float(r.get("提成金额"))
        except Exception:
            return 0.0

    # 特殊费用判定（集中定义，便于后续扩展）
    def _to_int_safe(v):
        try:
            s = str(v).strip()
            if s == "":
                return None
            return int(float(s))
        except Exception:
            return None
    def _find_special_rule(amount, times):
        try:
            amt = float(amount or 0.0)
        except Exception:
            amt = 0.0
        t = times
        for r in SPECIAL_RULES:
            ae = r.get("amount_eq")
            te = r.get("times_eq")
            ok_amt = True if ae is None else (abs(amt - float(ae)) < 1e-6)
            ok_t = True if te is None else (t == te)
            if ok_amt and ok_t:
                return r
        return None
    def _is_special_fee(amount, times):
        return _find_special_rule(amount, times) is not None
    def _special_share(rule, base_share):
        if not rule:
            return 0.0
        t = str(rule.get("type") or "").strip().lower()
        v = float(rule.get("value") or 0.0)
        if t == "fixed":
            return round(v, 2)
        if t == "percent":
            rate = v/100.0 if v > 1 else v
            return round(float(base_share or 0.0) * rate, 2)
        return 0.0

    for _, r in df_rows.iterrows():
        nm = str(r.get("提成归属") or "").strip()
        if not nm:
            continue
        share_amt = _share_amt_from_row(r)
        
        # ===== 新增：检查备注中是否有"提成按XXX算"的标记 =====
        remark_str = str(r.get("备注") or "").strip()
        commission_override = _extract_commission_base_from_remark(remark_str)
        override_note = ""
        if commission_override is not None:
            # 用提取的值替代share_amt用于汇总计算
            override_note = f"已按备注调整为{commission_override}元"
            share_amt_for_summary = commission_override
        else:
            share_amt_for_summary = share_amt
        # ===== 新增：检查备注中是否有"提成按XXX算"的标记 END =====
        
        try:
            _real_amt_chk = _to_float(r.get("实收金额"))
        except Exception:
            _real_amt_chk = 0.0
        try:
            _keci_raw = r.get("课次")
            _keci_val = _to_int_safe(_keci_raw)
        except Exception:
            _keci_val = None
        _rule_match = _find_special_rule(_real_amt_chk, _keci_val)
        _is_special = _rule_match is not None
        if not _is_special:
            teacher_totals[nm] = teacher_totals.get(nm, 0.0) + share_amt
        campus_raw = str(r.get("校区") or "").strip()
        campus = campus_raw.split("、")[0].strip() if campus_raw else ""
        tct = teacher_campus_totals.setdefault(nm, {})
        if campus and not _is_special:
            tct[campus] = tct.get(campus, 0.0) + share_amt
            campus_totals[campus] = campus_totals.get(campus, 0.0) + share_amt
        dets = teacher_details.setdefault(nm, [])
        category = "个人"
        try:
            oc_raw = r.get("OwnerCount")
            if oc_raw is not None and str(oc_raw).strip() != "":
                oc_val = float(oc_raw)
                if oc_val > 1:
                    category = "与其他老师"
        except Exception:
            if bool(r.get("SplitFromMulti")):
                category = "与其他老师"
            elif "、" in str(r.get("提成归属") or ""):
                category = "与其他老师"
        # 详情金额：常规取成交金额；特殊则以“实收+定金”乘“提成比例”作为基数，供特殊百分比规则计算
        _detail_amt = share_amt
        # 如果备注中有"提成按XXX算"的调整，则用调整值作为提成计算基数
        if commission_override is not None:
            _detail_amt = share_amt_for_summary
        if _is_special:
            try:
                base_total = _to_float(r.get("实收金额")) + _extract_deposit_sum(r.get("备注"))
            except Exception:
                base_total = _to_float(r.get("实收金额"))
            ratio_txt = str(r.get("提成比例") or "").strip()
            w = 1.0
            try:
                m = re.search(r"(\d+(?:\.\d+)?)", ratio_txt)
                if m:
                    v = float(m.group(1))
                    w = v/100.0
            except Exception:
                w = 1.0
            try:
                _detail_amt = round(base_total * w, 2)
            except Exception:
                _detail_amt = base_total * w
        dets.append({
            "日期": _extract_date_str(r.get("收入日期")) or "",
            "姓名": str(r.get("姓名") or ""),
            "科目": str(r.get("科目") or ""),
            "实收": _to_float(r.get("实收金额")),
            "比例": str(r.get("提成比例") or ""),
            "金额": _detail_amt,
            "备注": str(r.get("备注") or ""),
            "定金": _extract_deposit_sum(r.get("备注")),
            "has_ratio": _has_ratio_note(str(r.get("备注") or "")),
            "category": category,
            "校区": campus,
            "课次": r.get("课次"),
            "is_special": _is_special,
            "special_title": (_rule_match or {}).get("title", "") if _is_special else "",
            "special_rule": _rule_match,
            "override_note": override_note
        })

    # 生成汇总 DataFrame
    special_sum_by_teacher = {}
    try:
        for _nm, _dets in teacher_details.items():
            ssum = 0.0
            for d in _dets:
                if d.get("is_special"):
                    rule = d.get("special_rule")
                    share_base = float(d.get("金额") or 0.0)
                    ssum = round(ssum + _special_share(rule, share_base), 2)
            special_sum_by_teacher[_nm] = round(ssum, 2)
    except Exception:
        special_sum_by_teacher = {}
    summary_rows = []
    special_teachers = set()
    try:
        for _nm, _dets in teacher_details.items():
            if any(bool(d.get("is_special")) for d in _dets):
                special_teachers.add(_nm)
    except Exception:
        special_teachers = set()
    all_teachers = set(teacher_totals.keys()) | special_teachers
    for nm in sorted(all_teachers):
        total = teacher_totals.get(nm, 0.0)
        ladder_commission = _ladder_commission(total, total)
        special_total = round(float(special_sum_by_teacher.get(nm, 0.0) or 0.0), 2)
        total_commission = round(ladder_commission + special_total, 2)
        summary_rows.append({
            "提成老师": nm,
            "总成交金额": round(total, 2),
            "提成总金额": total_commission,
            "常规提成总和": ladder_commission,
            "特殊提成总和": special_total,
        })
        tct = teacher_campus_totals.get(nm, {})
        if tct:
            for c in sorted(tct.keys()):
                if not c:
                    continue
                comm_sub = _ladder_commission(tct[c], total)
                summary_rows.append({
                    "提成老师": nm,
                    "总成交金额": f"【校区】{c} 小计(比例后):{round(tct[c],2)} 提成小计:{comm_sub}",
                    "提成总金额": "",
                    "常规提成总和": "",
                    "特殊提成总和": "",
                    "备注": ""
                })
        # 追加明细小行（总累计跨个人与与其他老师）
        dets = teacher_details.get(nm, [])
        if dets:
            def _sort_key(x):
                ds = x.get("日期") or ""
                try:
                    return datetime.strptime(ds, "%Y/%m/%d")
                except Exception:
                    return datetime.min
            # 全部明细按日期排序（剔除特殊），用于全局累计与突破标记
            all_sorted = [d for d in sorted(dets, key=_sort_key) if not d.get("is_special")]
            cum = 0.0
            breakthrough_marked = False
            for d in all_sorted:
                amt = float(d.get("金额") or 0.0)
                prev = cum
                cum = round(cum + amt, 2)
                d["cum"] = cum
                if (not breakthrough_marked) and prev < LADDER_COMMISSION_THRESHOLD <= cum:
                    d["breakthrough"] = True
                    breakthrough_marked = True
                else:
                    d["breakthrough"] = False
            # 明细按日期整体输出（不再按个人/与其他老师分组），但保留前缀
            for d in all_sorted:
                cat = d.get("category") or "个人"
                amt = float(d.get("金额") or 0.0)
                desc_parts = []
                prefix = ("【突破1w】" if d.get("breakthrough") else "") + f"【{cat}】"
                if d.get("日期"):
                    desc_parts.append(f"[{d['日期']}]")
                if d.get("姓名"):
                    desc_parts.append(f"姓名:{d['姓名']}")
                if d.get("科目"):
                    desc_parts.append(f"科目:{d['科目']}")
                if d.get("校区"):
                    desc_parts.append(f"校区:{d['校区']}")
                try:
                    desc_parts.append(f"比例后:{round(amt,2)}")
                except Exception:
                    desc_parts.append(f"比例后:{amt}")
                if d.get("比例"):
                    desc_parts.append(f"占比:{d['比例']}")
                dep = float(d.get("定金") or 0.0)
                try:
                    real_amt = float(d.get("实收") or 0.0)
                except Exception:
                    real_amt = 0.0
                # 原实收金额
                try:
                    desc_parts.append(f"原实收:{round(real_amt,2)}")
                except Exception:
                    desc_parts.append(f"原实收:{real_amt}")
                if dep > 0:
                    try:
                        comp_total = round(real_amt + dep, 2)
                        desc_parts.append(f"构成:{round(real_amt,2)}+{round(dep,2)}={comp_total}")
                    except Exception:
                        desc_parts.append(f"构成:{real_amt}+{dep}={real_amt+dep}")
                    # 定金在同一列标注
                    try:
                        desc_parts.append(f"定金:{round(dep,2)}")
                    except Exception:
                        desc_parts.append(f"定金:{dep}")
                # 备注：仅当有"提成按XXX算"的调整时才显示，和定金、百分比分配逻辑一样
                if d.get("override_note"):
                    desc_parts.append(f"备注:{d['备注']}")
                desc_parts.append(f"累计:{d.get('cum')}")
                summary_rows.append({
                    "提成老师": nm,
                    "总成交金额": f"{prefix} " + " ".join(desc_parts),
                    "提成总金额": "",
                    "常规提成总和": "",
                    "特殊提成总和": "",
                    "备注": ""
                })
            special_cum = 0.0
            rule_items = {}
            teacher_special_by_campus_inline = {}
            def _parse_ds(ds):
                try:
                    return datetime.strptime(str(ds).strip(), "%Y/%m/%d")
                except Exception:
                    return datetime.min
            for d in dets:
                if not d.get("is_special"):
                    continue
                title = d.get("special_title") or "特殊"
                if title not in rule_items:
                    rule_items[title] = []
                rule_items[title].append({"d": d, "ds": _parse_ds(d.get("日期"))})
            for title in sorted(rule_items.keys()):
                items = sorted(rule_items[title], key=lambda x: x["ds"])
                summary_rows.append({
                    "提成老师": nm,
                    "总成交金额": f"【特殊】{title}",
                    "提成总金额": "",
                    "常规提成总和": "",
                    "特殊提成总和": "",
                    "备注": ""
                })
                for it in items:
                    d = it["d"]
                    rule = d.get("special_rule")
                    base_share = float(d.get("金额") or 0.0)
                    share = _special_share(rule, base_share)
                    special_cum = round(special_cum + share, 2)
                    campus = str(d.get("校区") or "").strip()
                    if campus and share != 0.0:
                        teacher_special_by_campus_inline[campus] = round(teacher_special_by_campus_inline.get(campus, 0.0) + share, 2)
                    parts = []
                    if d.get("日期"):
                        parts.append(f"[{d['日期']}]")
                    if d.get("姓名"):
                        parts.append(f"姓名:{d['姓名']}")
                    if d.get("科目"):
                        parts.append(f"科目:{d['科目']}")
                    if d.get("校区"):
                        parts.append(f"校区:{d['校区']}")
                    parts.append(f"特殊提成:{share}")
                    parts.append(f"累计:{special_cum}")
                    summary_rows.append({
                        "提成老师": nm,
                        "总成交金额": " ".join(parts),
                        "提成总金额": "",
                        "常规提成总和": "",
                        "特殊提成总和": "",
                        "备注": ""
                    })
            if rule_items:
                if teacher_special_by_campus_inline:
                    for c in sorted(teacher_special_by_campus_inline.keys()):
                        summary_rows.append({
                            "提成老师": nm,
                            "总成交金额": f"【校区】{c} 特殊小计: {round(teacher_special_by_campus_inline[c],2)}",
                            "提成总金额": "",
                            "常规提成总和": "",
                            "特殊提成总和": "",
                            "备注": ""
                        })
                summary_rows.append({
                    "提成老师": nm,
                    "总成交金额": f"【特殊累计】{special_cum}",
                    "提成总金额": "",
                    "常规提成总和": "",
                    "特殊提成总和": "",
                    "备注": ""
                })
    if campus_totals:
        campus_commission_totals = _campus_ladder_commission_totals(teacher_campus_totals, teacher_totals)
        summary_rows.append({
            "提成老师": "",
            "总成交金额": "【校区汇总】",
            "提成总金额": "",
            "常规提成总和": "",
            "特殊提成总和": "",
            "备注": ""
        })
        for c in sorted(campus_totals.keys()):
            comm = round(campus_commission_totals.get(c, 0.0), 2)
            summary_rows.append({
                "提成老师": "",
                "总成交金额": f"{c}: 比例后{round(campus_totals[c],2)} 提成{comm}",
                "提成总金额": "",
                "常规提成总和": "",
                "特殊提成总和": "",
                "备注": ""
            })
        comm_sum = round(sum(campus_commission_totals.values()), 2)
        summary_rows.append({
            "提成老师": "",
            "总成交金额": f"合计: 比例后{round(sum(campus_totals.values()),2)} 提成{comm_sum}",
            "提成总金额": "",
            "常规提成总和": "",
            "特殊提成总和": "",
            "备注": ""
        })

    # ====================== 特殊规则区（可自由增删改）START ======================
    try:
        grand_special_sum = 0.0
        grand_special_by_campus = {}
        for nm in sorted(teacher_details.keys()):
            dets = teacher_details.get(nm, [])
            if not dets:
                continue
            teacher_special_sum = 0.0
            teacher_special_by_campus = {}
            for d in dets:
                if not d.get("is_special"):
                    continue
                rule = d.get("special_rule")
                base_share = float(d.get("金额") or 0.0)
                teacher_share = _special_share(rule, base_share)
                teacher_special_sum = round(teacher_special_sum + teacher_share, 2)
                campus = str(d.get("校区") or "").strip()
                if campus and teacher_share != 0.0:
                    teacher_special_by_campus[campus] = round(teacher_special_by_campus.get(campus, 0.0) + teacher_share, 2)
            if teacher_special_by_campus:
                for c in sorted(teacher_special_by_campus.keys()):
                    grand_special_by_campus[c] = round(grand_special_by_campus.get(c, 0.0) + teacher_special_by_campus[c], 2)
            grand_special_sum = round(grand_special_sum + teacher_special_sum, 2)
        if True:
            summary_rows.append({
                "提成老师": "",
                "总成交金额": f"特殊总计: {round(grand_special_sum,2)}",
                "提成总金额": "",
                "常规提成总和": "",
                "特殊提成总和": "",
                "备注": ""
            })
            if grand_special_by_campus:
                summary_rows.append({
                    "提成老师": "",
                    "总成交金额": "【特殊校区汇总】",
                    "提成总金额": "",
                    "常规提成总和": "",
                    "特殊提成总和": "",
                    "备注": ""
                })
                for c in sorted(grand_special_by_campus.keys()):
                    summary_rows.append({
                        "提成老师": "",
                        "总成交金额": f"{c}: {round(grand_special_by_campus[c],2)}",
                        "提成总金额": "",
                        "常规提成总和": "",
                        "特殊提成总和": "",
                        "备注": ""
                    })
    except Exception:
        pass
    # ====================== 特殊规则区（可自由增删改）END ======================

    # 组合校区汇总（常规+特殊）
    try:
        _special_by_campus = grand_special_by_campus  # 由特殊规则区计算，若不存在则进入 except
    except Exception:
        _special_by_campus = {}
    if campus_totals or _special_by_campus:
        summary_rows.append({
            "提成老师": "",
            "总成交金额": "【校区总和（常规+特殊）】",
            "提成总金额": "",
            "常规提成总和": "",
            "特殊提成总和": "",
            "备注": ""
        })
        # 重新计算各校区常规提成合计（按“老师整月阶梯比例”）
        campus_commission_totals2 = _campus_ladder_commission_totals(teacher_campus_totals, teacher_totals)
        all_campuses = set(campus_totals.keys()) | set(_special_by_campus.keys()) | set(campus_commission_totals2.keys())
        for c in sorted(all_campuses):
            reg = round(campus_totals.get(c, 0.0), 2)  # 常规比例后（实收）
            comm = round(campus_commission_totals2.get(c, 0.0), 2)  # 常规提成
            spc = round(_special_by_campus.get(c, 0.0), 2)  # 特殊提成（20/人）
            summary_rows.append({
                "提成老师": "",
                "总成交金额": f"{c}: 实收{reg} 常规提成{comm} 特殊提成{spc} 提成合计{round(comm+spc,2)}",
                "提成总金额": "",
                "常规提成总和": "",
                "特殊提成总和": "",
                "备注": ""
            })
        reg_sum = round(sum(campus_totals.values()), 2)
        comm_sum = round(sum(campus_commission_totals2.values()), 2)
        spc_sum = round(sum(_special_by_campus.values()), 2)
        summary_rows.append({
            "提成老师": "",
            "总成交金额": f"合计: 实收{reg_sum} 常规提成{comm_sum} 特殊提成{spc_sum} 提成合计{round(comm_sum+spc_sum,2)}",
            "提成总金额": "",
            "常规提成总和": "",
            "特殊提成总和": "",
            "备注": ""
        })

    # 追加：其他汇总写入

    if summary_rows:
        if pd is not None:
            cols = ["提成老师", "总成交金额", "提成总金额", "常规提成总和", "特殊提成总和"]
            df_summary = pd.DataFrame(summary_rows, columns=cols)
            data_to_write = df_summary
        else:
            data_to_write = summary_rows
        summary_sheet = f"提成汇总{start_d.year}-{str(start_d.month).zfill(2)}"
        _res_sum = _write_with_retry(summary_sheet, data_to_write)
    else:
        _res_sum = "failed"
    if _res_sum == "deleted":
        logging.info(f"跳过写入工作表 {summary_sheet}（已存在并已删除）")
    elif _res_sum == "written":
        logging.info(f"写入工作表 {summary_sheet} 完成")
    else:
        logging.info(f"写入工作表 {summary_sheet} 未完成")


if __name__ == "__main__":
    main()
