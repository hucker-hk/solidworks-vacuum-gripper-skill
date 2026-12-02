# 一句话生成 ABB RobotStudio 吸盘夹具

**一句话生成吸盘工程文件，SAT 一键导入 ABB RobotStudio。** 支持方形、圆形和十字四吸盘。

> 给 IRB2600 配一个方形吸盘，工件尺寸是 400 × 400 × 100 mm。

在 WorkBuddy 中说一句，Skill 调用本机 SOLIDWORKS 建模，生成可直接导入 RobotStudio 6.08 的 `.sat` 和可编辑的 `.sldprt`。TCP 数值随结果给出，导入后按提示设置。

[使用说明与命令示例](SKILL.md)

## RobotStudio 装配效果

### 十字四吸盘

![十字四吸盘安装在 ABB IRB4400 机器人上](images/robotstudio-cross-gripper.png)

### 方形吸盘

![方形吸盘安装在 ABB 机器人的法兰上](images/robotstudio-square-gripper.png)
