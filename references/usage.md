# 中文使用说明

## 安装与运行

将安装 ZIP 解压到 `${CODEX_HOME:-$HOME/.codex}/skills/`，检查只有一层 `pcb-artwork/SKILL.md`。已有同名版本时先移到备份目录。新会话可用 `$pcb-artwork` 调用。以下是 macOS / Linux 示例，Windows 可用同一套 Python 命令，替换虚拟环境的解释器路径。脚本按自身位置找资源。推荐 Python 3.12，依赖版本见 requirements.txt。

```bash
S="${CODEX_HOME:-$HOME/.codex}/skills/pcb-artwork"
V="$HOME/.local/share/pcb-artwork/venv"
P="$V/bin/python"
# 已安装且可用时跳过创建和安装两行
python3.12 -m venv "$V"
"$P" -m pip install -r "$S/requirements.txt"
"$P" "$S/scripts/test_pcb.py"
```

也可用 `uv venv --python 3.12 "$V"` 和 `uv pip install --python "$P" -r "$S/requirements.txt"`。无需把环境或 CAM 存进 Skill。源码版将 S 指向源码根目录。

## 跑通一个完整例子

在新的工作目录运行。示例为程序生成的圆环和偏心孔状负形，演示取样和材料语义。模板里的点、配色和尺寸仅适配此示例。实际项目先换图，再根据观察重写区域。配置字段见 [配置与轮廓](config.md)。

```bash
"$P" "$S/scripts/example.py" demo
"$P" "$S/scripts/pcb.py" assess demo/art.png --long-mm 60
"$P" "$S/scripts/pcb.py" build demo/project.json v01
```

打开 v01/front-compare.png、back.png 和 front-roi-0.png，检查金色圆面内偏心暗孔、白环和独立白点、背面同心暗纹。查看 report.json 的 errors、两面材料统计和 total_pct。只在实际看过且符合目标后执行下一步，记录观察。

```bash
"$P" "$S/scripts/pcb.py" release v01 --review "填入本次实际检查结论"
"$P" "$S/scripts/pcb.py" inspect v01/cam
"$P" "$S/scripts/pcb.py" build v01/project.json replay
```

build 拒绝写入已有目录。正常构建会保留 cam、输入快照、有效规则、配置、回读图和账单，DFM 失败返回非零且不打包。若在解析或建模阶段失败，查终端错误，修正配置后换新目录。release 重新检查配置、预览、制造文件哈希和几何，通过后才写 fabrication.zip。inspect 独立审查已有目录，使用默认规则，详细错误在 errors。自定义工艺以本次构建和发布的报告为准。

## 可以直接发给 Codex 的请求

- `$pcb-artwork 把附件的水墨山川做成 85 mm 长的异形书签。白丝印留云，山体用两档绿油，印章局部沉金。保留飞白，背面放原款识，给我实图对比和八层包。`
- `$pcb-artwork 把这张原创角色插画做成双面挂件。保留表情、发梢和手指，金属扣件用金，衣服暖影不要做金边。顶部留 3 mm 非金属化孔，先看孔区余量。`
- `$pcb-artwork 用这张社团 Logo 做 60 mm 红油纪念章。保留字腔，背面正看年份清楚，背景用疏密点阵。两面总沉金低于 15%，不要为用满预算加粗。`
- `$pcb-artwork 以附件八层 CAM 为基线，只在正面空白处加海浪暗纹。圈出的题字和字腔全部保护，除 GTL 外逐文件锁定。给我差异图、哈希和新增沉金核验。`
