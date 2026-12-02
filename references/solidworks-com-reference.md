# SolidWorks COM 自动化通用参考（整合自 solidworks skill 精华）

本文件是「ABB 吸盘制作」流程底层的通用 SolidWorks COM 经验，供排错与扩展时查阅。

## 环境与生命周期

- 平台：Windows-only，`win32com` 连 `SldWorks.Application`；需本机已安装并授权 SolidWorks（本机为 2024 SP5）。
- `pythoncom.CoInitialize()` 后再 `Dispatch`；脚本只应在「自己启动的实例」上调用 `sw.Quit()`。
- `gencache.EnsureDispatch` 无法生成 SolidWorks 类型库（提示 makepy），用普通 `Dispatch` 并手工处理 VARIANT。
- 读取类型库（查方法精确参数个数/类型）用 `pythoncom.LoadTypeLib(r"D:\...\sldworks.tlb")`。

## 单位约定

- **API 长度参数一律以「米」为单位**，与文档单位无关：草图标定、拉伸/切除深度都要 `/1000` 转米。脚本里统一 `MM = 0.001`。
- 质量属性（`GetMassProperties`）返回体积/质心也用米/立方米，转 mm 要 `/MM` 或 `/MM**3`。

## Python 调用约定（高频坑）

- **无括号属性**：`model.GetTitle`、`sw.RevisionNumber`、`model.GetMassProperties`、`model.FirstFeature`、`feat.GetNextFeature` 是**属性**，不能加 `()`（会报 `'tuple' object is not callable` / 找不到成员）。真正的**方法**才加括号：`OpenDoc6`、`CloseDoc`、`NewDocument`。
- **COM Nothing**：`VARIANT(pythoncom.VT_DISPATCH, None)`，用于 `SelectByID2` 的 Callout、`SaveAs3` 的 OptionalData。裸 `None` 报「类型不匹配」。注意 `VARIANT` 在 `win32com.client`，不是 `pythoncom`。
- **SaveAs3 完整性**：`errors`/`warnings` 用 `VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)`，导出后必须校验 `errors.value == 0`。
- **重建**：改参后 `ForceRebuild3(False)`（= Ctrl+Q 全重建），不是 Ctrl+B。

## 建模 API 参数个数（本机 sldworks.tlb 实测）

| 方法 | 参数个数 | 备注 |
|---|---|---|
| `FeatureExtrusion3` | 23 | 末尾 `FlipStartOffset` |
| `FeatureCut` | 20 | 已废弃，静默返回 None |
| `FeatureCut2` | 23 | 含 `AutoSelectComponents` |
| `FeatureCut3` | 26 | 本项目使用（末尾 `FlipStartOffset`） |
| `FeatureCut4` | 27 | 末尾 `OptimizeGeometry` |

切除方向：`Flip=False` = 朝面法向反方向切入材料（顶面切→-Z，底面切→+Z）。

## 失败诊断

| 症状 | 原因 | 处理 |
|---|---|---|
| `COM E_FAIL` / 操作无法使用 | SolidWorks 未运行或 ProgID 错误 | 先启动 SolidWorks；确认 64 位 |
| `类型不匹配` | 传了裸 `None` 或缺参数 | 用 `VARIANT(VT_DISPATCH,None)`；核对参数个数 |
| Feature 树红/黄 | 悬空关系 | What's Wrong / 悬空过滤器 |
| 配合夹红色 | 过定义配合 | 配合诊断 |
| 拉伸/切除静默返回 None | 轮廓重叠/自相交、方向切空 | 拆分特征；核对 Flip 方向 |
| 导出空模型 | 轻量化未解析 | 从零件导出或先解析 |

## 最小导出示例（STEP）

```python
import pythoncom, win32com.client
from win32com.client import VARIANT
pythoncom.CoInitialize()
sw = win32com.client.Dispatch("SldWorks.Application")
model = sw.ActiveDoc
errors = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
warnings = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
NOTHING = VARIANT(pythoncom.VT_DISPATCH, None)
ok = model.Extension.SaveAs3(path, 0, 2, NOTHING, NOTHING, errors, warnings)
if not ok or errors.value != 0:
    raise RuntimeError("SaveAs failed err=%s" % errors.value)
```

## 零件模板查找

- 优先 `C:\ProgramData\SolidWorks\SOLIDWORKS *\templates\gb_part.prtdot`（GB 标准、毫米），回退 `Part.prtdot`。脚本 `find_template()` 已封装。
