"""DRI（Daily Return Information，日收益率信息）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中给出的构建原料为“月内完整日收益率时序序列 + 日收益率排序序列”，
但未给出线性加权的具体系数。这里按“月内逐日横截面排序后取均值”实现：
    DRI_{i,t} = mean_{d in 过去 21 个交易日} pct_rank( r_{i,d} )
其中 r_{i,d} 为个股 i 在第 d 日的日收益率，pct_rank 为当日横截面百分位排名。

数据可得性调整：
    数据接口仅提供日频 close，未单独提供研报中的“月内”切分字段。这里以
    21 个交易日近似一个月；排序仅在每个交易日的横截面上进行，不跨日、不
    使用未来数据。表中未给出具体权重，故取等权均值，特此说明。
"""

from base_data import BaseData
import numpy as np


def _cs_percentile_rank(x):
    """对一维横截面向量做百分位排名，返回 (0,1) 区间的值，NaN 原样保留。

    使用两次 argsort 得到 0..n-1 的稠密秩，再映射到 (0,1)，避免依赖 scipy。
    """
    out = np.full(x.shape, np.nan, dtype=float)
    mask = np.isfinite(x)
    n = int(mask.sum())
    if n == 0:
        return out
    vals = x[mask]
    # 第一次 argsort 给出按值排序的索引，第二次把索引再排序即得到秩
    ranks = np.argsort(np.argsort(vals, kind="mergesort"), kind="mergesort")
    out[mask] = (ranks + 0.5) / n
    return out


def _nanmean_cols(mat):
    """按列求均值，整列全 NaN 时返回 NaN，且不触发 RuntimeWarning。"""
    cnt = np.sum(np.isfinite(mat), axis=0)
    total = np.nansum(mat, axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    valid = cnt > 0
    out[valid] = total[valid] / cnt[valid]
    return out


class Factor(BaseData):
    # 回看窗口：21 个交易日，近似“一个月”
    WINDOW = 21

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks

        # 日收益率 r_t = close_t / close_{t-1} - 1；t 日只用 t-1 收盘，无未来函数
        ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        ret[1:] = self.close[1:] / self.close[:-1] - 1.0

        # 逐日横截面百分位排名：仅使用当日截面信息，跨日拼接不引入未来信息
        self.rank_ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        for t in range(n_days):
            self.rank_ret[t] = _cs_percentile_rank(ret[t])

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只允许使用 di-1 及更早的数据；窗口为 [di-WINDOW, di-1]
        if di < self.WINDOW + 1:
            return
        window = self.rank_ret[di - self.WINDOW:di]
        alpha = _nanmean_cols(window)
        self.alpha_matrix[di] = alpha
