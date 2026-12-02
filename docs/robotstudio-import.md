# RobotStudio 三步导入吸盘

用 Skill 生成吸盘后，在 ABB RobotStudio 6.08 打开已有机器人的工作站。

## 1. 打开「建模」

点击顶部的 **建模** 选项卡。

![红箭头指向 RobotStudio 顶部的建模选项卡](../images/robotstudio-import/01-modeling-tab.png)

## 2. 点击「浏览几何体」

打开 **导入几何体** 下拉菜单，选择 **浏览几何体…**。也可以直接按 `Ctrl+G`。

![建模选项卡下的导入几何体菜单，红箭头指向浏览几何体](../images/robotstudio-import/02-browse-geometry.png)

## 3. 选中吸盘文件并打开

到 Skill 提示的输出位置（默认是桌面），选中用于导入的吸盘文件。截图里是箭头所指、带红色 **A** 图标的文件。点击 **打开**，吸盘就会出现在左侧的 **组件** 列表中。

![文件选择窗口中，红箭头指向要导入的吸盘文件](../images/robotstudio-import/03-select-gripper-file.png)

要把吸盘装到机器人末端，继续将吸盘组件附加到对应机器人上，再按 Skill 给出的数值设置工具中心点。上面前两张截图展示了安装后的效果。
