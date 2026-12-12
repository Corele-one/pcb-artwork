# 配置与轮廓

JSON 中的路径相对于配置文件。复制 assets/project.json 后按图替换示例。顶层可用 board、front、back、rules、notes，旧版迭代用 baseline 和 lock_files。notes 可保存文字原文、材料表、判断依据。rules 只覆盖需要变化的 assets/defaults.json 项。长度单位 mm，面积 mm²，角度为度，百分数写 19.5。

## 校准

- 先从图例、拼版、摄影背景中分离两张正视图。对 SVG 等矢量源优先保留原有路径，也可按目标尺寸高分辨率栅格化为 RGBA。脚本由 Pillow 读取并应用 EXIF 方向。原图、外部掩膜保持相同画布。
- 新板需要 front.image 和 board.long_mm。等比缩放正面整幅画布长边，默认矩形，可设 radius 圆角。要按外形贴边利用尺寸，先紧裁画布或按预检外框宽高等比调整 long_mm。outline 接下述选择器，例如 `{"method":"alpha"}`，只取单一外轮廓。内部孔洞须单独确认，cutouts 为选择器数组。holes 是 `[[x,y,直径],…]`，支持多个圆形 NPTH，空数组输出无钻击文件。规则以最终 GKO 包围盒判定。
- 图像采样和 ROI 用原图左上为原点的归一化坐标，向右、向下为正。几何用 mm，正面整幅画布左下为原点，向右、向上为正。已有 CAM 保留原点。背图和基线图等比居中内接实际板框包围盒，需事先校准边缘空白。背面图案按背面正视设计，脚本围绕板框包围盒中轴镜像，背面机械轮廓和孔同步反射。DRL 只用正面制造坐标。
- front/back 可含 image、smooth_mm（保边双边滤波空间尺度）、sigma_color、regions、patterns。背面可省略或只做暗纹。若 image 是中间稿，可加 reference 指向同构图原图，生成 -reference.png。每区必填唯一 name、material、select，可加 review 为 true 生成局部放大图，padding 以 mm 计。见 [材料与预算](materials.md)。

## select 选取方式

| method | 参数与用途 |
|---|---|
| sample | at 为归一化取样点或用 color 写十六进制色值，delta 为 Lab 欧氏色差容许值。避开反光、孔和抗锯齿边缘 |
| hsv / lab | low 与 high 为三通道闭区间，OpenCV 8 位，H 为 0–179，Lab 的 L 缩放至 0–255，a/b 加 128。跨色相零点用 any |
| alpha / mask | alpha 可设 min。mask 的 file 是同尺寸外部掩膜，白有效、黑无效，保留 alpha。可用于书法字形、原图阴影或自定义图案 |
| adaptive / blackhat | radius 加 offset（自适应阈值的灰阶常数）或 threshold（局部暗线响应下限）。用于不均光照、窄暗线 |
| canny / scharr | 前者用 low、high，后者用 threshold。边缘多为双轨，先判断真实边界，细边可配 stroke |
| blend | base、patch、zone 为三个栅格选择器，fade 为毫米过渡宽度。按 zone 内边距平滑混合原轮廓与补丁的有符号距离场，区外保持原像素 |
| all / any | selectors 子选择器数组求交或并，支持嵌套。跨尺度取稳定结构后检查断口 |

每种栅格选择器依次可用 invert、close 和 open 半径、roi、stroke 目标线宽与 prune 短枝长度、subtract 子选择器。最外层 offset_mm 对矢量做有符号偏移。默认空选区报错，确实允许空区才用 optional。矢量选择可直接写 `{"geometry": GeoJSON多边形对象}`，坐标按上述 mm 定义。不要用大量手写点描摹主体。

例子只说明结构，参数要按图采样。ROI 是探针，返回所有碰到探针的完整连通域。

```json
{"name":"雕刻暗槽","material":"dark","review":true,
 "select":{"method":"blackhat","radius":0.55,"threshold":36,
           "roi":[0.41,0.30,0.44,0.34],"stroke":0.20,"prune":0.32}}
```

## 边界控制

对实心色块先从源图找外轮廓，按轮廓树深度奇偶恢复孔和岛。可先按遮挡边、邻域色差隔开误连域，再用小探针取材。避免用矩形裁切所有通道。自然变宽的毛笔线直接保留实心宽度，仅对明确的单线使用骨架。可比较多组尺度下的响应，将高曲率拐角、收笔及重要小块单列，减小 simplify 后回读检查。局部补笔在连贯轮廓之间过渡，交接处重新检查缺口、残铜和重复边线。

对极细、粘连或需要特别造型的区域，可在项目侧生成二值掩膜。用扩张上下文计算两套掩膜，取前景距离变换减背景距离变换，按到修复边界的距离平滑混合两套有符号场，零等值线作新边界。逐个对照 ROI 外完整轮廓再导入 mask。低分辨率描摹缺少证据时用更清楚的原稿，不靠插值证明特征存在。
