# PCB Artwork

用 Codex 将插画、书法和标志做成装饰性 PCB。Agent 看图、划分区域、决定材料，Python 负责轮廓提取、几何处理、Gerber 导出与回读检查。

## 双面主题设计

从表情和动作提炼主题，在正面保留人物特征，背面以棒球缝线、球场内野和短句回应。左列为《钻石王牌》原始截图，中、右两列为实际 Gerber 回读，背面按实物正视展示。点击图片查看高清细节。

| 制作前原图 | 正面 | 背面 |
| --- | --- | --- |
| [![笑容原图](examples/red-original.png)](examples/red-original.png) | [![红油笑容](examples/red.png)](examples/red.png) | [![红油背面](examples/red-back.png)](examples/red-back.png) |
| [![回望原图](examples/blue-original.jpg)](examples/blue-original.jpg) | [![蓝油回望](examples/blue.png)](examples/blue.png) | [![蓝油背面](examples/blue-back.png)](examples/blue-back.png) |

- **PLAY BALL** · 红油，100 × 81.60 mm。镜框与笑眼用负空间勾勒，发梢与衣袖用阻焊下覆铜提亮。背面的短句呼应比赛中的轻松与乐观。
- **ONE MORE PITCH** · 蓝油，100 × 56.26 mm。白丝印沿牙齿弧线收束，深蓝咬合线强调紧绷的表情。背面以“一次专注一球”回应坚持训练的主题。

示例文案为设计配文。屏幕颜色仅作示意。参阅[主题构思、双面布局与文字工具](references/theme.md)，了解如何为其他题材选择装饰。

## 安装

推荐 Python 3.12。以下命令使用 Git 和 uv，在 macOS 或 Linux 上安装。

```bash
S="${CODEX_HOME:-$HOME/.codex}/skills/pcb-artwork"
V="$HOME/.local/share/pcb-artwork/venv"
git clone https://github.com/Corele-one/pcb-artwork.git "$S"
uv venv --python 3.12 "$V"
uv pip install --python "$V/bin/python" -r "$S/requirements.txt"
"$V/bin/python" "$S/scripts/test_pcb.py"
```

在新 Codex 会话附上参考图，然后输入

> $pcb-artwork 把这张插画制作成 80 mm 圆角纪念板。保留原图比例，选择合适的阻焊色，重点保留表情。请查看实际 Gerber 回读图，修正细节后交付制造包。

[中文教程与可运行示例](references/usage.md) · [区域选择与配置](references/config.md) · [沉金与暗纹](references/materials.md) · [已有 CAM 局部修改](references/revisions.md)

## 验证范围

默认宽高各不超过 100 mm。双面裸金合计除以扣孔后的单面有效面积，目标上限 19.5%，硬上限 20%。构建后检查预览和分区报告，确认视觉效果后再运行 release 打包八个制造文件。

仅面向无电气功能的艺术板。外部 CAM 支持公制直线填充区域、闭合直线板框和非电镀圆孔。详见[制造规则及检查局限](references/manufacturing.md)。实际下单前请核对板厂能力和 CAM 结果。

## 许可

Skill 代码与文档采用 [MIT](LICENSE) 许可。examples 中的原始截图及渲染图仅展示工作流，原作及角色权利归各自权利人，示例图片不在 MIT 授权范围内。
