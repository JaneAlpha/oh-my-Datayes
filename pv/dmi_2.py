"""DMI_2（Daily Mixed Information 2）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中说明 DMI_2 由 DRI 与 DTI 两个因子值等权相加得到（纯衍生，无新增原始数据）：
    DMI_2 = 0.5 * DRI + 0.5 * DTI

其中 DRI / DTI 与 pv/dri.py、pv/dti.py 的定义一致，均为过去 21 个交易日
逐日横截面百分位排名的均值。若某一分量缺失，则用另一分量代替；两者皆缺为 NaN。

数据可得性调整：
    数据接口仅提供日频 close/turnover，研报“月内”切分用 21 个交易日近似。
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

        # 预计算逐日横截面排名，供 DRI/DTI 两个分量使用
        self.rank_ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        self.rank_turn = np.full((n_days, n_stocks), np.nan, dtype=float)
        for t in range(n_days):
            self.rank_ret[t] = _cs_percentile_rank(ret[t])
            self.rank_turn[t] = _cs_percentile_rank(self.turnover[t])

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早：窗口 [di-WINDOW, di-1]
        if di < self.WINDOW + 1:
            return
        dri = _nanmean_cols(self.rank_ret[di - self.WINDOW:di])
        dti = _nanmean_cols(self.rank_turn[di - self.WINDOW:di])

        # 两分量等权；任一分量缺失时退化为另一分量
        alpha = np.full(self.n_stocks, np.nan, dtype=float)
        both = np.isfinite(dri) & np.isfinite(dti)
        only_dri = np.isfinite(dri) & ~np.isfinite(dti)
        only_dti = np.isfinite(dti) & ~np.isfinite(dri)
        alpha[both] = 0.5 * (dri[both] + dti[both])
        alpha[only_dri] = dri[only_dri]
        alpha[only_dti] = dti[only_dti]
        self.alpha_matrix[di] = alpha
