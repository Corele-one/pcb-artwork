# 旧版与标注迭代

先将上一版制造 ZIP 的八个文件放进独立目录，用 inspect 查看。如果出现不支持的原语或缺层，保留源文件，要求可解析的导出或在项目侧补足读入与验证。不要把已镜像的 CAM 当正视底稿再次镜像。

```json
{
  "baseline":"v01/cam",
  "lock_files":["GTS","GTO","GBL","GBS","GBO","GKO","DRL"],
  "front":{"patterns":[{"kind":"waves","pitch":3.2,"width":0.36}]}
}
```

- baseline 与 board 互斥。板框与孔自动逐字节保留。基线模式默认 keep，原铜保留，只允许加覆铜和保护区。未改的面逐文件锁定。lock_files 可显式指定附加锁。比较 SHA256、图形对称差和沉金，不可用重新序列化代替文件保真。
- 在待修改面设 `"mode":"replace"`，指定 edit 选择器或明确 `"whole_side":true`。前者仅重建 edit 内三种材料，省略的材料在该区内会被清除。要保留部分组件时，将其列入该面 locks 选择器数组，或将需要的原材料作为区显式重新加入。先选完整组件和自然断口，纳入必要的工艺避让带。范围外及 locks 内用基线几何复合，回读后逐层检查 lock_xor_mm2。差异超限必须重做。只换材料时同步处理底铜，避免旧线透亮。
- 选择器可为原 CAM 完整组件，例如 `{"component":"opening","probe":{"type":"Point","coordinates":[12,8]}}`。component 可取 copper、opening、silk。probe 也可用面。先核对是否误选大块连通域，锁住字腔和空白时要覆盖其内部。
- 为完全重建保存每一版的目录、输入快照、配置和使用的 Skill 版本。项目文件与制造包分开，交付只使用对应版本的 fabrication.zip。

## 标注截图

先生成或选取和截图匹配的回读版本。每种标注色的含义取自用户要求，颜色和容差取自截图。示例 marks.json 如下。

```json
{"marks":[{"color":"#00ff00","delta":40,"meaning":"只选择圈内小件换材"}],"max_error_mm":0.10}
```

运行 `"$P" "$S/scripts/register.py" v01 front marked.png marks.json selections`。脚本排除标注像素，SIFT 配对后用 RANSAC 估计平移、旋转和等比缩放，输出 overlay.png、毫米级中位误差及闭圈内域 selections.json。标注和原图颜色冲突时重新取色或改用手工对应点。自动匹配不足时可在 JSON 加 anchors 数组，每项为 [[截图x,截图y],[回读图x,回读图y]]，用至少三个分散地标，单位像素。透视图先纠正。

必须看叠加图，核对每圈含义、地标、编号和误差。圈内几何只用作 probe、保护或范围参考，不能把标注笔迹或圆圈直接变成材料。开放箭头和多义标记需看图人工判读。无法消歧时才向用户确认。
