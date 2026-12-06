# 数据接口

| 方法 | 可传字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_daily_data(name)` | `open` | 开盘价 | 元 |
| `get_daily_data(name)` | `high` | 最高价 | 元 |
| `get_daily_data(name)` | `low` | 最低价 | 元 |
| `get_daily_data(name)` | `close` | 收盘价 | 元 |
| `get_daily_data(name)` | `volume` | 成交量 | 股 |
| `get_daily_data(name)` | `turnover` | 日换手率（turnoverRate） | 小数口径（0.0044 = 0.44%） |
| `get_daily_data(name)` | `market_value` | 流通市值（negMarketValue） | 元 |

数据来源：优矿 `market/getMktEqud`（真实行情），本地 `data/market_getMktEqud.parquet`。

- 股票范围：全部 A 股（上交所 XSHG + 深交所 XSHE）。
- 日期范围：2019-11-01 ~ 2023-12-31（实际交易日 2019-11-01 ~ 2023-12-29，共 1013 个交易日）。
- `date`、`code` 是长表的行列键，调用 `get_daily_data` 时只需传字段名。
- `turnover` 为小数口径；如需百分数请自行 ×100。

## 指数行情（回测基准）

| 方法 | 可传字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_index_data(name)` | `open` | 开盘点位 | 点 |
| `get_index_data(name)` | `high` | 最高点位 | 点 |
| `get_index_data(name)` | `low` | 最低点位 | 点 |
| `get_index_data(name)` | `close` | 收盘点位 | 点 |
| `get_index_data(name)` | `pre_close` | 昨收点位 | 点 |
| `get_index_data(name)` | `volume` | 成交量（turnoverVol） | 股/份 |
| `get_index_data(name)` | `turnover_value` | 成交额（turnoverValue） | 元 |
| `get_index_data(name)` | `pct_chg` | 涨跌幅（CHGPct） | 小数口径 |

数据来源：优矿 `market/getMktIdxd`（真实指数行情），本地 `data/market_getMktIdxd.parquet`。

- 返回 `DataFrame`：index=日期，columns=指数代码；不覆盖股票面板的 `dates/codes`。
- 包含指数：`000300` 沪深300、`000905` 中证500、`000852` 中证1000、`000985` 中证全指、`000001` 上证综指、`000016` 上证50、`399006` 创业板指、`399001` 深证成指。
- 日期范围与股票行情一致：2019-11-01 ~ 2023-12-29，共 1013 个交易日。
