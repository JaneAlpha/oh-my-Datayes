"""改进评级因子（Improved Analyst Rating）。

研报来源：华泰证券《博采众长：分析师预期类因子初探》（2024-12-03）。

普通评级因子：每月底统计个股过去 3 个月所有分析师评级分数的均值。
改进方法：
1. 月度统计每位分析师过去 3 年的评级分数，与其覆盖股票在评级时点的异象
   指标做 Spearman 秩相关；
2. 选取平均相关性前 50% 的分析师，认为其“异象捕捉能力”更强；
3. 每月底统计个股过去 3 个月这些分析师的评级分数均值，得到改进评级因子。

评级分数：买入=7、增持=5、中性=3、减持=2、卖出=1；NaN 表示未评级。

实现细节与口径调整：
- 第 di 天只使用 di-1 及更早的评级事件；分析师能力筛选每月用截至当月末的
  历史数据计算，次日起使用，无未来函数。
- 异象指标：研报要求小市值、反转、低估值、高 ROE。本地 ``data_interface.md``
  只提供行情类字段，缺少 PE/PB 与财务 ROE，故这里仅使用可得的两个异象：
      小市值 = -log(流通市值) 的横截面百分位
      反转   = -过去 21 个交易日收益率 的横截面百分位
  PE/PB 与 ROE 两个异象缺字段，未纳入；这是与研报的主要口径差异。
- 异象指标取评级发布日前一交易日，避免使用发布日当天收盘。
- 分析师能力历史窗口：本地样本仅约 4 年，采用“至少 252 个交易日（约 1 年）、
  最多 756 个交易日（约 3 年）”的扩展窗口；研报为固定过去 3 年。
- 每名分析师至少 10 条有效评级事件才计算能力；能力缺失的分析师不参与前
  50% 筛选。
- 过去 3 个月无高能力分析师评级的股票保持 NaN，不填充 0；不做去极值/
  标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import (
    build_rating_events,
    improved_rating_panel,
)


class Factor(BaseData):
    WINDOW_MONTHS = 3

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.market_value = np.asarray(
            self.get_daily_data("market_value"), dtype=float
        )
        n_days = self.close.shape[0]

        rating_events, n_authors = build_rating_events(
            self, self.close, self.market_value
        )
        self.imp_rating = improved_rating_panel(
            self, self.close, self.market_value,
            rating_events, n_authors,
            window_months=self.WINDOW_MONTHS,
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 已只使用 di-1 及更早的评级事件
        if di < 1:
            return
        self.alpha_matrix[di] = self.imp_rating[di]
