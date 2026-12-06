# config.xml 接口说明

回测配置入口。

## 用法

```bash
python run.py              # 默认读同目录 config.xml
python run.py my_conf.xml  # 指定配置文件
```

## 字段

| 路径 | 必填 | 说明 |
| --- | --- | --- |
| `backtest/start_date` | 是 | 回测起始日，格式 `YYYY-MM-DD`，包含当天 |
| `backtest/end_date` | 是 | 回测结束日，格式 `YYYY-MM-DD`，包含当天 |
| `factor/module` | 是 | 因子模块路径，不含 `.py` |

日期按自然日书写。落在非交易日的日期自动对齐到最近的交易日：起始日取其后第一个交易日，结束日取其前最后一个交易日。

## 因子模块

`factor/module` 相对项目根目录 `~/alpha` 填写：

| 配置值 | 对应文件 |
| --- | --- |
| `pv.pvfactor` | `~/alpha/pv/pvfactor.py` |
| `barra.size` | `~/alpha/barra/size.py` |

模块中提供名为 `Factor` 的因子类；因子类继承 `BaseData`，并在 `__init__` 中加载 `close`。

## 示例

```xml
<?xml version="1.0" encoding="UTF-8"?>
<config>
    <backtest>
        <start_date>2020-01-01</start_date>
        <end_date>2023-12-31</end_date>
    </backtest>
    <factor>
        <module>pv.pvfactor</module>
    </factor>
</config>
```
