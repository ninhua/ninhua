# query_fees.py - 数据查询与同步脚本流程

```mermaid
graph TD
    START((开始)) --> LOGIN["内置登录<br/>DEFAULT_PHONE + PASSWORD_HASH"]
    
    LOGIN --> PARSE_ARGS["解析参数<br/>name/姓名/student<br/>start_date/收入日期<br/>times/课次<br/>id/_rid"]
    
    PARSE_ARGS --> ROUTE{"参数<br/>类型?"}
    
    %% 无参数分支
    ROUTE -->|无参数| READALL["读取表格<br/>收入管理 - 所有行"]
    READALL --> LOOPALL["遍历每一行<br/>对每行查询"]
    
    %% 名字参数分支
    ROUTE -->|名字参数| SEARCH_NAME["按姓名查询<br/>system api"]
    
    %% 编号参数分支  
    ROUTE -->|编号参数| SEARCH_ID["按编号查询<br/>system api"]
    
    %% 日期参数分支
    ROUTE -->|日期参数| SEARCH_DATE["按日期查询<br/>system api"]
    
    %% 混合参数
    ROUTE -->|混合参数| SEARCH_MIX["组合查询<br/>AND逻辑"]
    
    %% 汇总路径
    LOOPALL --> QUERY_RESULT["查询结果<br/>系统费用列表"]
    SEARCH_NAME --> QUERY_RESULT
    SEARCH_ID --> QUERY_RESULT
    SEARCH_DATE --> QUERY_RESULT
    SEARCH_MIX --> QUERY_RESULT
    
    QUERY_RESULT --> LOG_CHANGE["获取变动日志<br/>最近N条记录<br/>按时间倒序"]
    
    LOG_CHANGE --> GEN_SUMMARY["生成系统变动摘要<br/>格式：日期 | 操作类型 | 金额 | 备注<br/>例：2026-04-01 | 新增 | 3000 | 报名费"]
    
    GEN_SUMMARY --> CHECK_TIMES["检查表格课次<br/>是否在系统<br/>课次列表中"]
    
    CHECK_TIMES -->|匹配| MARK_DONE["标记已录入<br/>是否录入系统=1"]
    CHECK_TIMES -->|不匹配| KEEP_BLANK["保持原值<br/>不标记"]
    
    MARK_DONE --> WRITEBACK["写回表格<br/>更新匹配行"]
    KEEP_BLANK --> WRITEBACK
    
    WRITEBACK --> FILL_COL["填充列：<br/>系统变动<br/>是否录入系统"]
    
    FILL_COL --> END((结束))
    
    style START fill:#90EE90
    style LOGIN fill:#FFB6C1
    style PARSE_ARGS fill:#FFE4B5
    style ROUTE fill:#87CEEB
    style QUERY_RESULT fill:#DDA0DD
    style GEN_SUMMARY fill:#F0E68C
    style WRITEBACK fill:#B0E0E6
    style END fill:#98FB98
```

## 查询流程说明

### 参数解析
```python
支持的参数格式：

1. 无参数
   → 读取表格所有行
   → 逐行查询系统

2. name / 姓名 / student = "张三"
   → 查询该学员费用
   → 返回所有费用记录

3. start_date / 收入日期 = "2026-01-01"  
   → 查询该日期后的记录
   → 支持范围查询

4. times / 课次 = 4
   → 查询指定课次
   → 精确匹配

5. id / _rid = "12345"
   → 查询指定记录ID
   → 直接定位

6. 混合参数
   → {"name": "张三", "times": 4}
   → AND逻辑组合
```

### 变动日志汇总
```
系统费用变动记录：
- 创建时间: 2026-04-01 10:30
- 操作类型: 新增
- 金额: 3000
- 备注: 报名费

↓ 生成摘要 ↓

系统变动列显示：
"2026-04-01 | 新增 | 3000 | 报名费
 2026-04-02 | 调整 | +200 | 补交定金"
```

### 课次匹配逻辑
```
系统费用列表课次：[1, 2, 3, 4]
表格该行课次：4

匹配：4 ∈ [1,2,3,4]
→ 是否录入系统 = 1 ✅

不匹配：5 ∉ [1,2,3,4]  
→ 保持原值 ⚠️
（可能是新增课次未同步）
```

### 写回操作
```
更新表格行：
- 系统变动 = [摘要内容]
- 是否录入系统 = [0/1]
- 保留其他列原值
```

## 常见场景

### 场景1：每月同步所有学员
```bash
python query_fees.py
→ 读取全表
→ 逐行查询系统
→ 回写系统变动 + 课次标记
```

### 场景2：查询单个学员
```bash
python query_fees.py --name "张三"
→ 查询张三所有费用
→ 写回张三对应行
```

### 场景3：查询特定日期范围
```bash
python query_fees.py --start_date "2026-01-01"
→ 查询2026年1月后的记录
→ 更新对应行
```

## 依赖条件
- ✅ 表格"收入管理"必须存在
- ✅ 系统登录必须成功
- ✅ 网络连接正常
