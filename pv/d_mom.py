"""D-MOM（方向动量，Directional Momentum）因子。

研报来源：西部证券《动量因子改进之“方向动量”》（2025-09-15）。

核心思想：不预测收益率数值，而用线性概率模型（LPM）预测未来收益为正的
概率。模型形式：
    r+_{i,t} = δ0 + δ1*IV_{i,t-1} + δ2*r_m,t-1
               + Σ_j [βP_j*P^j_{i,t-1} + βN_j*N^j_{i,t-1}] + u
    D-MOM_{i,t} = P(r_{i,t} > 0) = 模型预测值
其中：
- IV：滞后一期个股特质方差；
- r_m：滞后一期市场收益率（沪深 300）；
- P/N：正/负收益持续期，j 分别为月（21 日）、周（5 日）、日（1 日），
  最长持续期上限 12；
- 因变量 r+ 为未来 21 个交易日收益是否为正的哑变量。

实现口径调整（重要）：
1. 研报为月频因子、扩展窗口初始 36 个月训练。本地样本仅 2019-11 至
   2023-12，故采用“扩展窗口 + 最少 252 个交易日训练 + 按月重新拟合”，
   以保留足够的样本外区间；预测目标为未来 21 个交易日收益为正的概率。
2. 特质方差 IV 由 ``get_specific_risk()`` 的 SRISK（年化特质波动率百分比）
   平方得到，替代研报中 CAPM 残差方差；data_interface.md 明确该字段可用于
   D-MOM。
3. 周/月收益用 5/21 个交易日近似，持续期在非重叠周期上计算，再仅向未来
   交易日映射历史值。
4. 第 di 天的因子值只使用 di-1 及更早的特征；模型训练标签截止到上一个月末，
   上月末之后的未来收益不会进入训练，无未来函数。
5. 缺失保持 NaN，不填充；不做去极值/标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import index_close_aligned
from pv._dmom_common import dmom_panel


class Factor(BaseData):
    HORIZON = 21       # 预测未来 21 个交易日方向（约 1 个月）
    MIN_TRAIN = 252    # 扩展窗口最少训练 252 个交易日

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.specific_risk = np.asarray(self.get_specific_risk(), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        self.dmom = dmom_panel(
            self, self.close, self.specific_risk, idx_close,
            enhanced=False, horizon=self.HORIZON, min_train=self.MIN_TRAIN,
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 的特征只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.dmom[di]
