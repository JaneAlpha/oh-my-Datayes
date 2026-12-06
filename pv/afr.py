"""AFR（Analyst Forecast Revision，分析师预期调整）因子。

研报来源：方正证券《剥离分析师预期调整中的动量效应与真知灼见因子构建》
（2023-07-18）。核心是保留分析师个体特质：对同一位分析师，比较其本次与
上一次发布的 FY2 净利润预测，再在股票维度等权合成。

实现公式：
    对分析师 a 在股票 i 上的相邻两次 FY2 预测：
        rev_{a,i,s} = (Fore_s - Fore_{s-1}) / |Fore_{s-1}|
        rev 缩尾到 [-0.25, 0.25]
    AFR_{i,t} = mean_{s in 过去 3 个月} rev_{a,i,s}

实现细节与口径：
- 第 di 天只使用 publish_date <= dates[di-1] 的研报，无未来函数。
- “过去 3 个月”按自然月过滤 publish_date。
- 同一 ``author`` 字符串视为一个分析师/团队标识；不按逗号拆分，避免同一份
  团队研报被重复计入。
- 每篇研报的 FY2 预测由 ``is_fy2`` 标记唯一确定。
- 研报要求剔除过去 3 个月研报数少于 3 篇的股票，这里以窗口内 FY2 研报数
  （含无法计算修正的首篇研报）>= 3 作为过滤条件。
- 窗口内所有可计算修正的研报事件等权平均（与研报“回看过去三个月分析师
  维度因子值等权合成”一致），不区分是否为该分析师最新一篇。
- 减去上次预测时取绝对值作分母，避免负利润下方向反转；缺失保持 NaN，
  不做前向填充或补 0。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import (
    aggregate_forecast_panels,
    build_forecast_events,
    index_close_aligned,
)


class Factor(BaseData):
    WINDOW_MONTHS = 3
    MIN_REPORTS = 3

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        events = build_forecast_events(self, self.close, idx_close)
        panels = aggregate_forecast_panels(
            self, events, window_months=self.WINDOW_MONTHS,
            min_reports=self.MIN_REPORTS,
        )
        self.afr = panels["afr"]

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 已只使用 di-1 及更早发布的研报
        if di < 1:
            return
        self.alpha_matrix[di] = self.afr[di]
