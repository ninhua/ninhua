import re
from datetime import datetime

# ==========================================


# 指定要格式化的表名，为空则尝试获取活动工作表，若无活动工作表则默认 "提成汇总YYYY-MM"
TARGET_SHEET_NAME = "" 

def RGB(r, g, b):
    return r + (g * 256) + (b * 65536)

def format_sheet():
    """
    格式化导出后的提成汇总（明细）表格，使其结构清晰明了。
    本脚本在 WPS 表格的 Python (AirScript) 环境中运行。
    """
    from datetime import datetime as _dt
    try:
        app = Application
    except NameError:
        print("未检测到 WPS Application 对象，请在 WPS 表格中作为脚本运行。")
        return

    sheet = None
    if TARGET_SHEET_NAME:
        try:
            sheet = app.Worksheets.Item(TARGET_SHEET_NAME)
        except Exception:
            pass
    
    if not sheet:
        try:
            sheet = app.ActiveSheet
        except Exception:
            pass

    if not sheet:
        # 如果既没有指定表名，也没有活动工作表，默认当月汇总表
        default_name = f"提成汇总{datetime.now().strftime('%Y-%m')}"
        try:
            sheet = app.Worksheets.Item(default_name)
            print(f"未找到指定或活动工作表，使用默认工作表：{default_name}")
        except Exception as e:
            print(f"无法找到工作表：{default_name}。错误信息：{e}")
            return

    log_sheet = None

    def _write_log(ts, row_no, rng, desc, start_idx, length, text, status, err):
        print(f"[LOG] {ts} 行{row_no} 范围={rng} 片段={desc} start={start_idx} length={length} 文本='{text}' 状态={status} 错误={err}")

    print(f"开始处理工作表: {sheet.Name}")
    try:
        _write_log(_dt.now().strftime("%H:%M:%S"), 0, sheet.Name, "开始", "", "", "", "ok", "")
    except Exception:
        pass
    # 片段统计：记录各类片段的 segments/ok/err
    stats = {}
    def _stat(desc, kind):
        d = stats.get(desc)
        if not d:
            d = {"segments": 0, "ok": 0, "err": 0}
            stats[desc] = d
        d[kind] = d.get(kind, 0) + 1
    # 先获取 UsedRange / max_row，避免后续引用未赋值
    try:
        used_range = sheet.UsedRange
        max_row = used_range.Row + used_range.Rows.Count - 1
        print(f"检测到最大行数: {max_row}")
        try:
            _write_log(_dt.now().strftime("%H:%M:%S"), 0, "UsedRange", "行数", "", "", str(max_row), "ok", "")
        except Exception:
            pass
    except Exception as e:
        max_row = 1000  # 兜底行数
        try:
            _write_log(_dt.now().strftime("%H:%M:%S"), 0, "UsedRange", "失败", "", "", "", "error", str(e))
        except Exception:
            pass
    if max_row < 2:
        print("没有数据需要格式化")
        return
    # ============ 使用 Find 接口对 B 列进行扫描（官方推荐方式） ============
    try:
        rngB = sheet.Range(f"B2:B{max_row}")
        try:
            addr = rngB.Address()
        except Exception:
            addr = f"B2:B{max_row}"
        try:
            cnt = rngB.Count
        except Exception:
            cnt = ""
        _write_log(_dt.now().strftime("%H:%M:%S"), 0, "B列", "Range就绪", "", "", f"{addr} Count={cnt}", "ok", "")
    except Exception as e:
        rngB = None
        _write_log(_dt.now().strftime("%H:%M:%S"), 0, "B列", "Range失败", "", "", "", "error", str(e))
    def _addr(cell):
        try:
            return cell.Address()
        except Exception:
            try:
                return cell.Address
            except Exception:
                return "?"

    def _get_cell_text(cell):
        txt = ""
        try:
            v = cell.Value2
            txt = "" if v is None else str(v)
        except Exception:
            try:
                v = cell.Value
                txt = "" if v is None else str(v)
            except Exception:
                try:
                    v = cell.Text
                    txt = "" if v is None else str(v)
                except Exception:
                    txt = ""
        # 过滤异常对象字符串
        if txt.startswith("<instancemethod") or txt.startswith("<built-in"):
            return ""
        return txt

    def _is_number_cell(cell):
        try:
            v = cell.Value2
        except Exception:
            v = None
        if v is None:
            try:
                v = cell.Value
            except Exception:
                v = None
        try:
            if isinstance(v, (int, float)):
                return True
            s = str(v).strip()
            if not s:
                return False
            return bool(re.fullmatch(r"-?\d+(\.\d+)?", s))
        except Exception:
            return False

    def format_chars_cell(cell, row_no, start_idx, length, desc, color=None, bold=None, italic=None):
        try:
            chars = cell.Characters(start_idx, length)
            if color is not None:
                chars.Font.Color = color
            if bold is not None:
                chars.Font.Bold = bold
            if italic is not None:
                chars.Font.Italic = italic
            _stat(desc, "segments")
            _stat(desc, "ok")
        except Exception as ex:
            _stat(desc, "segments")
            _stat(desc, "err")
            _write_log(_dt.now().strftime("%H:%M:%S"), row_no, _addr(cell), f"{desc}(Find)", start_idx, length, "", "error", str(ex))
    def _do_find_and_format(what, desc, color=None, bold=None, italic=None, handle_regex_date=False):
        if not rngB:
            return
        try:
            try:
                lookin = globals().get("xlValues", None)
                lookat = globals().get("xlPart", None)
                order = globals().get("xlByRows", None)
                if lookin is not None and lookat is not None and order is not None:
                    c = rngB.Find(what, None, lookin, lookat, order)
                else:
                    c = rngB.Find(what)
            except Exception:
                c = rngB.Find(what)
        except Exception as e_find:
            _write_log(_dt.now().strftime("%H:%M:%S"), 0, "B列", f"Find失败:{desc}", "", "", "", "error", str(e_find))
            return
        if c is None:
            _write_log(_dt.now().strftime("%H:%M:%S"), 0, "B列", f"未找到:{desc}", "", "", "", "ok", "")
            return
        try:
            firstAddress = c.Address()
        except Exception:
            firstAddress = "?"
        _write_log(_dt.now().strftime("%H:%M:%S"), 0, "B列", f"首个命中:{desc}", "", "", firstAddress, "ok", "")
        while c is not None:
            try:
                val = _get_cell_text(c)
                row_no = c.Row
                if handle_regex_date:
                    for m in re.finditer(r"\[\d{4}/\d{2}/\d{2}\]", val):
                        start_pos = m.start() + 1
                        match_len = m.end() - m.start()
                        format_chars_cell(c, row_no, start_pos, match_len, "日期", color=color, bold=bold, italic=italic)
                else:
                    # 同一单元格中可能存在多个匹配片段，逐个处理
                    start_search = 0
                    while True:
                        idx = val.find(what, start_search)
                        if idx == -1:
                            break
                        format_chars_cell(c, row_no, idx + 1, len(what), desc, color=color, bold=bold, italic=italic)
                        start_search = idx + len(what)
            except Exception as e_cell:
                _write_log(_dt.now().strftime("%H:%M:%S"), 0, _addr(c), f"处理单元格失败:{desc}", "", "", "", "error", str(e_cell))
            try:
                c = rngB.FindNext(c)
                if c is None:
                    break
                try:
                    if c.Address() == firstAddress:
                        break
                except Exception:
                    break
            except Exception:
                break
    # 使用 Find 定位并格式化关键信息
    _do_find_and_format("【突破1w】", "【突破1w】", color=RGB(255, 0, 0), bold=True)
    _do_find_and_format("【个人】", "【个人】", color=RGB(0, 112, 192))
    _do_find_and_format("【与其他老师】", "【与其他老师】", color=RGB(255, 153, 0))
    _do_find_and_format("[", "日期", color=RGB(128, 128, 128), handle_regex_date=True)
    _do_find_and_format("姓名:", "姓名", bold=True)
    _do_find_and_format("定金:", "定金", color=RGB(0, 176, 80), bold=True)
    _do_find_and_format("特殊提成:", "特殊提成", color=RGB(112, 48, 160), bold=True)
    _do_find_and_format("备注:", "备注", color=RGB(153, 102, 51), italic=True)
    # 仅保留错误日志，不输出片段摘要

    # ==========================================
    # 1. 设置标题行 (第1行) 格式
    # ==========================================
    try:
        header_range = sheet.Range("A1:E1")
        header_range.Font.Bold = True
        
        # 标题行底部边框
        borders = header_range.Borders
        borders.Item(xlEdgeBottom).LineStyle = xlContinuous
        borders.Item(xlEdgeBottom).Weight = xlThin
    except Exception as e:
        try:
            _write_log(_dt.now().strftime("%H:%M:%S"), 0, "A1:E1", "标题行格式化异常", "", "", "", "error", str(e))
        except Exception:
            pass

    # ==========================================
    # 2. 遍历数据行，进行格式化
    # ==========================================
    # 减少日志噪音，不输出逐行日志
    processed_count = 0
    for row in range(2, max_row + 1):
        try:
            cell_A = sheet.Range(f"A{row}")
            cell_B = sheet.Range(f"B{row}")
            cell_C = sheet.Range(f"C{row}")
            
            val_A = _get_cell_text(cell_A)
            val_B = _get_cell_text(cell_B)
            try:
                _cv = cell_C.Value2
            except Exception:
                _cv = None
            if _cv is None:
                try:
                    _cv = cell_C.Value
                except Exception:
                    _cv = None
            val_C = "" if _cv is None else str(_cv)
            
            if not val_B.strip() and not val_C.strip():
                continue
                
            processed_count += 1

            # (1) 老师总计行：A 有姓名，B/C 为数值，且 B 不以【或“合计:”开头
            is_teacher_summary = False
            try:
                if val_A.strip() and _is_number_cell(cell_B) and _is_number_cell(cell_C):
                    if not (val_B.startswith("【") or val_B.startswith("合计")):
                        is_teacher_summary = True
            except Exception:
                is_teacher_summary = False
            if is_teacher_summary:
                row_range = sheet.Range(f"A{row}:E{row}")
                try:
                    row_range.Interior.Color = RGB(255, 242, 204)
                except Exception:
                    pass
                
                row_range.Borders.Item(xlEdgeTop).LineStyle = xlContinuous
                row_range.Borders.Item(xlEdgeTop).Weight = xlThin
            else:
                # 非老师首行，清除可能的底色（设为白色）
                try:
                    sheet.Range(f"A{row}:E{row}").Interior.Color = RGB(255, 255, 255)
                except Exception:
                    pass
            
            # (2) 全局汇总行 / 校区小计行
            if (val_B.startswith("【校区汇总】") or 
                val_B.startswith("【特殊校区汇总】") or 
                val_B.startswith("【校区总和") or 
                val_B.startswith("合计:") or 
                val_B.startswith("特殊总计:")):
                
                row_range = sheet.Range(f"B{row}:E{row}")
                row_range.Borders.Item(xlEdgeTop).LineStyle = xlContinuous
                row_range.Borders.Item(xlEdgeTop).Weight = xlThin
                
            # (3) 对 B 列（总成交金额/明细信息）的内容进行分段高亮 (Characters 对象)
            if val_B:
                # 不对【特殊】或【校区】小计行整体加粗，避免过度强调
                pass

        except Exception as e:
            try:
                _write_log(_dt.now().strftime("%H:%M:%S"), row, f"B{row}", "行处理异常", "", "", val_B, "error", str(e))
            except Exception:
                pass
            
    # 完成时输出日志
    print(f"提成明细格式化完成！共处理有效行数: {processed_count}，结构已变得清晰明了。")
if __name__ == "__main__":
    format_sheet()
