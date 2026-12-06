# -*- coding: utf-8 -*-
"""拉取当前 uqer 账号的数据接口目录，并保存到 data/ 目录。

产物（都写到 data/ 下，UTF-8 JSON）：

1. data/api_catalog.json  —— 三层嵌套字典
       api  (第一层)  : 接口命名空间，如 'market'、'equity'（取自 REST 路径 /api/<api>/<table>.csv）
       表   (第二层)  : 接口名，如 'getMktEqud'
       字段 (第三层)  : 该接口的默认字段列表，如 ['secID', 'ticker', 'closePrice', ...]

2. data/account_permissions.json —— 账号级权限表（登录时 SDK 从 OPS 拉取）
       {"account": "...", "permissions": {"uqer.mkt": true, ...}}

说明 / 限制：
- uqer 的账号权限是**模块级扁平布尔**（如 uqer.mkt、uqer.SH_SZ），服务器并未下发
  “某张表某个字段”的细粒度授权。所以 api/表/字段这一层来自 **SDK 源码自带元数据**
  （每个 DataAPI 函数里硬编码的 REST 路径与默认 field 列表），不是账号专属的动态清单。
- “根据账号”体现在：登录用的是 data/.env 里的 token，且同时导出该账号的权限表。
- 若某接口源码中没有默认字段列表，其字段会记为 []。
- 真正判断某个接口是否在当前账号订阅内，最稳妥的方式仍是实际调用一次，看是否返回
  `-403:Need Privilege`（见 uqer/DataAPI/api_base.py handle_error）。

运行：
    C:/Users/86189/anaconda3/envs/quantStrategy/python.exe data_api_catalog.py
"""

import json
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class DataApiCatalog(object):
    """基于当前账号的 uqer 数据接口目录。

    Attributes
    ----------
    account : str | None      登录后的账号（principalName）
    permissions : dict        账号权限名 -> bool
    catalog : dict            api -> 表 -> [字段]
    """

    # 登录时 SDK 额外写入的环境变量，不属于权限项，导出时剔除
    _NON_PERMISSION_KEYS = {"ACCESS_TOKEN", "DATAYESPRINCIPALNAME"}

    def __init__(self, token=None, data_dir=None):
        self.data_dir = data_dir or os.path.join(BASE_DIR, "data")
        self.token = token
        self.account = None
        self.permissions = {}
        self.catalog = {}
        self._logged_in = False

    # ------------------------------------------------------------------ #
    # 登录 / 权限
    # ------------------------------------------------------------------ #
    def _load_token(self):
        env_path = os.path.join(self.data_dir, ".env")
        if not os.path.exists(env_path):
            return None
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if "token" in key.lower():
                    return val.strip().strip('"').strip("'")
        return None

    def login(self):
        """用账号 token 登录，并抓取该账号的权限表。"""
        if self._logged_in:
            return self

        import pandas as pd

        # uqer 1.3.x 在 pandas>=2 下会用到已移除的 Series.iteritems
        if not hasattr(pd.Series, "iteritems"):
            pd.Series.iteritems = pd.Series.items

        try:
            import uqer
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "当前环境没有 uqer 包，请在 quantStrategy 环境下运行本脚本"
            ) from exc

        if self.token is None:
            self.token = self._load_token()
        if not self.token:
            raise RuntimeError("未找到 token：请检查 data/.env 中的 token 配置")

        before = set(os.environ)
        uqer.Client(token=self.token)
        self.account = os.environ.get("DatayesPrincipalName")

        # SDK 登录时把 OPS 返回的 {权限名: bool} 全部写入环境变量（'1'/'0'）
        for key in set(os.environ) - before:
            if key.upper() in self._NON_PERMISSION_KEYS:
                continue
            self.permissions[key] = (os.environ[key] == "1")

        self._logged_in = True
        return self

    def get_permissions(self):
        """返回账号权限表（需先 login）。"""
        self.login()
        return dict(self.permissions)

    # ------------------------------------------------------------------ #
    # 目录构建
    # ------------------------------------------------------------------ #
    @staticmethod
    def _extract_fields(source):
        """从函数源码里提取默认字段列表（取最长的一个 field = [...]）。"""
        best = []
        for match in re.finditer(r"field\s*=\s*\[([^\]]*)\]", source):
            names = re.findall(
                r"u?['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]", match.group(1)
            )
            if len(names) > len(best):
                best = names
        # 去重并保序
        seen = set()
        out = []
        for name in best:
            if name not in seen:
                seen.add(name)
                out.append(name)
        return out

    def _iter_dataapi_functions(self):
        """遍历 uqer.DataAPI 包下所有公开函数（去重）。"""
        import importlib
        import inspect
        import pkgutil

        import uqer
        from uqer import DataAPI

        modules = [DataAPI]
        for info in pkgutil.iter_modules(DataAPI.__path__):
            try:
                modules.append(
                    importlib.import_module("uqer.DataAPI." + info.name)
                )
            except Exception:
                continue

        seen = set()
        for module in modules:
            for name, obj in vars(module).items():
                if name.startswith("_") or not inspect.isfunction(obj):
                    continue
                if obj in seen:
                    continue
                seen.add(obj)
                yield name, obj

    def build_catalog(self):
        """构建 api -> 表 -> 字段 的三层字典（需先 login）。"""
        self.login()
        import inspect

        catalog = {}
        n_funcs = 0
        for name, func in self._iter_dataapi_functions():
            try:
                source = inspect.getsource(func)
            except Exception:
                continue

            # REST 路径：/api/<api>/<table>.csv
            match = re.search(r"/api/([^/'\"?]+)/([^.'\"?]+)\.csv", source)
            if not match:
                continue
            api, table = match.group(1), match.group(2)
            fields = self._extract_fields(source)

            bucket = catalog.setdefault(api, {})
            if table in bucket:
                merged = sorted(set(bucket[table]) | set(fields))
                bucket[table] = merged
            else:
                bucket[table] = fields
            n_funcs += 1

        self.catalog = catalog
        self._build_stats = {
            "functions": n_funcs,
            "apis": len(catalog),
            "tables": sum(len(v) for v in catalog.values()),
        }
        return catalog

    # ------------------------------------------------------------------ #
    # 落盘
    # ------------------------------------------------------------------ #
    def save(self, catalog_path=None, permissions_path=None):
        """把目录与账号权限表写入 data/。"""
        if not self.catalog:
            raise RuntimeError("catalog 为空，请先调用 build_catalog()")
        os.makedirs(self.data_dir, exist_ok=True)

        catalog_path = catalog_path or os.path.join(
            self.data_dir, "api_catalog.json"
        )
        permissions_path = permissions_path or os.path.join(
            self.data_dir, "account_permissions.json"
        )

        with open(catalog_path, "w", encoding="utf-8") as f:
            json.dump(self.catalog, f, ensure_ascii=False, indent=2)

        payload = {"account": self.account, "permissions": self.permissions}
        with open(permissions_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

        return catalog_path, permissions_path

    def run(self):
        """一步完成：登录 -> 构建目录 -> 保存。返回 (目录路径, 权限路径)。"""
        self.build_catalog()
        return self.save()


if __name__ == "__main__":
    catalog = DataApiCatalog()
    cat_path, perm_path = catalog.run()
    stats = getattr(catalog, "_build_stats", {})
    print("account:", catalog.account)
    print(
        "granted:",
        sum(1 for v in catalog.permissions.values() if v),
        "/",
        len(catalog.permissions),
    )
    print(
        "catalog: apis=%s tables=%s functions=%s"
        % (
            stats.get("apis"),
            stats.get("tables"),
            stats.get("functions"),
        )
    )
    print("saved:", cat_path)
    print("saved:", perm_path)
