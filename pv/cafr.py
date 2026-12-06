"""CAFR（Consensus Analyst Forecast Revision，分析师一致预期调整幅度）因子。

研报来源：方正证券《剥离分析师预期调整中的动量效应与真知灼见因子构建》
（2023-07-18）。表中给出的实现原料为“当前一致预期净利润_FY2 与 90 天前
一致预期净利润_FY2”，最终回看周期选择 90 天、预测年度选择 FY2。

实现公式：
    CAFR_{i,t} = (ConFY2_{i,t-1} - ConFY2_{i,t-1-90d})
                 / |ConFY2_{i,t-1-90d}|

其中：
- 第 di 天只使用 di-1 及更早的数据（无未来函数）；
- “90 天前”按自然日回看，落在非交易日时取不晚于目标日的最后一个交易日；
- 分母取绝对值，避免上期一致预期净利润为负时、上调盈利反而得到负值的符号
  错误（本地样本约 14% 的一致预期净利润为负）；
- 因子值不做去极值/标准化/中性化，由框架统一处理；缺失保持 NaN。

数据口径说明：
    接口 ``get_consensus_data('con_profit_fy12')`` 已是逐日对齐的 FY2 一致预期
    净利润面板（万元），无需再按研报聚合；这里直接用其当前值与 90 天前值做比。
"""

from base_data import BaseData
import numpy as np
import pandas as pd


class Factor(BaseData):
    LOOKBACK_DAYS = 90  # 自然日回看窗口

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.consensus = np.asarray(
            self.get_consensus_data("con_profit_fy12"), dtype=float
        )
        n_days = self.close.shape[0]
        self.dates = pd.DatetimeIndex(self.dates)

        # 预先计算每个因子日对应的“90 天前”交易日下标。
        # 因子日 di 使用 di-1 的数据，因此以 dates[di-1] 为截止日回看。
        target = self.dates - pd.DateOffset(days=self.LOOKBACK_DAYS)
        self.prev_idx = np.searchsorted(
            self.dates.values, target.values, side="right"
        ) - 1

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只能使用 di-1 及更早的数据
        if di < 1:
            return
        cur_i = di - 1
        old_i = self.prev_idx[cur_i]
        if old_i < 0:
            return

        old = self.consensus[old_i]
        cur = self.consensus[cur_i]
        with np.errstate(invalid="ignore", divide="ignore"):
            alpha = (cur - old) / np.abs(old)
        # 分母为 0 / 缺失时保持 NaN
        alpha[~np.isfinite(alpha)] = np.nan
        self.alpha_matrix[di] = alpha
