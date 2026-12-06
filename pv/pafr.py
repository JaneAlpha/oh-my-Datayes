"""PAFR（Pure Analyst Forecast Revision，真知灼见）因子。

研报来源：方正证券《剥离分析师预期调整中的动量效应与真知灼见因子构建》
（2023-07-18）。AFR 中有一部分是分析师“跟随股价动量”做出的上调/下调，
并非真正的预期修正；PAFR 通过把 AFR 对多类超额动量回归、取残差来剥离
这部分动量信息。

实现公式：
    AFR_{i,t} = α + β1*BetweenMom_{i,t} + β2*PreMom_{i,t}
                + β3*Mom5_{i,t} + β4*Mom30_{i,t} + ε_{i,t}
    PAFR_{i,t} = ε_{i,t}

其中：
- BetweenMom：同一分析师两次发布报告之间的个股超额收益（相对沪深 300），
  在窗口内按研报事件等权平均；
- PreMom：报告发布前 60 个交易日的个股超额收益；
- Mom5 / Mom30：因子使用前 5 / 30 个交易日的个股超额收益（对应研报中
  Δt3 的“因子使用前动量”）；
- 第 di 天只使用 di-1 及更早的数据；回归在当日横截面进行。

数据口径调整：
1. 研报采用对多类动量“依次回归取残差”，这里把四个动量变量放入同一次
   多元回归取残差；残差与所有自变量正交，是依次回归的高维等价形式。
2. 研报的“报告发布前超额动量组合”未公开具体窗口，这里取发布前 60 个
   交易日；两次报告间动量直接用两次发布日之间的真实个股/指数收益计算。
3. 缺失保持 NaN，不填充；不做去极值/标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import index_close_aligned, pafr_panel


class Factor(BaseData):
    WINDOW_MONTHS = 3
    MIN_REPORTS = 3

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        self.pafr = pafr_panel(
            self, self.close, idx_close,
            window_months=self.WINDOW_MONTHS,
            min_reports=self.MIN_REPORTS,
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 已只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.pafr[di]
