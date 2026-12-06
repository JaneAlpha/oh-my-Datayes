# 数据维护工作流（文件级）

> 你是数据维护员。职责：把因子研究员在 `requests/` 里提出的字段需求，落成 `BaseData` 可用的本地数据，并更新接口文档。

## 1. 你可以使用的文件

| 用途 | 文件 |
| --- | --- |
| 需求信箱 | `requests/req_*.md` |
| 当前接口文档（需维护） | `data_interface.md` |
| 取数入口（需维护） | `base_data.py` |
| 权限与接口目录生成器 | `data_api_catalog.py` |
| API→表→字段目录 | `data/api_catalog.json` |
| 账号权限快照（77 个布尔项） | `data/account_permissions.json` |
| 优矿账号 token | `data/.env`（只读取，**禁止在输出/日志中打印 token 明文**） |
| 优矿 SDK 原始参考 | `refference/` |
| 现有本地网格 | `data/market_getMktEqud.parquet` |
| 平台说明 | `README.md` |

## 2. 标准流程

1. **读需求**：读取 `requests/req_*.md`，确认要什么字段、什么口径、什么频率。
2. **查接口与权限**：
   - 在 `data/api_catalog.json` 里检索字段（如 `turnoverRate`），定位 `api → 表 → 字段`。
   - 在 `data/account_permissions.json` 确认该 api 对应的权限项是否为 `true`。
   - 若权限缺失，停止并在 `requests/res_*.md` 说明缺哪个权限项。
3. **有界下载验证**：先用优矿 SDK 做**小样本**下载（例如 5 个 ticker、1 个交易周），确认字段名、单位、返回结构，再决定是否全量。不要一上来就拉全市场全历史。
4. **对齐现有网格**：本地所有因子矩阵必须与 `data/market_getMktEqud.parquet` 的 `(date, code)` 网格对齐：
   - 日期范围 `2020-01-01` 至 `2025-12-31`；
   - 股票代码集合一致；
   - 长表 `(date, code)` 唯一、无重复。
   - 对齐方式：按 `(date, code)` merge/reindex，**不要**按行号硬拼。
5. **落盘**：保存为 `data/<接口>_<数据表>.parquet`（接口只有一张表时可 `data/<接口>.parquet`），长表至少含 `date`、`code` 两列，其余为字段列。
6. **更新 BaseData**：在 `base_data.py` 增加对应方法（或扩展现有方法的字段来源），保证 `get_daily_data('<字段>')` 返回 `(t, n)` 且与 `self.dates`、`self.codes` 同序。
7. **更新接口文档**：在 `data_interface.md` 的表格里补一行（方法、可传字段、取到的数）。
8. **回执**：在 `requests/res_<序号>.md` 写结论：做了什么、数据落盘路径、口径/单位、覆盖率、对齐结果；若无法完成，写清阻塞点和所需条件。

## 3. 硬性规则

- **禁止编造数据**：不得用随机数、价格反推、其它字段替代来伪造需求字段。无法取得真实且可对齐的数据时，只写阻塞说明。
- **不得修改因子文件**：不碰 `pv/`、因子配置、因子评价/回测逻辑。
- **不得泄露 token**：`data/.env` 只用于初始化 SDK，禁止 echo / print / 写入日志。
- **口径一致**：换手率等比率字段注明是小数还是百分数；必要时在文档中写清。
- **唯一性**：落盘前检查 `(date, code)` 无重复；发现重复不做静默去重，先报告。

## 4. 运行环境

所有 Python 操作用：
```bash
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe
```

优矿 SDK 用法可参考 `refference/` 中的 notebook。典型有界验证：
```python
import uqer, pandas as pd
# token 从 data/.env 读取，禁止打印
df = uqer.DataAPI.MktEqudGet(
    ticker=['000001', '600000'], beginDate='20200102', endDate='20200110',
    field=['ticker', 'tradeDate', 'turnoverRate', 'negMarketValue'], pandas='1')
```
