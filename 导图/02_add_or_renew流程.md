# add_or_renew.py - 新增/续费脚本流程

```mermaid
graph TD
    START((开始)) --> LOGIN["内置登录<br/>DEFAULT_PHONE + PASSWORD_HASH"]
    
    LOGIN --> READTABLE["读取表格<br/>收入管理"]
    READTABLE --> ROUTE{"检查新/老生<br/>字段"}
    
    %% 新生流程
    ROUTE -->|新生| CHECK_ARCHIVE["检查学员档案<br/>是否存在"]
    CHECK_ARCHIVE -->|不存在| NEEDPHONE{"有电话<br/>号码?"}
    NEEDPHONE -->|是| CREATE_ARCHIVE["创建学员档案<br/>new api call"]
    NEEDPHONE -->|否| SKIP1["⚠️ 跳过<br/>缺少手机号"]
    CREATE_ARCHIVE --> ADD_FEE1["新增费用记录<br/>to system"]
    
    CHECK_ARCHIVE -->|存在| CHECK_FEE["检查是否有<br/>匹配费用"]
    CHECK_FEE -->|有| SKIP2["标记为已处理<br/>is_recorded=1"]
    CHECK_FEE -->|无| ADD_FEE2["新增费用记录<br/>to system"]
    
    %% 老生流程
    ROUTE -->|老生| QUERY_FEE["查询系统<br/>费用列表"]
    QUERY_FEE --> CHECK_DUP["检查区间内<br/>是否有重复课次"]
    CHECK_DUP -->|有| SKIP3["标记重复<br/>is_recorded=1"]
    CHECK_DUP -->|无| MATCH_NAME["按费用名称<br/>匹配系统"]
    
    MATCH_NAME -->|匹配成功| RENEW["续费处理<br/>renew api"]
    MATCH_NAME -->|未匹配| ADD_FEE3["新增费用<br/>add api"]
    
    %% 汇总
    ADD_FEE1 --> RECORD1["写回系统变动<br/>write back"]
    ADD_FEE2 --> RECORD1
    SKIP1 --> RECORD1
    SKIP2 --> RECORD1
    ADD_FEE3 --> RECORD1
    RENEW --> RECORD1
    SKIP3 --> RECORD1
    
    RECORD1 --> UPDATE["更新表格<br/>是否录入系统=1<br/>系统变动=新ID"]
    UPDATE --> END((结束))
    
    style START fill:#90EE90
    style LOGIN fill:#FFB6C1
    style EndRoute fill:#87CEEB
    style RECORD1 fill:#DDA0DD
    style UPDATE fill:#F0E68C
    style END fill:#98FB98
    style SKIP1 fill:#FFA07A
    style SKIP2 fill:#FFA07A
    style SKIP3 fill:#FFA07A
```

## 处理流程说明

### 新生分支
1. **检查档案** → 不存在则需要电话号码
2. **创建档案** → 调用系统API
3. **新增费用** → 添加到系统

### 老生分支
1. **查询现有费用** → 获取费用列表
2. **检查重复** → 同课次已录入则标记
3. **名称匹配** → 决定续费还是新增

### 写回操作
- ✅ 设置"是否录入系统 = 1"
- ✅ 记录"系统变动"（新费用ID等）
- ✅ 保存回表格

## 关键依赖
- 新生必须有电话号码
- 老生需要费用名称用于匹配
- 所有操作都需要系统登录
