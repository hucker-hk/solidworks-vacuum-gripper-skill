---
name: solidworks-vacuum-gripper
description: "用本机 SOLIDWORKS 根据 ABB 机器人型号、工件尺寸和吸盘形状生成真空抓取仿真工具、可编辑零件和 RobotStudio 6.08 用的 SAT 22.0，并给出 TCP。适用于方形、圆形及十字四吸盘夹具。"
category: cad
risk: safe
source: self
source_type: self
date_added: "2026-12-01"
tags: ["solidworks", "sldworks-api", "com", "robotstudio", "gripper", "vacuum", "suction-cup", "cross-gripper", "acis-sat", "abb"]
tools: ["claude", "workbuddy"]
---

# ABB 机器人真空吸盘建模

需要机器人型号、工件长宽高（mm）和吸盘形状。脚本使用 Windows 上的 SOLIDWORKS 和 Python 的 pywin32。默认输出到当前 Windows 用户的桌面，也可以指定目录。以下命令以 skill 所在目录为工作目录。

```powershell
python build_gripper.py IRB2600_12_165_C_01 400,400,100 square
python build_gripper.py IRB2600-12/1.65 230,230,100 square
python build_gripper.py IRB2600 400x400x100 圆形
python build_gripper.py IRB4400_60_196 400 400 100 十字夹爪 --out-dir "D:\RobotStudio\tools"
```

- 三个尺寸均为有限正数，支持逗号、空格、`x`、`X`、`×`、`*`。长、宽决定接触面，高度随结果记录。
- 形状可以用 `square / round / cross`、`方形 / 圆形 / 十字夹爪`。保留简称 `方 / 圆 / 十字 / 夹爪 / r / x`。
- 支持 ABB 铭牌写法（如 `IRB2600ID-15/1.85`）和 RobotStudio 资源名（如 `IRB2600_12_165_C_01`）。IRB4400 需要具体变体：`IRB4400/60` 和 `IRB4400/L10` 的孔位不同。仅提供 `IRB4400` 时，请用户补充变体。遇到无效输入时，说明脚本给出的具体原因。

## 输出与 RobotStudio 导入

每次生成同名的 SAT 和可编辑 SLDPRT，例如 `IRB2600_400x400x100_cross.sat` 和 `IRB2600_400x400x100_cross.sldprt`。遇到重名，两者共用新的编号，如 `_2`。以脚本最后一行 JSON 返回的实际路径为准。

退出码 0 表示零件完整重建且两份文件已通过验收。脚本先检查 SAT 版本 2200、毫米单位、单个 body/lump、壳和面记录及结束标记，再用 SOLIDWORKS 重新导入 SAT。回读模型须包含一个实体，体积与源零件的相对偏差不超过 0.0002%，沿 X、Y、Z 三轴的六个边界坐标偏差各不超过 0.01 mm。通过后才发布文件。

JSON 包含 `sat`、`sldprt`、`sat_version`、`bodies`、`box_mm`（三轴最小坐标，随后为最大坐标）、`tcp` 和 `orientation`。退出码 2 表示输入有误，1 表示建模或保存失败。任何非零退出都应报告错误。

### AI 最终回复必须给出 TCP

每次成功生成吸盘后，先交付文件，再在最终回复末尾单独给出 **RobotStudio TCP 标定**。从脚本最后一行 JSON 的 `tcp` 按顺序取 X、Y、Z，逐轴标明数值、单位 mm，以及参考坐标系为机器人法兰（`tool0`）。即使回复已经附上文件或展示了运行日志，也要把坐标写在回复正文里。一次生成多个吸盘时，在末尾逐个列出文件名和对应坐标。生成失败或缺少 `tcp` 时，说明情况，勿猜测坐标。

方形吸盘的回复示例：

> **RobotStudio TCP 标定（相对机器人法兰 `tool0`）**
>
> **X = 0 mm，Y = 0 mm，Z = +45 mm**

在 RobotStudio 6.08 导入 SAT 后，法兰安装面中心为原点，+Z 指向吸盘。手动设置 TCP 至接触面中心，方形和圆形为 `(0,0,45)` mm，十字形为 `(0,0,50)` mm。姿态四元数均为 `(1,0,0,0)`。脚本生成仿真几何；载荷、气路和实物适配须单独核对。

## 几何规则

- 法兰连接座厚 12 mm。方形和圆形共用 10 mm 厚的方支架，十字支架厚 15 mm。吸盘总厚 23 mm，含 15 mm 底板和 8 mm 密封唇高度。
- 方形边长或圆形直径取工件短边减 20 mm，密封唇宽 20 mm。腔底的 Ø20 mm 接口穿过底板，背面出口避开支架。优先沿 Y 轴排孔，方形腔还可在对角线排孔，孔边与腔壁、支架之间均须有正间隙。`design.port_xy` 给出实际孔心在模型中的 X、Y 坐标（mm）。
- 十字形有 4 个圆形吸盘。单杯直径约为工件短边的 1/4，最小 40 mm，密封唇宽 15 mm。吸盘中心沿 X/Y 四个方向对称布置，间距向内取整到 5 mm，并核对相邻吸盘间隙和每边至少 10 mm 的内缩。内部气路需手工补充。

## 法兰接口

尺寸单位为 mm。通孔和中心沉孔均为夹具仿真模型的尺寸。IRB2600ID 的 Ø9 为 M8 安装螺钉选用的夹具通孔。

| 型号或变体 | 连接座外径 | 夹具通孔 | 节圆 | 中心沉孔直径 × 深度 |
|---|---:|---:|---:|---:|
| IRB4400/60 | 125 | 6 × Ø11 | 100 | 63 × 8 |
| IRB4400/L10 | 63 | 6 × Ø6.5 | 50 | 31.5 × 7 |
| IRB2600ID | 100 | 6 × Ø9 | 80 | 55 × 10 |
| IRB2600、IRB2400 | 63 | 6 × Ø6.5 | 50 | 31.5 × 6 |
| IRB1600、IRB1660ID、IRB140、IRB1410、IRB1300 | 50 | 4 × Ø6.5 | 40 | 25 × 5 |
| IRB120、IRB1200、IRB1100 | 40 | 4 × Ø5.5 | 31.5 | 20 × 5 |

IRB2600ID 的腕部安装孔系见 [ABB 3HAC035959-001，第 62 页](https://library.e.abb.com/public/b158e2dcf8cc41b4a724eda1e22f87fb/3HAC035959%20PS%20IRB%202600%20on%20IRC5-en.pdf#page=62)。IRB4400 两种变体的法兰图分别为 xx1100000602 和 xx1300002626，见 [ABB 3HAC042478-001，第 38 页](https://library.e.abb.com/public/e1a3c4db45da4f3e9a4f7c6b759e799d/3HAC042478%20PS%20IRB%204400%20on%20IRC5-en.pdf#page=38)。

## 验证记录

在本机 SOLIDWORKS 2024 SP5 上对 400×400×100 mm 工件做了四组回归。各组均导出 SAT 和 SLDPRT，重新打开 SLDPRT 后核对了实体数、体积和尺寸。下表尺寸和体积取整。

| 机器人 | 形状 | 外形尺寸（mm） | 零件体积（mm³） | TCP Z（mm） |
|---|---|---|---:|---:|
| IRB2600 | 方形 | 380 × 380 × 45 | 2,919,490 | 45 |
| IRB2600 | 圆形 | Ø380 × 45 | 2,405,218 | 45 |
| IRB2600 | 十字 | 380 × 380 × 50 | 941,758 | 50 |
| IRB4400/60 | 十字 | 380 × 380 × 50 | 1,026,898 | 50 |

本次又回读了四个 SAT，核对单实体、体积、外形及六孔节圆：IRB2600-12/1.65 的 230 mm 方形工件、IRB2600ID-15/1.85 的十字夹具、IRB4400/L10 的圆形夹具、IRB4400/60 的十字夹具。230 mm 工件的接口孔心为 (73.284, 73.284) mm，孔边距腔壁和支架各约 1.716 mm。

原版记录中，IRB2600 的法兰接口已有实测记录。其他法兰接口仍需按具体机型核对。此次回归覆盖 SOLIDWORKS 几何和导出，RobotStudio 装配和 TCP 目检待确认。可在 skill 目录运行 `python -m unittest discover -s tests` 重测型号解析、排孔和截断文件识别。

## COM 排错

脚本按法向选择经过原点的 XY 基准面。十字支架使用一个闭合外轮廓拉伸，避免两个矩形的重叠，也无需再次选择法兰顶面。选择草图支撑面后须保留选择至 `InsertSketch`，并检查选面、拉伸和切除结果。

单位换算、COM Nothing、方法参数和常见错误见 [SOLIDWORKS COM 参考](references/solidworks-com-reference.md)。
