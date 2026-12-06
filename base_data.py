import os

import numpy as np
import pandas as pd


class BaseData:
    """因子研究唯一的取数入口。

    约定：
    - data/ 下的一个 parquet 对应一个数据接口的一张表，文件名
      ``<接口>_<数据表>.parquet``；接口只含一张表时可用 ``<接口>.parquet``。
    - 面板型 parquet 为长表，至少包含 ``date``、``code`` 两列，其余为字段；
      ``get_*`` 返回 ``(t, n)`` 矩阵，并同步设置 ``self.dates`` / ``self.codes``。
    - 研报/分析师明细为稀疏事件表，无法对齐到 ``(date, code)`` 面板，
      ``get_*_detail`` 返回长表 ``DataFrame``（含 ``publish_date`` / ``author``
      等事件字段），不设置 ``self.dates`` / ``self.codes``。
    - 所有 ``get_*`` 方法在**方法内部**声明自己读取的文件路径。

    新增数据时：把 parquet 放进 data/，再在 BaseData 增加一个方法。
    """

    # 按文件路径缓存长表，避免重复读盘
    _cache = {}

    def __init__(self):
        # 交易日历 shape=(t,)、股票代码 shape=(n,)，与最近一次取数矩阵的行列对齐
        self.dates = None
        self.codes = None
        # 指数面板的日期与代码，与股票面板分开保存，互不覆盖
        self.index_dates = None
        self.index_codes = None

    def _data_path(self, filename):
        return os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "data", filename
        )

    def _read(self, path):
        # 读盘结果进类级缓存，多个实例共用
        if path not in BaseData._cache:
            BaseData._cache[path] = pd.read_parquet(path)
        return BaseData._cache[path]

    def _market_grid(self):
        # 以行情表为全市场 (交易日 x 股票) 基准网格，行列均按字典序升序
        key = "__market_grid__"
        if key not in BaseData._cache:
            df = pd.read_parquet(
                self._data_path("market_getMktEqud.parquet"),
                columns=["date", "code"],
            )
            BaseData._cache[key] = (
                np.sort(df["date"].unique()),
                np.sort(df["code"].unique()),
            )
        return BaseData._cache[key]

    def _matrix(self, path, name):
        # 稠密面板：pivot 后行列本身即为排序好的网格
        matrix = self._read(path).pivot(
            index="date", columns="code", values=name
        )
        self.dates = matrix.index.values
        self.codes = matrix.columns.values
        return matrix.values

    def _matrix_aligned(self, path, name, filters=None):
        # 稀疏面板：先按条件过滤，pivot 后 reindex 到全市场网格，
        # 缺失 (date, code) 填 NaN（表示当日无记录）
        df = self._read(path)
        if filters:
            for col, val in filters.items():
                df = df[df[col] == val]
        matrix = df.pivot(index="date", columns="code", values=name)
        dates, codes = self._market_grid()
        matrix = matrix.reindex(index=dates, columns=codes)
        self.dates = dates
        self.codes = codes
        return matrix.values

    # ------------------------------------------------------------------ 行情
    def get_daily_data(self, name):
        # 接口 market / 数据表 getMktEqud -> data/market_getMktEqud.parquet
        # 真实行情来源：优矿 market/getMktEqud（全部 A 股，XSHG+XSHE），
        # 日期范围 2019-11-01 ~ 2023-12-31（实际交易日 2019-11-01 ~ 2023-12-29）。
        # 列：open/high/low/close/volume/turnover/market_value，可用字段见 data_interface.md
        path = self._data_path("market_getMktEqud.parquet")
        return self._matrix(path, name)

    # -------------------------------------------------------------- 指数行情
    def get_index_data(self, name):
        """指数行情（回测基准用），返回 DataFrame：index=日期, columns=指数代码。

        接口 market / 数据表 getMktIdxd -> data/market_getMktIdxd.parquet
        真实来源：优矿 market/getMktIdxd（8 个指数），2019-11-01 ~ 2023-12-29。
        与 get_daily_data 不同，本方法返回 DataFrame，且只更新
        self.index_dates / self.index_codes，不覆盖股票面板的 self.dates / self.codes。
        """
        path = self._data_path("market_getMktIdxd.parquet")
        matrix = self._read(path).pivot(index="date", columns="code", values=name)
        self.index_dates = matrix.index.values
        self.index_codes = matrix.columns.values
        return matrix

    # -------------------------------------------------------------- 风险模型
    def get_specific_risk(self):
        # 接口 equity / 数据表 getRMSriskDay -> data/equity_getRMSriskDay.parquet
        # 真实来源：优矿 riskModel/getRMSriskDay 的 SRISK 字段（个股特质风险，
        # 年化波动率百分比口径）。稠密面板，与行情网格完全一致。
        path = self._data_path("equity_getRMSriskDay.parquet")
        return self._matrix(path, "specific_risk")

    # -------------------------------------------------------------- 一致预期
    def get_consensus_data(self, name):
        # 接口 researchReport / 数据表 getResConSecFy12
        # -> data/researchReport_getResConSecFy12.parquet
        # 列：con_profit_fy12（FY2 一致预期净利润，万元）、
        #     con_eps_fy12（FY2 一致预期 EPS，元/股）。稠密面板，与行情网格一致。
        path = self._data_path("researchReport_getResConSecFy12.parquet")
        return self._matrix(path, name)

    # -------------------------------------------------------- 分析师预期明细
    def get_analyst_forecast_detail(self, fy2_only=False):
        # 接口 researchReport / 数据表 getResRrForeDataStock（已 join InfoStock）
        # -> data/researchReport_getResRrForeDataStock.parquet
        # 返回长表 DataFrame（稀疏事件，不对齐面板）：
        #   publish_date 研报发布日, code 股票, author 分析师, org_id 机构,
        #   report_id 研报ID, info_stock_id 研报信息ID, fore_year 预测年度,
        #   fore_type 预测类型, fore_profit 预测净利润(万元), is_fy2 是否 FY2
        df = self._read(
            self._data_path("researchReport_getResRrForeDataStock.parquet")
        )
        if fy2_only:
            df = df[df["is_fy2"]]
        return df.copy()

    # -------------------------------------------------------- 分析师评级明细
    def get_analyst_rating_detail(self):
        # 接口 researchReport / 数据表 getResRrRatingAdjust
        # -> data/researchReport_getResRrRatingAdjust.parquet
        # 返回长表 DataFrame（稀疏事件，不对齐面板）：
        #   date 评级日, code 股票, author 分析师, org_id 机构, report_id 研报ID,
        #   rating_raw 原始评级, rating_score 归一化分数（7/5/3/2/1，NaN=未评级）
        df = self._read(
            self._data_path("researchReport_getResRrRatingAdjust.parquet")
        )
        return df.copy()

    # -------------------------------------------------------- 研报覆盖统计
    def get_analyst_coverage(self, name="rpt_num", stat_type="3"):
        # 接口 researchReport / 数据表 getResRrRatingStat
        # -> data/researchReport_getResRrRatingStat.parquet
        # stat_type 为回看窗口：'1'=1个月, '3'=3个月, '6'=6个月。
        # name 可选：rpt_num 研报数, author_num 分析师数, org_num 机构数,
        #   buy_num_rpt 买入报告数, add_num_rpt 增持报告数, hold_num_rpt 中性报告数,
        #   redu_num_rpt 减持报告数, sell_num_rpt 卖出报告数,
        #   first_num 首次覆盖报告数, increa_num 新增覆盖报告数。
        # 稀疏面板：reindex 到全市场网格，缺失填 NaN（表示当日无记录）。
        path = self._data_path("researchReport_getResRrRatingStat.parquet")
        return self._matrix_aligned(
            path, name, filters={"stat_type": stat_type}
        )
