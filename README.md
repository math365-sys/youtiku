# 优题库 · 个人题库工作台

一个单文件（`优题库.html`）的高中数学个人题库与备课工作台，双击即可在浏览器中打开使用，无需安装、无需服务器。

## 主要功能

- **题库管理**：按章节 / 年级学科 / 来源组织题目，支持题干、答案、来源、复核备注全文搜索
- **题目状态**：`确定` / `待确认` / `待补答案` / `无法识别` 四档；竞赛题只有题面、暂无答案与解析的一律标「待补答案」（答案与解析留空，备注以【缺答案·缺解析】开头），可在状态里一键筛出，首页概览与待复核队列分别计数
- **分页浏览**：题目列表真分页，每页只渲染 12 题（可切 12 / 24 / 48），带首页 / 上一页 / 页码 / 下一页 / 末页与跳页；按多级知识点分类视图按节点折叠、每节点首批 12 题，翻页不卡
- **LaTeX 公式**：本地 KaTeX 0.16.11，行内 `$...$` 与独立 `$$...$$` 断网正常显示
- **TikZ 图形**：题目 `figure` 字段支持 `\begin{tikzpicture}...\end{tikzpicture}`，即写即看、矢量放大不糊；编辑弹窗内置三角形 / 圆与切线 / 坐标系 / 向量 / 角等模板
- **上传图重绘为 TikZ**：编辑题目上传配图后，点每张图上的「重绘 TikZ」，调用视觉大模型照原图生成 TikZ 源码；左侧原图、右侧实时预览，教师核对无误再「采用并替换」，原图保留作对照
- **题目录入与解析**：粘贴讲义文本批量入库，可接兼容 OpenAI 的视觉模型做 AI 解析，结果进入「待复核队列」人工确认，坚持 **AI 解析 · 人工验证**
- **双向细目表**：按章节与题型统计题量分布，辅助组卷与命题
- **备课篮与组卷**：一键生成课堂讲义、试卷与答题卡，支持导出 HTML / Markdown / LaTeX
- **竞赛 / 强基结构模板**：内置联赛一试（120 分）、联赛加试二试（180 分）、CMO 决赛（126 分）、赛区预赛（120 分）、强基计划（中科大式 100 分）、竞赛培优专题（100 分）等官方赛制结构；支持**同题型内变分值**（如一试解答题 16/20/20 分），分值表与实际卷面自检一致
- **讲义 / 试卷 PPT 导出**：导出 PPT 数据包 JSON → 本地 `tools/export_pptx.py` 生成 `.pptx`（16:9），公式与中文由 TeX 渲染为高清整页图，封面 / 章节页 / 答案速查表为原生可编辑文字，每页题干答案原文写入演讲者备注
- **印刷级 PDF**：导出的 `.tex` 含完整 TikZ 源码，可用 `tools/tikz_build.py pdf` 在本机 TeX Live 编译为矢量印刷 PDF
- **数据备份**：题库数据导出 / 导入，防止浏览器清理导致丢失

## 使用方式

1. 下载 `优题库.html` 和 `libs/` 目录（两者放同一级）
2. 用 Chrome / Edge 等现代浏览器打开 `优题库.html`
3. 数据保存在浏览器本地（localStorage），换电脑或清理浏览器前请先导出备份

> AI 解析与「上传图 → TikZ 重绘」需自行填写 Base URL、视觉模型 ID 与 API Key，仅保存在本机浏览器中。公式、TikZ 渲染与本地编译均不依赖网络。

## 录题流程（推荐）

**页面内录入**（智能录题）：上传 PDF / Word / 图片 → 本地提取 → AI 解析或导出拆题指令 → 预览查重 → 核对后入库。ID 按 `SX-` 系列连续生成；无答案题自动标「待补答案」并加【缺答案·缺解析】备注；「核对无误」只会把有答案题标「确定」。

**批量入库**（新试卷整批）：把题目整理成 JSON 数组（或 `{"questions":[...]}`），使用统一入口 `tools/ingest.py`：

```bash
python tools/ingest.py --check                         # 全库体检（ID/字段/LaTeX/TikZ/状态/查重）
python tools/ingest.py --json 新批次.json --dry-run    # 预演校验，不写入
python tools/ingest.py --json 新批次.json --name 新批次 # 自动备份→校验→合并 SEED→写批次 JSON
```

新写的 Python 入库脚本也可直接 `from tools.ingest import ingest; ingest(QS, "批次名", html_path=HTML, out_json=OUT_JSON)`，无需再复制 SEED 合并样板；既有 21 个 `_ingest_*.py` 均已统一改为此入口（含自动备份、ID/公式/查重校验）。注意：修改 `优题库.html` 后，浏览器需清除 `localStorage` 键 `wb_math_question_bank_v1` 并刷新，或导入导出备份同步。

## 组卷与 PPT 生成流程

### 1. 组卷

在「智能备课」页设定条件 → 选结构模板 → 点「生成」。右侧实时预览卷面，下方「双向细目表」与「结构健康」自检给出题量、分值、知识点覆盖与难度梯度的诊断。

结构模板分三组：

| 组 | 模板 | 结构 | 总分 |
| :-- | :-- | :-- | --: |
| 常规 | 自由组卷 / 联赛模拟 / 月考标准 / 周测小卷 | 按题量或固定配比 | 视模板 |
| 竞赛 | 联赛一试 | 8 填空×8 + 3 解答（16/20/20） | 120 |
| 竞赛 | 联赛加试二试 | 4 解答（40/40/50/50） | 180 |
| 竞赛 | CMO 决赛 | 6 解答×21 | 126 |
| 竞赛 | 赛区预赛 | 8 选择×4 + 6 填空×8 + 3 解答（14/13/13） | 120 |
| 竞赛 | 竞赛培优专题 | 4 填空×10 + 2 解答×30 | 100 |
| 强基 | 强基计划（中科大式） | 14 填空×6 + 1 解答×16 | 100 |

> 分值依据官方赛制；「自定义结构」里可写 `3×16,20,20` 实现同题型变分值。

### 2. 导出 PPT 数据包

点「导出 PPT 数据包」得到 `<标题>_PPT数据包.json`，内含卷面元信息（学校 / 学期 / 时长 / 模板 / 总分）与每道题的题干、选项、答案、解析、TikZ 源码、配图、逐题分值。

### 3. 生成 .pptx

```bash
python tools/export_pptx.py 卷子_PPT数据包.json          # → 卷子.pptx
python tools/export_pptx.py 卷子_PPT数据包.json -o 竞赛卷.pptx --per-page 1 --dpi 200
python tools/export_pptx.py --from-html 优题库.html --tpl league1   # 不导出数据包，直接从题库组卷
```

依赖：本机 TeX Live（含 `xelatex`、`pdftoppm`）+ Node.js 18+；首次需在 `tools/` 目录执行 `npm install pptxgenjs`。

产物结构：封面 → 分题型章节页 → 每题一页（题目页为 200 dpi 整页高清图，公式与中文 100% 保真）→ 答案速查表 → 结束页。封面、章节页、答案速查表是**原生可编辑文字**；题目页文字在 PPT 内不可编辑，但每页的题干 / 选项 / 答案 / 解析原文都写入了**演讲者备注**，可直接复制检索。需要可编辑正文时请用 HTML / Markdown / LaTeX 导出。

## 本地 TeX 工具（可选，需本机装 TeX Live）

```bash
python tools/tikz_build.py svg --code '\begin{tikzpicture}\draw (0,0)--(2,1);\end{tikzpicture}' --out a.svg
python tools/tikz_build.py cache          # 给题库中带 TikZ 的题预编译 figureSvg 缓存，双击 HTML 秒开
python tools/tikz_build.py pdf 导出文件.tex   # 编译为印刷级 PDF
```

## 目录

```
优题库.html            # 全部代码与页面，单文件应用
libs/katex/            # KaTeX 0.16.11（字体已内联），断网显示公式
libs/tikzjax/          # TikZ 离线渲染引擎（wasm + TeX 数据包内联），断网即写即看
tools/ingest.py        # 统一入库与体检（校验/备份/合并 SEED/批次 JSON）
tools/tikz_build.py    # 本机 TeX Live 编译 TikZ→SVG / .tex→PDF
tools/export_pptx.py   # PPT 数据包（或题库）→ LaTeX 页面 → PNG → .pptx
tools/pptx_build.js    # pptxgenjs 组装：封面/章节页/题图/答案速查表
tools/node_modules/    # pptxgenjs 依赖（npm install pptxgenjs）
```
