import os

import pandas as pd


class BaseData:
    """因子研究唯一的取数入口。

    约定：
    - data/ 下的一个 parquet 对应一个数据接口的一张表，文件名
      ``<接口>_<数据表>.parquet``；接口只含一张表时可用 ``<接口>.parquet``。
    - parquet 为长表，至少包含 ``date``、``code`` 两列，其余为字段。
    - 每个 ``get_*`` 方法在**方法内部**声明自己读取的文件路径，返回 ``(t, n)``
      矩阵，并同步设置 ``self.dates`` / ``self.codes``。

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

    def _matrix(self, path, name):
        if path not in BaseData._cache:
            BaseData._cache[path] = pd.read_parquet(path)
        matrix = BaseData._cache[path].pivot(
            index="date", columns="code", values=name
        )
        self.dates = matrix.index.values
        self.codes = matrix.columns.values
        return matrix.values

    def get_daily_data(self, name):
        # 接口 market / 数据表 getMktEqud -> data/market_getMktEqud.parquet
        # 真实行情来源：优矿 market/getMktEqud（全部 A 股，XSHG+XSHE），
        # 日期范围 2019-11-01 ~ 2023-12-31（实际交易日 2019-11-01 ~ 2023-12-29）。
        # 列：open/high/low/close/volume/turnover/market_value，可用字段见 data_interface.md
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "data",
            "market_getMktEqud.parquet",
        )
        return self._matrix(path, name)

    def get_index_data(self, name):
        """指数行情（回测基准用），返回 DataFrame：index=日期, columns=指数代码。

        接口 market / 数据表 getMktIdxd -> data/market_getMktIdxd.parquet
        真实来源：优矿 market/getMktIdxd（沪深300/中证500/中证1000/中证全指/
        上证综指/上证50/创业板指/深证成指），2019-11-01 ~ 2023-12-29。
        可用字段：open/high/low/close/pre_close/volume/turnover_value/pct_chg。

        与 ``get_daily_data`` 不同，本方法返回 DataFrame，且只更新
        ``self.index_dates`` / ``self.index_codes``，不覆盖股票面板的
        ``self.dates`` / ``self.codes``。
        """
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "data",
            "market_getMktIdxd.parquet",
        )
        if path not in BaseData._cache:
            BaseData._cache[path] = pd.read_parquet(path)
        matrix = BaseData._cache[path].pivot(
            index="date", columns="code", values=name
        )
        self.index_dates = matrix.index.values
        self.index_codes = matrix.columns.values
        return matrix
