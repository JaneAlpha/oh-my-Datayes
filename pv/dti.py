"""DTI（Daily Turnover Information，日换手率信息）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中构建原料为“月内日换手率时序序列 + 换手率排序序列”，未给出线性权重。
这里按“月内逐日横截面排序后取均值”实现：
    DTI_{i,t} = mean_{d in 过去 21 个交易日} pct_rank( turnover_{i,d} )
其中 turnover 为日换手率（小数口径），pct_rank 为当日横截面百分位排名。

数据可得性调整：
    数据接口仅提供日频 turnover，未提供研报所用的月度切分字段，因此用
    21 个交易日近似一个月；排序仅在单日截面上进行，不使用未来数据。
    表中未给出具体权重，故取等权均值，特此说明。
"""

from base_data import BaseData
import numpy as np


def _cs_percentile_rank(x):
    """横截面百分位排名，返回 (0,1)，NaN 保留。"""
    out = np.full(x.shape, np.nan, dtype=float)
    mask = np.isfinite(x)
    n = int(mask.sum())
    if n == 0:
        return out
    vals = x[mask]
    ranks = np.argsort(np.argsort(vals, kind="mergesort"), kind="mergesort")
    out[mask] = (ranks + 0.5) / n
    return out


def _nanmean_cols(mat):
    """按列求均值；整列全 NaN 返回 NaN，不触发告警。"""
    cnt = np.sum(np.isfinite(mat), axis=0)
    total = np.nansum(mat, axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    valid = cnt > 0
    out[valid] = total[valid] / cnt[valid]
    return out


class Factor(BaseData):
    WINDOW = 21

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.turnover = np.asarray(self.get_daily_data("turnover"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks

        # 逐日横截面换手率排名：仅用当日截面，无未来函数
        self.rank_turn = np.full((n_days, n_stocks), np.nan, dtype=float)
        for t in range(n_days):
            self.rank_turn[t] = _cs_percentile_rank(self.turnover[t])

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只可用 di-1 及更早：窗口 [di-WINDOW, di-1]
        if di < self.WINDOW + 1:
            return
        window = self.rank_turn[di - self.WINDOW:di]
        alpha = _nanmean_cols(window)
        self.alpha_matrix[di] = alpha
