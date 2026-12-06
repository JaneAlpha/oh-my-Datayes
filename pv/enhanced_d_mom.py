"""增强 D-MOM（Enhanced Directional Momentum）因子。

研报来源：西部证券《动量因子改进之“方向动量”》（2025-09-15）。

增强版在 D-MOM 原始 LPM 的基础上，额外加入“个股滞后一期月度收益率”：
    r+_{i,t} = δ0 + δ1*IV_{i,t-1} + δ2*r_m,t-1
               + Σ_j [βP_j*P^j_{i,t-1} + βN_j*N^j_{i,t-1}]
               + β5*StockMom_{i,t-1} + u
    Enhanced D-MOM_{i,t} = P(r_{i,t} > 0) = 模型预测值

其中 StockMom 为个股过去 21 个交易日收益率（约上一期月度收益）。
因变量 r+ 为未来 21 个交易日收益是否为正的哑变量。

实现口径调整与 ``pv/d_mom.py`` 完全一致：
- 特质方差用 SRISK 平方替代 CAPM 残差方差；
- 扩展窗口最少 252 个交易日训练、按月重新拟合，预测未来 21 日方向；
- 周/月收益用 5/21 个交易日近似，持续期上限 12；
- 第 di 天只用 di-1 及更早的特征，训练标签截止上月末，无未来函数；
- 缺失保持 NaN，不填充；不做去极值/标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import index_close_aligned
from pv._dmom_common import dmom_panel


class Factor(BaseData):
    HORIZON = 21
    MIN_TRAIN = 252

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.specific_risk = np.asarray(self.get_specific_risk(), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        self.dmom = dmom_panel(
            self, self.close, self.specific_risk, idx_close,
            enhanced=True, horizon=self.HORIZON, min_train=self.MIN_TRAIN,
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 的特征只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.dmom[di]
