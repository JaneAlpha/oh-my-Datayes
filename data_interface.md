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
