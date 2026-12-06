# 数据接口

所有取数统一走 `base_data.BaseData`。市场/风险模型/一致预期返回 `(t, n)` 矩阵，
行列与最近一次取数同步写入 `self.dates` / `self.codes`；研报/分析师明细返回长表
`DataFrame`（稀疏事件，`publish_date` + `code` + `author` 等，不对齐面板）。

`t` = 1013 个交易日（2019-11-01 ~ 2023-12-29），`n` = 5224 只 A 股（XSHG+XSHE）。
矩阵中 `NaN` 表示该 (交易日, 股票) 无记录（未上市/停牌/无覆盖）。

## 行情（market / getMktEqud）

| 方法 | 可传字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_daily_data(name)` | `open` | 开盘价 | 元 |
| `get_daily_data(name)` | `high` | 最高价 | 元 |
| `get_daily_data(name)` | `low` | 最低价 | 元 |
| `get_daily_data(name)` | `close` | 收盘价 | 元 |
| `get_daily_data(name)` | `volume` | 成交量 | 股 |
| `get_daily_data(name)` | `turnover` | 日换手率（turnoverRate） | 小数口径（0.0044 = 0.44%） |
| `get_daily_data(name)` | `market_value` | 流通市值（negMarketValue） | 元 |

本地 `data/market_getMktEqud.parquet`，4,536,166 行。`turnover` 为小数口径，如需百分数请自行 ×100。

## 指数行情（market / getMktIdxd，回测基准）

| 方法 | 可传字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_index_data(name)` | `open` | 开盘点位 | 点 |
| `get_index_data(name)` | `high` | 最高点位 | 点 |
| `get_index_data(name)` | `low` | 最低点位 | 点 |
| `get_index_data(name)` | `close` | 收盘点位 | 点 |
| `get_index_data(name)` | `pre_close` | 昨收点位 | 点 |
| `get_index_data(name)` | `volume` | 成交量 | 股 |
| `get_index_data(name)` | `turnover_value` | 成交额 | 元 |
| `get_index_data(name)` | `pct_chg` | 涨跌幅 | 小数口径（0.00995 = 0.995%） |

- 本地 `data/market_getMktIdxd.parquet`，8,104 行；数据来源：优矿 `market/getMktIdxd`（真实指数行情）。
- 返回 `DataFrame`：`index`=日期，`columns`=指数代码；**只更新 `self.index_dates` / `self.index_codes`**，不覆盖股票面板的 `self.dates` / `self.codes`。
- 包含指数：`000300` / `000905` / `000852` / `000985` / `000001` / `000016` / `399006` / `399001`。
- 日期范围与股票行情一致：2019-11-01 ~ 2023-12-29，共 1013 个交易日，返回 shape `(1013, 8)`。

## 风险模型（equity / getRMSriskDay）

| 方法 | 字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_specific_risk()` | `specific_risk` | 个股特质风险 SRISK（特质波动） | 年化波动率百分比（如 23.816 表示 23.8%） |

- 本地 `data/equity_getRMSriskDay.parquet`，4,536,166 行，返回 shape `(1013, 5224)`。
- 由优矿 `riskModel/getRMSriskDay` 的 `SRISK` 字段改名而来；稠密面板，与行情网格逐格对齐
  （仅 1 个单元格在行情有值处缺失）。
- 对应 req_003-1「特质方差」，可直接用于 D-MOM / 增强 D-MOM。

## 一致预期（researchReport / getResConSecFy12）

| 方法 | 可传字段 | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_consensus_data(name)` | `con_profit_fy12` | FY2 一致预期净利润 | 万元 |
| `get_consensus_data(name)` | `con_eps_fy12` | FY2 一致预期 EPS | 元/股 |

- 本地 `data/researchReport_getResConSecFy12.parquet`，4,536,166 行，返回 shape `(1013, 5224)`。
- FY12 为优矿口径的「下一预测年度（FY2）一致预期」，与行情网格逐格对齐。
- 对应 req_003-2「一致预期净利润_FY2」。当前值可直接使用；90 天前值请在因子侧按
  交易日位移取值（本表已是逐日面板）。

## 分析师预测明细（researchReport / getResRrForeDataStock + InfoStock）

| 方法 | 返回 | 说明 |
| --- | --- | --- |
| `get_analyst_forecast_detail(fy2_only=False)` | 长表 DataFrame | 研报-年度级预测明细，3 个月内发布明细直接用 `publish_date` 过滤 |

列与单位：

| 列 | 含义 | 单位/取值 |
| --- | --- | --- |
| `publish_date` | 研报发布日（来自 InfoStock） | 日期 |
| `code` | 股票代码 | 字符串 |
| `author` | 分析师（可多人逗号分隔） | 字符串 |
| `org_id` | 机构 ID | 整数 |
| `report_id` | 研报 ID | 字符串 |
| `info_stock_id` | 研报信息 ID（InfoStock.ID = ForeData.infoStockID） | 整数 |
| `fore_year` | 预测年度 | 整数 |
| `fore_type` | 预测类型 | 整数（优矿口径） |
| `fore_profit` | 预测净利润 | 万元 |
| `is_fy2` | 是否 FY2（该研报内第二小的预测年度） | 布尔 |

- 本地 `data/researchReport_getResRrForeDataStock.parquet`，732,291 行；248,341 份研报，
  3,828 只股票，其中 FY2 行 244,832（每份研报至多 1 个 FY2 标记）。
- 稀疏事件表，不对齐面板；对应 req_003-3「各分析师 FY2 净利润预期发布明细」。

## 分析师评级明细（researchReport / getResRrRatingAdjust）

| 方法 | 返回 | 说明 |
| --- | --- | --- |
| `get_analyst_rating_detail()` | 长表 DataFrame | 研报级评级变动明细 |

列与单位：

| 列 | 含义 | 单位/取值 |
| --- | --- | --- |
| `date` | 评级日期 | 日期 |
| `code` | 股票代码 | 字符串 |
| `author` | 分析师 | 字符串 |
| `org_id` | 机构 ID | 整数 |
| `report_id` | 研报 ID | 整数 |
| `rating_raw` | 原始评级（数值或文本） | 原始口径 |
| `rating_score` | 归一化评级分数 | 7=买入, 5=增持, 3=中性, 2=减持, 1=卖出；NaN=未评级/无法映射 |

- 本地 `data/researchReport_getResRrRatingAdjust.parquet`，370,367 行，3,317 只股票；
  `rating_score` 非空 302,033 行（文本评级经 `ResReportScoreMapGet` 机构级映射得到）。
- 稀疏事件表，不对齐面板；对应 req_003-4 前半「个股分析师评级分数」。

## 研报覆盖统计（researchReport / getResRrRatingStat）

| 方法 | 可传字段 (`name`) | 含义 | 单位 |
| --- | --- | --- | --- |
| `get_analyst_coverage(name, stat_type)` | `rpt_num` | 研报数量 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `author_num` | 分析师数量 | 人 |
| `get_analyst_coverage(name, stat_type)` | `org_num` | 机构数量 | 家 |
| `get_analyst_coverage(name, stat_type)` | `buy_num_rpt` | 买入报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `add_num_rpt` | 增持报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `hold_num_rpt` | 中性报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `redu_num_rpt` | 减持报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `sell_num_rpt` | 卖出报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `first_num` | 首次覆盖报告数 | 篇 |
| `get_analyst_coverage(name, stat_type)` | `increa_num` | 新增覆盖报告数 | 篇 |

- `stat_type` 为回看窗口：`'1'`=1 个月，`'3'`=3 个月（默认），`'6'`=6 个月。
- 本地 `data/researchReport_getResRrRatingStat.parquet`，11,096,931 行，4,272 只股票，
  stat_type ∈ {1,3,6}，(date, code, stat_type) 唯一。
- 返回 shape `(1013, 5224)` 稀疏面板，缺失 `NaN` 表示当日无记录；对应 req_003-4 后半
  「研报覆盖数量（异常报告/作者/机构数）」。
