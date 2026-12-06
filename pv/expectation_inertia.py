"""预期惯性因子（Expectation Inertia）。

研报来源：方正证券《超预期陷阱与估值动态及“预期惯性”因子构建》
（2023-12-24）。表中定义：当期 PAFR 与上期 PAFR，对 PAFR 时序做加速度化。

实现公式：
    EI_{i,t} = PAFR_{i,t} - PAFR_{i,t-1M}

即对 PAFR 的时序做一阶差分（“加速度化”）。PAFR 的构造见 ``pv/pafr.py``：
AFR 剔除两次报告间动量、报告发布前动量、因子使用前 5/30 日动量后的残差。

数据口径调整：
1. 研报为月频因子，本地框架为日频。这里把“上期”定义为 21 个交易日
   （约 1 个月）前，保证日频因子的时序变化与月频“当期 vs 上期”一致；
2. 第 di 天只使用 di-1 及更早的数据：当期 PAFR 使用 di-1 及更早的研报与
   行情，上期 PAFR 使用 di-1-21 及更早的数据，均无未来函数；
3. 缺失保持 NaN，不做前向填充；不做去极值/标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import index_close_aligned, pafr_panel


class Factor(BaseData):
    LAG = 21  # 21 个交易日近似 1 个月
    WINDOW_MONTHS = 3
    MIN_REPORTS = 3

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        pafr = pafr_panel(
            self, self.close, idx_close,
            window_months=self.WINDOW_MONTHS,
            min_reports=self.MIN_REPORTS,
        )

        # 时序加速度化：当期 PAFR 减上期 PAFR
        self.ei = np.full((n_days, self.close.shape[1]), np.nan, dtype=float)
        self.ei[self.LAG:] = pafr[self.LAG:] - pafr[:-self.LAG]

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # ei[di] 只用到 di-1 及更早的数据
        if di < self.LAG:
            return
        self.alpha_matrix[di] = self.ei[di]
