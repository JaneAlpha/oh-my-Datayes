"""DMI_1（Daily Mixed Information，日度混合信息）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中构建原料为“日收益率时序/排序 + 日换手率时序/排序”，属于量价混合信息。
实现方式：先在每个交易日把日收益率排名与换手率排名等权合成一个日度信号，
再对过去 21 个交易日的日度信号取均值：
    mixed_{i,d} = 0.5 * pct_rank(r_{i,d}) + 0.5 * pct_rank(turnover_{i,d})
    DMI_1_{i,t} = mean_{d in 过去 21 日} mixed_{i,d}

数据可得性调整：
    数据接口只提供日频 close/turnover，研报中的“月内”切分用 21 个交易日近似；
    若某一日收益率或换手率缺失，则在当日用可得的那一项代替（两者皆缺失为 NaN）。
    研报未公开线性权重，这里按等权处理并在此说明。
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
    """按列求均值；整列全 NaN 返回 NaN。"""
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

        # 日收益率：t 日只用 t-1 收盘
        ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        ret[1:] = self.close[1:] / self.close[:-1] - 1.0

        self.mixed = np.full((n_days, n_stocks), np.nan, dtype=float)
        for t in range(n_days):
            rr = _cs_percentile_rank(ret[t])
            rt = _cs_percentile_rank(self.turnover[t])
            both = np.isfinite(rr) & np.isfinite(rt)
            only_r = np.isfinite(rr) & ~np.isfinite(rt)
            only_t = np.isfinite(rt) & ~np.isfinite(rr)
            # 等权合成；缺一项时退化为可得项
            self.mixed[t, both] = 0.5 * (rr[both] + rt[both])
            self.mixed[t, only_r] = rr[only_r]
            self.mixed[t, only_t] = rt[only_t]

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早：窗口 [di-WINDOW, di-1]
        if di < self.WINDOW + 1:
            return
        window = self.mixed[di - self.WINDOW:di]
        alpha = _nanmean_cols(window)
        self.alpha_matrix[di] = alpha
