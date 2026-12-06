"""MIX_2（量价复合：REV + MaxRet + TOR）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中定义：REV + MaxRet + TOR（换手率）。
实现：
    REV    = - (close_{di-1} / close_{di-22} - 1)          # 短期反转
    MaxRet = - max(r_d), d in [di-21, di-1]               # 最高单日收益
    TOR    = - mean(turnover_d), d in [di-42, di-1]        # 低换手（与 TDR 一致）
    MIX_2  = 三项横截面百分位排名的等权平均
说明：
    三个分量量纲不同，先分别做当日横截面百分位排名再等权平均，以体现“等权”；
    排名不改变单调性，框架后续仍会做标准化。

数据可得性调整：
    数据接口提供日频 close/turnover。研报中 TOR 的具体窗口未在表中给出，这里
    沿用 TDR 的 2t = 42 个交易日口径，特此说明。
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
    WINDOW_SHORT = 21   # REV / MaxRet 回看窗口
    WINDOW_LONG = 42    # TOR 回看窗口（2t）

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.turnover = np.asarray(self.get_daily_data("turnover"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks

        # 日收益率：t 日只用 t-1 收盘
        self.ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        self.ret[1:] = self.close[1:] / self.close[:-1] - 1.0

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 三个分量中 TOR 需要 42 日，故 di 至少为 42；且只用 di-1 及更早
        if di < self.WINDOW_LONG:
            return

        # REV
        past_ret = self.close[di - 1] / self.close[di - 1 - self.WINDOW_SHORT] - 1.0
        rev = -past_ret

        # MaxRet
        max_ret = _nanmax_cols(self.ret[di - self.WINDOW_SHORT:di])
        maxret = -max_ret

        # TOR（与 TDR 一致：42 日均换手率取负）
        avg_turn = _nanmean_cols(self.turnover[di - self.WINDOW_LONG:di])
        tor = -avg_turn

        # 三项分别做横截面百分位排名后等权平均
        r_rev = _cs_percentile_rank(rev)
        r_max = _cs_percentile_rank(maxret)
        r_tor = _cs_percentile_rank(tor)

        stack = np.vstack([r_rev, r_max, r_tor])
        cnt = np.sum(np.isfinite(stack), axis=0)
        total = np.nansum(stack, axis=0)
        alpha = np.full(self.n_stocks, np.nan, dtype=float)
        valid = cnt > 0
        alpha[valid] = total[valid] / cnt[valid]
        self.alpha_matrix[di] = alpha
