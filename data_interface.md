# 数据接口

| 方法 | 可传字段 | 取到的数 |
| --- | --- | --- |
| `get_daily_data(name)` | `open` | 开盘价 |
| `get_daily_data(name)` | `high` | 最高价 |
| `get_daily_data(name)` | `low` | 最低价 |
| `get_daily_data(name)` | `close` | 收盘价 |
| `get_daily_data(name)` | `volume` | 成交量（股） |

来源：`market/getMktEqud`（本地 `data/market_getMktEqud.parquet`）。`date`、`code` 是行列键，不用传。
