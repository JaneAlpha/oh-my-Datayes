"""TDR（日均换手率）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中定义：过去 2t 个交易日的日换手率。取 t = 21（一个月），即回看 42 个交易日：
    avg_turn_{i,t} = mean_{d in [di-42, di-1]} turnover_{i,d}
    TDR_{i,t} = - avg_turn_{i,t}
取负号保持“低换手异象”的标准方向：换手率越低，因子值越高。
表中表述为“日均换手率因子”，未显式写符号，这里按低换手异象方向处理并说明。

数据可得性调整：
    数据接口提供日频 turnover（小数口径），t 取 21 个交易日，2t = 42 日。
"""

from base_data import BaseData
import numpy as np


def _nanmean_cols(mat):
    """按列求均值；整列全 NaN 返回 NaN，不触发告警。"""
    cnt = np.sum(np.isfinite(mat), axis=0)
    total = np.nansum(mat, axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    valid = cnt > 0
    out[valid] = total[valid] / cnt[valid]
    return out


class Factor(BaseData):
    # t = 21 个交易日，2t = 42
    WINDOW = 42

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.turnover = np.asarray(self.get_daily_data("turnover"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks
        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早：窗口 [di-42, di-1]
        if di < self.WINDOW:
            return
        avg_turn = _nanmean_cols(self.turnover[di - self.WINDOW:di])
        # 低换手异象方向
        alpha = -avg_turn
        self.alpha_matrix[di] = alpha
