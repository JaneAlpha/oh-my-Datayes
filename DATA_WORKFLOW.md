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
   - 日期范围 `2019-11-01` 至 `2023-12-29`（1013 个真实交易日）；
   - 股票代码集合一致；
   - 长表 `(date, code)` 唯一、无重复。
   - 对齐方式：按 `(date, code)` merge/reindex，**不要**按行号硬拼。
5. **落盘**：保存为 `data/<接口>_<数据表>.parquet`（接口只有一张表时可 `data/<接口>.parquet`），长表至少含 `date`、`code` 两列，其余为字段列。
6. **更新 BaseData**：在 `base_data.py` 增加对应方法（或扩展现有方法的字段来源），保证 `get_daily_data('<字段>')` 返回 `(t, n)` 且与 `self.dates`、`self.codes` 同序。
7. **更新接口文档**：在 `data_interface.md` 的表格里补一行（方法、可传字段、取到的数）。
8. **回执**：在 `requests/res_<序号>.md` 写结论：做了什么、数据落盘路径、口径/单位、覆盖率、对齐结果；若无法完成，写清阻塞点和所需条件。

## 3. 硬性规则

- **本项目禁止任何合成/模拟数据**：不得用随机数、价格反推、其它字段替代、占位网格等方式生成数据；一旦发现模拟数据（`fixture_*`、合成 parquet、测试用假值等）必须立即清理。`data_interface.md` 中列出的每个字段都必须来自真实行情下载。无法取得真实数据时，只写阻塞说明，不得用模拟数据顶替。
- **不得修改因子文件**：不碰 `pv/`、因子配置、因子评价/回测逻辑。
- **不得泄露 token**：`data/.env` 只用于初始化 SDK，禁止 echo / print / 写入日志。
- **口径一致**：换手率等比率字段注明是小数还是百分数；必要时在文档中写清。
- **唯一性**：落盘前检查 `(date, code)` 无重复；发现重复不做静默去重，先报告。

## 4. 运行环境

所有 Python 操作用：
```bash
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe
```

优矿 SDK 用法可参考 `refference/` 中的 notebook。token 从 `data/.env` 读取，禁止打印。

### 4.1 全市场真实行情下载配方（已实测）

- `market/getMktEqud` 的**真实字段名**（只认这些，其它名字会被静默丢弃）：
  `ticker, tradeDate, openPrice, highestPrice, lowestPrice, closePrice, turnoverVol, turnoverValue, turnoverRate, negMarketValue, secID, ...`
- **按交易日批量取全市场**（`beginDate/endDate` 不传 ticker 会报参数错误，不能用）：
  ```python
  import uqer
  # 1) 真实交易日历（上交所）
  cal = uqer.DataAPI.TradeCalGet(exchangeCD='XSHG', beginDate='20191101',
                                 endDate='20231231', isOpen='1',
                                 field=['calendarDate', 'isOpen'], pandas='1')
  days = list(cal.loc[cal['isOpen'] == 1, 'calendarDate'])
  # 2) 每 ≤20 个交易日取一次全市场
  f = ['ticker','tradeDate','openPrice','highestPrice','lowestPrice','closePrice',
       'turnoverVol','turnoverRate','negMarketValue']
  parts = []
  for i in range(0, len(days), 20):
      parts.append(uqer.DataAPI.MktEqudGet(tradeDate=days[i:i+20], field=f, pandas='1'))
  df = pd.concat(parts, ignore_index=True)
  ```
- 落盘前统一列名：`openPrice→open, highestPrice→high, lowestPrice→low, closePrice→close, turnoverVol→volume, turnoverRate→turnover`，再加 `date=tradeDate`、`code=ticker`。
- 必须校验：`(date, code)` 唯一、`close/open/high/low/volume/turnover` 非空覆盖率、日期范围与股票数，并写进 `res_*.md`。

### 4.2 指数行情（回测基准）下载配方（已实测）

- 接口：`market/getMktIdxd`，SDK 函数 `MktIdxdGet(ticker, beginDate, endDate, field, pandas)`。
- **指数 ticker 是 6 位纯数字**（不带 `.XSHG` 后缀），如 `000300`；带后缀会返回 0 行。
- `beginDate/endDate` 对指数可用（`YYYY-MM-DD` 或 `YYYYMMDD` 均可），单次可拉全区间。
  ```python
  f = ['ticker','tradeDate','openIndex','highestIndex','lowestIndex','closeIndex',
       'preCloseIndex','turnoverVol','turnoverValue','CHGPct']
  INDICES = ['000300','000905','000852','000985','000001','000016','399006','399001']
  parts = [uqer.DataAPI.MktIdxdGet(ticker=c, beginDate='2019-11-01',
                                   endDate='2023-12-29', field=f, pandas='1')
           for c in INDICES]
  df = pd.concat(parts, ignore_index=True)
  ```
- 落盘列名：`tradeDate→date, ticker→code, openIndex→open, highestIndex→high, lowestIndex→low, closeIndex→close, preCloseIndex→pre_close, turnoverVol→volume, turnoverValue→turnover_value, CHGPct→pct_chg`。
- 落盘为 `data/market_getMktIdxd.parquet`，并在 `BaseData` 中由 `get_index_data(name)` 读取（返回 DataFrame，不覆盖个股 `dates/codes`）。
- 校验：8 个指数各 1013 行、`(date, code)` 唯一、无空值。
