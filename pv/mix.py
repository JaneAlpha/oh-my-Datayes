"""MIX（REV 与 MaxRet 复合）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中定义：REV 与 MaxRet 等权（纯衍生）。
实现：
    REV    = - (close_{di-1} / close_{di-22} - 1)          # 短期反转
    MaxRet = - max(r_d), d in [di-21, di-1]               # 最高单日收益
    MIX    = 0.5 * pct_rank(REV) + 0.5 * pct_rank(MaxRet)
说明：
    REV 与 MaxRet 的原始量纲不同（累计收益 vs 单日极值），直接等权相加会
    被量纲大的分量主导。为体现“等权”，这里先分别做当日横截面百分位排名，
    再等权平均；排名不改变单调性，后续框架仍会统一做标准化。

数据可得性调整：
    无。仅使用日频 close，回看 21 个交易日。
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


def _nanmax_cols(mat):
    """按列求最大值；整列全 NaN 返回 NaN。"""
    valid = np.isfinite(mat)
    any_valid = valid.any(axis=0)
    filled = np.where(valid, mat, -np.inf)
    maxv = filled.max(axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    out[any_valid] = maxv[any_valid]
    return out


class Factor(BaseData):
    WINDOW = 21

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks

        # 日收益率：t 日只用 t-1 收盘
        self.ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        self.ret[1:] = self.close[1:] / self.close[:-1] - 1.0

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早
        if di < self.WINDOW + 1:
            return

        past_ret = self.close[di - 1] / self.close[di - 1 - self.WINDOW] - 1.0
        rev = -past_ret                                  # 反转方向
        max_ret = _nanmax_cols(self.ret[di - self.WINDOW:di])
        maxret = -max_ret                                # 彩票异象方向

        r_rev = _cs_percentile_rank(rev)
        r_max = _cs_percentile_rank(maxret)

        alpha = np.full(self.n_stocks, np.nan, dtype=float)
        both = np.isfinite(r_rev) & np.isfinite(r_max)
        only_rev = np.isfinite(r_rev) & ~np.isfinite(r_max)
        only_max = np.isfinite(r_max) & ~np.isfinite(r_rev)
        alpha[both] = 0.5 * (r_rev[both] + r_max[both])
        alpha[only_rev] = r_rev[only_rev]
        alpha[only_max] = r_max[only_max]
        self.alpha_matrix[di] = alpha
