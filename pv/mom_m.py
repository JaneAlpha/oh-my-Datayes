"""MOM^M（中期动量）因子。

研报来源：西部证券《动量因子改进之“方向动量”》。
表中定义：t-12 至 t-2 共 11 个月度收益率。
实现：
    MOM^M_{i,t} = close_{i, t-2} / close_{i, t-12} - 1
即跳过最近一个月（t-1），取 t-12 到 t-2 的累计收益（含 11 个月度收益）。
取正号：过去中期涨得越多，因子值越高（标准动量方向）。

数据可得性调整：
    data_interface 仅提供日频 close，未提供月行情接口数据。这里用 21 个交易日
    近似 1 个月：t-2 对应 di-1-21，t-12 对应 di-1-21*12。该近似会带来少量
    月末对齐误差，但全部由日频真实行情推导，未造数，特此说明。
"""

from base_data import BaseData
import numpy as np


class Factor(BaseData):
    MONTH = 21           # 21 个交易日近似 1 个月
    LOOKBACK_MONTHS = 12  # t-12
    SKIP_MONTHS = 1      # 跳过最近 1 个月，落在 t-2

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks
        # 最早的 t-12 索引 = di-1-21*12，需 >= 0
        self.warmup = 1 + self.MONTH * self.LOOKBACK_MONTHS + 1
        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早
        if di < self.warmup:
            return
        t_near = di - 1 - self.MONTH * self.SKIP_MONTHS       # t-2
        t_far = di - 1 - self.MONTH * self.LOOKBACK_MONTHS    # t-12
        alpha = self.close[t_near] / self.close[t_far] - 1.0
        self.alpha_matrix[di] = alpha
