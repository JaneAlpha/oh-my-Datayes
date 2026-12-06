from base_data import BaseData
import numpy as np


class Factor(BaseData):
    def __init__(self):
        BaseData.__init__(self)
        self.close = self.get_daily_data('close')            # 框架要求，必须加载
        self.turnover = self.get_daily_data('turnover')      # 日换手率，小数口径
        self.alpha_matrix = [0 for _ in range(len(self.close))]

    def gen_alpha(self, di):
        # 只用 di-20 .. di-1（不含 di），禁止未来函数
        if di < 20:        # 暖机期，长度按 20 日回看窗口定
            return
        window = self.turnover[di - 20:di]                   # 20 行 x 股票数
        mean_turnover = np.nanmean(window, axis=0)           # 按列求均值，容忍缺失
        alpha = -mean_turnover                               # 低换手更优
        alpha = np.asarray(alpha, dtype=float)
        alpha[~np.isfinite(alpha)] = np.nan                  # 非有限值置 NaN
        self.alpha_matrix[di] = alpha
