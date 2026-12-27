# 优题库 · 个人题库工作台

一个单文件（`优题库.html`）的高中数学个人题库与备课工作台，双击即可在浏览器中打开使用，无需安装、无需服务器。

## 主要功能

- **题库管理**：按章节 / 年级学科 / 来源组织题目，支持题干、答案、来源、复核备注全文搜索
- **分页浏览**：题目列表真分页，每页只渲染 12 题（可切 12 / 24 / 48），带首页 / 上一页 / 页码 / 下一页 / 末页与跳页；按多级知识点分类视图按节点折叠、每节点首批 12 题，翻页不卡
- **LaTeX 公式**：本地 KaTeX 0.16.11，行内 `$...$` 与独立 `$$...$$` 断网正常显示
- **TikZ 图形**：题目 `figure` 字段支持 `\begin{tikzpicture}...\end{tikzpicture}`，即写即看、矢量放大不糊；编辑弹窗内置三角形 / 圆与切线 / 坐标系 / 向量 / 角等模板
- **上传图重绘为 TikZ**：编辑题目上传配图后，点每张图上的「重绘 TikZ」，调用视觉大模型照原图生成 TikZ 源码；左侧原图、右侧实时预览，教师核对无误再「采用并替换」，原图保留作对照
- **题目录入与解析**：粘贴讲义文本批量入库，可接兼容 OpenAI 的视觉模型做 AI 解析，结果进入「待复核队列」人工确认，坚持 **AI 解析 · 人工验证**
- **双向细目表**：按章节与题型统计题量分布，辅助组卷与命题
- **备课篮与组卷**：一键生成课堂讲义、试卷与答题卡，支持导出 HTML / Markdown / LaTeX
- **印刷级 PDF**：导出的 `.tex` 含完整 TikZ 源码，可用 `tools/tikz_build.py pdf` 在本机 TeX Live 编译为矢量印刷 PDF
- **数据备份**：题库数据导出 / 导入，防止浏览器清理导致丢失

## 使用方式

1. 下载 `优题库.html` 和 `libs/` 目录（两者放同一级）
2. 用 Chrome / Edge 等现代浏览器打开 `优题库.html`
3. 数据保存在浏览器本地（localStorage），换电脑或清理浏览器前请先导出备份

> AI 解析与「上传图 → TikZ 重绘」需自行填写 Base URL、视觉模型 ID 与 API Key，仅保存在本机浏览器中。公式、TikZ 渲染与本地编译均不依赖网络。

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
tools/tikz_build.py    # 本机 TeX Live 编译 TikZ→SVG / .tex→PDF
```
