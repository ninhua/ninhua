# Python脚本使用指南
金山文档的表格产品中引入了执行 Python 脚本能力，以期为用户提供一种更加灵活、高效的数据处理方式。

**公告栏 📢**
PY脚本在表格&智能表格开放使用已经一年时间，积累了很多用户反馈
我们将在2024年年底基于多维表格推出python脚本
无论您是Python新手，还是资深开发者，让我们一同探索这无限可能吧❣️

## 1. 主要特点
### 1.1 脚本内嵌在文档中
与表格文档数据无缝结合，跟随文档一同分享协作

### 1.2 云端工作
云端编码，云端执行，无需本地开发环境

### 1.3 使用python脚本完成数据分析全链路
#### a. 数据连接
- 支持从工作表、数据表中获取数据写入到表格
- 将两张表以主键列联表，为数据分析提供基础
- 同时还可以利用开源库从第三方应用获取数据，比如利用python获取数据库数据

#### b. 数据清洗
- 在获取数据函数中支持过滤参数，可以实现数据清洗

#### c. 数据可视化
利用丰富的第三方库，轻松实现数据分析可视化
- 数据操作与分析： Pandas、NumPy
- 数据可视化： pyecharts
- 金融数据： akshare、tushare、baostock 等等

#### d. 将结果导入到表格
- python脚本输出的结果可以写入到表格
- python脚本输出的结果也可以导出为图片

## 2. 开始使用
使用 Python脚本编辑器前，请先在金山文档上新建或打开一个已有的智能表格或表格或多维表格文件

|智能表格/表格文件中使用py脚本|多维表格文件中使用py脚本|
|---|---|
|在智能表格/表格文件中顶部信息区，选择效率 > PY脚本<br/> <br/>- 打开PY脚本功能的侧边栏后，可以看到文档内已经存在的Python文件和模板<br/>- 点击新建脚本，创建Python文件，进入Python编辑栏，进行代码编辑<br/>- 开始之前，也可以点击模板示例参考模板示例，了解表格中Python的使用|在多维表格顶部标题栏右侧区域，选择脚本 > PY脚本<br/> <br/>- 打开PY脚本功能弹窗后，可以看到文档内已经存在的Python文件和模板<br/>- 点击新建脚本，创建Python脚本，进入Python编辑器，进行代码编辑<br/>- 开始之前，也可以点击模板示例参考模板示例，了解表格中Python的使用|

## 3. 使用Python访问表格里的数据
金山文档的表格类产品中有工作表ET和数据表DB的区别，不同的表格类型，读取/写入数据要使用的函数是不同的，以下展开说明～

### 3.1 使用python访问工作表里的数据
#### 1. xl() 函数
##### 函数签名
```python
def xl(range: str = "",
        headers: bool = False,
        sheet_name: str | list[str] = "",
        book_url: str = "",
        start_row: int | None = None,
        start_column: int | None = None,
        end_row: int | None = None,
        end_column: int | None = None,
        formula: bool = False) -> __pd.DataFrame | dict[str, __pd.DataFrame]: ...
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|range|str|空字符串|工作表中的选区描述。<br/>默认为工作表中已经使用的区域。|
|headers|bool|False|是否将当前选区第一行处理为表头。|
|sheet_name|str or list|空字符串|选区所在的工作表名称，可为多个。<br/>默认为当前激活的工作表。<br/>如果为None则返回全部工作表数据。|
|book_url|str|空字符串|选区所在的表格文件地址。<br/>必须为金山文档云文档地址。<br/>默认当前表格。|
|start_row|int|None|选区左上单元格的行，从0开始|
|start_column|int|None|选区左上单元格的列，从0开始|
|end_row|int|空值|选区右下单元格的行，从0开始|
|end_column|int|空值|选区右下单元格的列，从0开始|
|formula|bool|False|是否返回单元格内的公式内容|

##### 示例
以下示例会使用到**虚拟的进销存表格**，并假设当前正在打开的是工作表1（激活状态），表格数据均为虚构，仅做示例使用。

###### a. 获取当前工作表（工作表1）中的所有数据，无表头
```python
# 相当于 df = pandas.DataFrame(columns=None, data={全部数据})
df1 = xl()

# 由于无表头，只能按照索引访问 df 中的数据
# 下边这条语句会输出“产品名称”
print(df1[0][0])
```

###### b. 获取当前工作表（工作表1）指定区域数据，带表头
```python
# 相当于 df = pandas.DataFrame(columns=[A1:C1], data=[A2:C5])
df2 = xl("A1:C5", headers=True)

# 可以通过列名来索引 df 中的数据
df2_subset = df[['产品名称', '发货日期']]
```

###### c. 获取指定工作表指定区域数据，带表头
```python
# 相当于 df = pandas.DataFrame(columns=[A1:G1], data=[A2:G10])
df3 = xl("A1:G10", headers=True, sheet_name="工作表2")
```

###### d. 获取其他表格文档指定工作表数据，带表头
```python
df4 = xl(
    range="1:10",
    headers=True,
    sheet_name="工作表3",
    book_url="https://kdocs.cn/l/foo",
)
```

###### e. 获取当前表格中所有工作表数据
```python
# 此时将返回一个 dict[str, pandas.DataFrame] 类型的 ds
# ds 的 key 为工作表名称
ds = xl(
    headers=True,
    sheet_name=None,
)

df5 = ds['工作表1']
```

###### f. 通过行列索引获取当前表格指定数据
```python
df6 = xl(
    start_row=0,
    start_column=1,
)
```

#### 2. write_xl() 函数
通过 write_xl 函数将数据回写到工作表。

##### 函数签名
```python
def write_xl(data: object,
            range: str = "",
            new_sheet: bool = False,
            sheet_name: str = "",
            overfill: bool = True,
            book_url: str = "",
            start_row: int | None = None,
            start_column: int | None = None,
            write_df_index: bool = False) -> None:
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|data|object|必填|要回写到工作表里的数据。<br/>支持的数据类型包括：<br/>Python 基本数据类型；<br/>维度不超过2维的容器类型，如： list 和 tuple；<br/>pandas.DataFrame；<br/>不支持写入图片。|
|range|str|空字符串|工作表中的选区描述。<br/>可以为一个单元格，为要写入数据的选区的左上角。<br/>当new_sheet=True时可以为空，默认为新工作表的A1位置。|
|new_sheet|bool|False|是否将数据写入到新建的工作表中。|
|sheet_name|str|空字符串|写入数据的选区所在的工作表名称。<br/>当 new_sheet=False 时为表格中已经存在的工作表名称。<br/>当 new_sheet=True 时为新建的工作表的名称。|
|overfill|bool|True|当 range 不足以容纳 data 时，是否允许超出部分继续写入。<br/>如果设置为 False 超出 range 的 data 部分会被丢弃。|
|book_url|str|字符串|指定写入的表格文件地址。<br/>必须为金山文档云文档地址。<br/>默认当前表格。|
|start_row|int|空值|选区左上单元格的行，从0开始|
|start_column|int|空值|选区左上单元格的列，从0开始|
|write_df_index|bool|False|是否写入pandas.DataFrame里的index列|

##### 示例
###### a. 删除工作表指定区域数据（结合delete_xl）
```python
# 原始工作表
# +-------+-----+
# | Name  | Age |
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |  2  |
# +-------+-----+
# |  baz  |  3  |
# +-------+-----+

# 删除"B3:B4"区域内的数据
delete_xl(range="B3:B4")

# 删除后的工作表
# +-------+-----+
# | Name  | Age |
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |     |
# +-------+-----+
# |  baz  |     |
# +-------+-----+
```

###### b. 将 pandas.DataFrame 回写到工作表
```python
import pandas as pd

# 构造一个有 columns 的 DataFrame
df = pd.DataFrame({"Name": ["foo", "bar", "baz"], "Age": [1, 2, 3]})

# 将 df 写入到当前工作表的 A1 位置
# 由于 df 中包含 columns 定义
# 最终会写入到 A1:B4 选区
# 相当于第1行是表头，其余3行为数据
# +-------+-----+
# | Name  | Age |
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |  2  |
# +-------+-----+
# |  baz  |  3  |
# +-------+-----+
write_xl(df, "A1")

# 构造一个无 columns 的 DataFrame
df2 = pd.DataFrame([["foo", 1], ["bar", 2], ["baz", 3]])

# 将 df2 写入到当前工作表的 A1 位置
# 由于 df2 中没有 columns（未显式定义，默认使用 pandas.RangeIndex）
# 最终会写入到 A1:B3 选区
# 相当于没有表头，只有3行数据
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |  2  |
# +-------+-----+
# |  baz  |  3  |
# +-------+-----+
write_xl(df2, "A1")

# 也可以单独回写某个 series，行为与只有一个“列”的 DataFrame 一致
write_xl(df['name'], "A1:B1")
```

###### c. 将 list、tuple和set回写到工作表
**一维容器**
```python
# 构造一个有10个元素的 list
l = [i for i in range(10)]

# 将 l 回写到以 A1 开头的一行中
# +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+
# |  0  |  1  |  2  |  3  |  4  |  5  |  6  |  7  |  8  |  9  |
# +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+
write_xl(l, "A1")

# 将 l 回写到当前工作表的 A1:C1 区域
# 即将 l 回写成工作表中的一行
# 但是此时 A1:C1 选区不足以容纳 10 个元素
# 且 overfill=False 截断 l 中的元素
# +-----+-----+-----+
# |  0  |  1  |  2  |
# +-----+-----+-----+
write_xl(l, "A1:C1", overfill=False)

# 将 l 回写到当前工作表的 A1：A10 区域
# 与之前的示例相同，即将 l 回写成工作表中的一列
# +-----+
# |  0  |
# +-----+
# |  1  |
# +-----+
# ...
# +-----+
# |  9  |
# +-----+
write_xl(l, "A1:A10")

# 将 l 回写到当前工作表的 A1:E2 区域
# 即将 l 回写成工作表中2行*5列
# 此时要求 l 的长度必须不大于选区的长度
# 否则无法判断该如何写入数据，导致报错
# +-----+-----+-----+-----+-----+
# |  0  |  1  |  2  |  3  |  4  |
# +-----+-----+-----+-----+-----+
# |  5  |  6  |  7  |  8  |  9  |
# +-----+-----+-----+-----+-----+
write_xl(l, "A1:E2")
```

**二维容器**
```python
# 构造一个二维的 list
data = [["foo", 1], ["bar", 2], ["baz", 3]]

# 将 data 回写到当前工作表的 A1 位置
# 将会在工作表中写入如下数据：
# data 中的每一个子列表，被处理成工作表中的一行
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |  2  |
# +-------+-----+
# |  baz  |  3  |
# +-------+-----+
write_xl(data, "A1")
```

#### 3. delete_xl() 函数
通过 delete_xl 函数对工作表数据进行删除操作。

##### 函数签名
```python
def delete_xl(range: str = "",
            sheet_name: str | list[str] = '',
            book_url: str | None = '',
            entire_row: bool = False,
            entire_column: bool = False,
            xl_shift_to_left: bool = False,
            start_row: int | None = None,
            start_column: int | None = None,
            drop_sheet: bool = False):
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|range|str|空字符串|工作表中的选区描述。|
|sheet_name|str|list[str]|空字符串|写入数据的选区所在的工作表名称。|
|book_url|str|字符串|指定写入的表格文件地址。<br/>必须为金山文档云文档地址。<br/>默认当前表格。|
|entire_row|bool|False|是否删除整行|
|entire_column|bool|False|是否删除整列|
|xl_shift_to_left|bool|False|是否向左合并，如果为 False 则向上合并|
|start_row|int|空值|工作表中的起始行（从0开始），如果不传start_column则删除整行|
|start_column|int|空值|工作表中的起始列（从0开始），如果不传start_row则删除整列|
|drop_sheet|bool|False|是否删除整个工作表|

##### 示例
###### a. 删除工作表某个范围的数据
```python
# 原始工作表
# +-------+-----+
# | Name  | Age |
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |  2  |
# +-------+-----+
# |  baz  |  3  |
# +-------+-----+

# 删除"B3:B4"区域内的数据
delete_xl(range="B3:B4")

# 删除后的工作表
# +-------+-----+
# | Name  | Age |
# +-------+-----+
# |  foo  |  1  |
# +-------+-----+
# |  bar  |     |
# +-------+-----+
# |  baz  |     |
# +-------+-----+
```

###### b. 删除某行或某列数据
```python
# 示例同a，可结合entire_row/entire_column参数实现整行/整列删除
```

###### c. 删除整个工作表
```python
delete_xl(sheet_name="sh1", drop_sheet=True)
```

### 3.2 使用python访问数据表里的数据
> **注意**：由于数据表中的类型并不能简单使用 pandas.DataFrame 来承载，因此对数据表读写的支持目前还不完善。

#### 1. 数据表中的字段类型
不同于传统的表格产品，数据表中的每个字段，都是有类型的，**可更新字段类型**如下：
|字段类型|类型名称|值类型|说明|
|---|---|---|---|
|MultiLineText|文本|string||
|Date|日期|string||
|Time|时间|string||
|Number|数值|numeric||
|Currency|货币|numeric||
|Percentage|百分比|numeric||
|ID|身份证|string||
|Phone|电话|string||
|Email|电子邮箱|string||
|URL|超链接|object|不支持通过 Python 更新|
|Checkbox|复选框|boolean||
|SingleSelect|单选项|object|不支持通过 Python 更新|
|MultipleSelect|多选项|object|不支持通过 Python 更新|
|Rating|等级|numeric|会被降级成 Number 类型|
|Complete|进度条|numeric||
|Contact|联系人|object|不支持通过 Python 更新|
|Attachment|附件|object|不支持通过 Python 更新|
|Link|关联|object|不支持通过 Python 更新|
|Note|富文本|object|不支持通过 Python 更新|
|Address|地址|object|不支持通过 Python 更新|
|Cascade|级联|object|不支持通过 Python 更新|

**自动类型（系统自动填充，不支持外部更新）**：
|字段类型|类型名称|
|---|---|
|AutoNumber|编号|
|CreatedBy|创建者|
|CreatedTime|创建时间|
|LastModifiedBy|最后修改者|
|LastModifiedTime|最后修改时间|
|Formula|公式|
|Lookup|引用|

#### 2. dbt() 函数
使用dbt()函数读取数据表中的数据。

##### 函数签名
```python
def dbt(field: str | list[str] = None,
        sheet_name: str | list[str] = '',
        book_url: str = '') -> __pd.DataFrame | dict[str, __pd.DataFrame,
        condition: dict = {}]:
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|field|str or list|None|要返回的字段列表。<br/>默认为None，表示返回所有字段。|
|sheet_name|str or list|空字符串|字段所在的数据表名称，可为多个。<br/>默认为当前激活的数据表。<br/>如果为None则返回全部数据表数据。|
|book_url|str|空字符串|字段所在的表格文件地址。<br/>必须为金山文档云文档地址。<br/>默认当前表格。|
|condition|dict|{}|过滤条件，细节参考 附件1：dbt 函数筛选记录说明|

> **注意**：dbt() 函数返回的 pandas.DataFrame.index 中包含每一条记录的 ID，供更新数据表使用时使用。

##### 示例
以下示例会使用到**虚拟的进销存数据表**，并假设当前正在打开的是数据表1，表格数据均为虚构，仅做示例使用。

###### a. 读取当前数据表指定字段
```python
# 返回数据表1中的字段名为产品名称和库存数量的记录，表头为字段名
# 返回的数据类似下表所示
#  其中 B，C，D 为 Index 中保存的记录 ID
# +-----+-------------+----------+
# |     |   产品名称   |  库存数量  |
# +-----+-------------+----------+
# |  B  |  iPhone 12  |   100    |
# +-----+-------------+----------+
# |  C  | MacBook Pro |   175    |
# +-----+-------------+----------+
# |  D  | iPad Air 4  |   173    |
# +-----+-------------+----------+
df = dbt(field=['产品名称', '库存数量'])
```

###### b. 读取当前数据表中多个数据表的所有记录
```python
# 此时返回的是一个包括两个 DataFrame 的 dict
ds = dbt(sheet_name=['数据表1', '数据表2'])
df1 = ds['数据表1']
df2 = ds['数据表2']
```

###### c. 读取其它文档中的全部数据表记录
```python
# 此时返回的是一个包括多个 DataFrame 的 dict
ds = dbt(sheet_name=None, book_url="https://www.kdocs.cn/l/bar")
```

#### 3. insert_dbt() 函数
使用insert_dbt()函数向数据表中写入新记录。

##### 函数签名
```python
def insert_dbt(data: dict[str, any] | list[dict[str, any]] | __pd.DataFrame,
                sheet_name: str = '',
                new_sheet: bool = False) -> None:
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|data|object|必填|要回写到数据表里的数据。<br/>支持的数据类型包括：<br/>dict[str, any]包含记录名称和值的 dict；<br/>维度不超过2维的 list 类型；<br/>pandas.DataFrame；<br/>不支持写入附件等复杂类型。|
|sheet_name|str|空字符串|写入数据的选区所在的数据表名称。<br/>当 new_sheet=False 时为表格中已经存在的数据表名称。<br/>当 new_sheet=True 时为新建的数据表的名称。|
|new_sheet|bool|False|是否将数据写入到新建的数据表中。|

> **提示**：建议直接使用 dbt() 函数返回的 DataFrame，进行所需要的处理后，回写数据表。

##### 示例
```python
# 读取指定字段数据
df = dbt(field=['产品名称', '库存数量'])

# 将 df 中的数据写入到新的数据表2中
insert_dbt(df, sheet_name="数据表2", new_sheet=True)

# 向数据表2中，新增一条记录
insert_dbt({"产品名称": "iPad Air 5", "库存数量": 100 }, sheet_name="数据表2")

# 向数据表2中，新增两条记录
insert_dbt([{"产品名称": "Mac mini M2"}, {"产品名称": "Mac mini M2 Pro"}] , sheet_name="数据表2")
```

#### 4. update_dbt() 函数
使用update_dbt()函数更新数据表中记录

##### 函数签名
```python
def update_dbt(data: dict[str, any] | list[dict[str, any]] | __pd.DataFrame,
                sheet_name: str = '') -> None:
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|data|object|必填|要回写到数据表里的数据。<br/>支持的数据类型包括：<br/>dict[str, any]包含记录ID、名称和值的 dict；<br/>维度不超过2维的 list 类型；<br/>pandas.DataFrame；<br/>不支持写入附件等复杂类型。|
|sheet_name|str|空字符串|写入数据的选区所在的数据表名称。<br/>当 new_sheet=False 时为表格中已经存在的数据表名称。<br/>当 new_sheet=True 时为新建的数据表的名称。|

##### 示例
```python
# 读取指定字段数据
df = dbt(field=['产品名称', '库存数量'])

# 修改 df 中的数据，并更新数据表中的记录
df['库存数量'] = df['库存数量'] * 2
update_dbt(df)

# 单独修改数据表1中的记录
# 其中包括ID字段 _rid 值为对应的 Index 中的值
update_dbt({"_rid": "B", "产品名称": "iPhone 12 Pro"})

# 更新多条记录的值
update_dbt([{"_rid": "C", "产品名称": "MacBook Pro M1"}, {"_rid": "D", "库存数量": 200}])
```

#### 5. delete_dbt() 函数
使用delete_dbt()函数删除数据表中的数据。

##### 函数签名
```python
def dbt(sheet_name: str | list[str] = '',
        book_url: str = '') -> __pd.DataFrame | dict[str, __pd.DataFrame,
        condition: dict = {}]:
```

##### 参数列表
|参数|类型|默认值|说明|
|---|---|---|---|
|sheet_name|str or list|空字符串|字段所在的数据表名称，可为多个。<br/>默认为当前激活的数据表。<br/>如果为None则返回全部数据表数据。|
|book_url|str|空字符串|字段所在的表格文件地址。<br/>必须为金山文档云文档地址。<br/>默认当前表格。|
|condition|dict|{}|过滤条件，细节参考 附件1：dbt 函数筛选记录说明|

##### 示例代码
以下示例使用**虚拟的小费信息数据表**，数据均为虚构，仅做示例使用。

###### a. 删除整表数据
```python
delete_dbt(sheet_name=["数据表"])
```

###### b. 根据条件删除数据
```python
delete_dbt(
  sheet_name=["小费数据"], 
  condition={
    "mode": "AND", 
    "criteria": [ 
        {
            "field": "食物",
            "op": "Intersected",
            "values": [ 
                "炸蘑菇"
            ]
        }
    ]
})
```

## 4. 内置的第三方库
金山文档Python脚本环境内置了丰富的第三方库，覆盖数据处理、可视化、网络请求、金融分析、自然语言处理等多个场景，以下为主要库说明及基础用法：

### pandas
开源的数据分析和数据处理库，基于NumPy构建，提供高性能的数据结构和分析工具，是Python数据处理的核心库。

### requests
Python的HTTP客户端库，支持发送GET/POST/PUT/DELETE等各类HTTP请求，简洁易用，适用于网络数据爬取和接口调用。

### akshare
开源金融数据接口库，支持股票、期货、基金、债券、外汇等金融数据的采集、清洗和下载，适配金融数据分析场景。

### astropy
天文学数据处理和分析库，支持天文学数据的操作、坐标系转换、单位转换等。

### baostock
证券数据服务平台，返回数据多为pandas DataFrame格式，适配金融量化分析。

### bs4（Beautiful Soup）
HTML/XML文档解析库，提供简单的导航、搜索和修改解析树的方式，适用于网页数据提取。

### Cartopy
地理空间数据处理库，基于PROJ.4、NumPy和Shapely，适配Matplotlib生成高质量地图和地理空间分析图表。

### imbalanced-learn
解决数据不平衡问题的库，适用于分类任务中少数类样本识别能力提升。

### IPython
Python交互式计算环境扩展库，提升代码编写、测试和调试的效率，是数据科学和机器学习的常用工具。

### matplotlib
Python经典绘图库，支持线图、散点图、柱状图、3D图等各类图表绘制，广泛应用于数据可视化。

### networkx
复杂网络创建、操作和分析库，提供丰富的网络算法和可视化工具，适用于网络结构研究。

### nltk（Natural Language Toolkit）
自然语言处理库，提供文本处理、分析的工具和数据集，适配NLP基础任务。

### numpy
Python科学计算核心库，提供高性能的多维数组和数组操作函数，是其他数据科学库的基础。

### pyecharts
基于Echarts的交互式可视化库，支持折线图、柱状图、饼图等多种图表，可导出HTML/PDF，适配数据可视化展示。

### pymysql
Python操作MySQL数据库的库，提供Python与MySQL的交互接口，适用于数据库数据的读写。

### pywavelets
小波变换库，支持图像、音频、信号的小波变换、去噪、压缩等操作，提供多种小波基函数。

### scikit-image
数字图片处理库，基于NumPy，扩展了scipy.ndimage，支持图像缩放、旋转、边缘检测、形态学操作等。

### scikit-learn
数据挖掘和数据分析工具库，支持分类、回归、聚类、降维、模型选择和数据预处理，是机器学习入门和实战的核心库。

### scipy
基于NumPy的开源科学计算库，提供高级的数学、科学和工程计算功能，包含多个专业计算模块。

### seaborn
基于matplotlib的高级数据可视化库，提供更美观的统计图表，支持交互式作图。

### statsmodels
统计建模和计量经济学库，提供丰富的统计模型，适用于数据分析、探索性分析和统计推断。

### sympy
Python符号计算库，支持符号代数、微积分、线性代数等精确计算，适用于数学推导和建模。

### tushare
金融数据接口库，专注于中国金融市场数据，提供股票、指数、基金、期货等数据，适配国内金融分析。

### qrcode
二维码生成库，支持自定义二维码大小、颜色、纠错级别，可添加logo，基础用法：
```python
import qrcode

# 生成二维码
qr = qrcode.QRCode(
    version=1,
    error_correction=qrcode.constants.ERROR_CORRECT_L,
    box_size=10,
    border=4,
)
qr.add_data('https://www.baidu.com')
qr.make(fit=True)

img = qr.make_image(fill_color="black", back_color="white")
img.show()
```

### jionlp
中文NLP工具包，提供文本清洗、实体识别、地址解析、时间解析等功能，即装即用，基础用法：
```python
import jionlp as jio

text = '有疑问请联系张小姐18340234920，或拨打(028)58291283。'
phones = jio.remove_phone_number(text)
```

### jieba
中文分词核心库，支持精确模式、全模式、搜索引擎模式，支持自定义词典和关键词提取，基础用法：
```python
import jieba

seg_list = jieba.cut("我来到北京清华大学", cut_all=True)
print("Full Mode: " + "/ ".join(seg_list))  # 全模式

seg_list = jieba.cut("我来到北京清华大学", cut_all=False)
print("Default Mode: " + "/ ".join(seg_list))  # 精确模式

seg_list = jieba.cut("他来到了网易杭研大厦")  # 默认是精确模式
print(", ".join(seg_list))

seg_list = jieba.cut_for_search("小明硕士毕业于中国科学院计算所，后在日本京都大学深造")  # 搜索引擎模式
print(", ".join(seg_list))
```

### faker
假数据生成库，支持生成姓名、地址、电话、邮箱等各类虚拟数据，适用于开发测试和演示，基础用法：
```python
from faker import Faker

fake = Faker()

print(f"Name: {fake.name()}")
print(f"Address: {fake.address()}")
print(f"Text: {fake.text()}")
```

### pypinyin
汉字转拼音库，支持带声调、数字声调、无声调等多种风格，处理多音字，支持自定义词库，基础用法：
```python
from pypinyin import pinyin

print(pinyin('中心'))
```

### polars
高性能数据处理库，Rust编写+Python接口，类似pandas但性能更优，支持惰性计算、并行处理，适用于大规模数据处理，基础用法：
```python
import polars as pl

# 创建一个简单的DataFrame
df = pl.DataFrame({
      "A": [1, 2, 3, 4],
      "B": [5, 6, 7, 8]
})

# 查看DataFrame
print(df)

# 选择列
print(df.select(["A", "B"]))

# 过滤行
print(df.filter(pl.col("A") > 2))

# 排序
print(df.sort(by="A"))

# 聚合
print(df.group_by("A").agg(pl.col("B").mean()))
```

---

# 附件1：dbt 函数筛选记录说明
在 dbt 函数中，通过`condition`参数对数据表数据进行精准筛选，以下为详细使用规则：

## 1. condition参数格式
```python
{
    "mode": "AND", # 选填。表示各筛选条件之间的逻辑关系。只能是"AND"或"OR"。缺省值为"AND"
    "criteria": [ # 结构体内必填。包含筛选条件的数组。每个字段上只能有一个筛选条件
        {
            "field": "名称", # 必填。根据 preferId 与否，需要填入字段名或字段id
            "op": "Intersected", # 必填。表示具体的筛选规则，见下文
            "values": [ # 必填。表示筛选规则中的值。数组形式。
                "多维表", # 值为字符串时表示文本匹配
                "12345"
            ]
        },
        {
            "field": "数量",
            "op": "greager",
            "values": [
                "1"
            ]
        }
    ]
}
```

### 重要注意事项
1. `mode`值**必须大写**，否则会触发错误；
2. `values`必须为**数组格式**，传`["多维表"]`等效于`[{ type: 'Text', value: '多维表' }]`，未指定类型时默认补充`Text`类型；
3. 复选框字段筛选：`values: ['0']`代表**否**，`values: ['1']`代表**是**。

## 2. 筛选条件 op 参数说明
`op`参数指定具体的筛选规则，各规则及`values`数组使用限制如下：
|op值|含义|values数组元素数限制|
|---|---|---|
|Equals|等于|最多1个|
|NotEqu|不等于|最多1个|
|Greater|大于|最多1个|
|GreaterEqu|大于等于|最多1个|
|Less|小于|最多1个|
|LessEqu|小于等于|最多1个|
|GreaterEquAndLessEqu|介于（取等）|最多2个|
|LessOrGreater|介于（不取等）|最多2个|
|BeginWith|开头是|最多1个|
|EndWith|结尾是|最多1个|
|Contains|包含|最多1个|
|NotContains|不包含|最多1个|
|Intersected|指定值|最多65535个|
|Empty|为空|0个（不允许填写）|
|NotEmpty|不为空|0个（不允许填写）|

> 注：values[]数组内的元素为字符串时，表示文本匹配；当元素数超过对应阈值时，该筛选规则将失效。

### 特殊字段筛选示例（货币类型）
使用`Intersected`筛选货币类型列时，`values`中需**带上货币符号**：
```python
{
    "mode": "AND",
    "criteria": [{
        "field": "货币列",
        "op": "Intersected",
        "values": [
            "$16.99"
        ]
    }]
}
```

## 3. 日期的动态筛选
支持对日期字段进行**动态时间筛选**，此时`values[]`内的元素需为**结构体形式**，且必须指定`type: "DynamicSimple"`。

### 基本格式
```python
condition = {
            "mode": "AND",
            "criteria": [
                {
                    "field": "日期",
                    "op": "Equals",
                    "values": [
                        {
                            "dynamicType": "lastMonth",
                            "type": "DynamicSimple"
                        }
                    ]
                }
            ]
        }
```
上述示例表示筛选**日期等于上一个月**的数据。

### dynamicType 取值规则
1. 当`op`为`Equals`时，`dynamicType`支持以下值（**大小写不敏感**）：
   - today：今天
   - yesterday：昨天
   - tomorrow：明天
   - last7Days：最近7天
   - last30Days：最近30天
   - thisWeek：本周
   - lastWeek：上周
   - nextWeek：下周
   - thisMonth：本月
   - lastMonth：上月
   - nextMonth：次月

2. 当`op`为`Greater`或`Less`时，`dynamicType`**仅支持**：yesterday、today、tomorrow。

---

# 附件2：PY脚本编辑器公网IP地址
金山文档PY脚本编辑器的公网IP白名单包含**CIDR格式**和**纯IP格式**，如下所示：

## 白名单CIDR的形式
1. 101.201.253.202/32
2. 110.43.90.21/32
3. 110.43.90.22/31
4. 110.43.90.24/31
5. 114.112.66.4/30
6. 114.112.66.8/32
7. 140.210.67.133/32
8. 140.210.67.134/31
9. 140.210.67.136/30
10. 140.210.67.140/32
11. 110.43.67.132/30
12. 110.43.67.244/30

## 白名单IP的形式
1. 101.201.253.202
2. 110.43.90.21
3. 110.43.90.22
4. 110.43.90.23
5. 110.43.90.24
6. 110.43.90.25
7. 114.112.66.4
8. 114.112.66.5
9. 114.112.66.6
10. 114.112.66.7
11. 114.112.66.8
12. 140.210.67.133
13. 140.210.67.134
14. 140.210.67.135
15. 140.210.67.136
16. 140.210.67.137
17. 140.210.67.138
18. 140.210.67.139
19. 140.210.67.140
20. 110.43.67.132
21. 110.43.67.133
22. 110.43.67.134
23. 110.43.67.135
24. 110.43.67.244
25. 110.43.67.245
26. 110.43.67.246
27. 110.43.67.247