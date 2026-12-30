# -*- coding: utf-8 -*-
r"""组卷 PPTX 生成工具（依赖本机 TeX Live + Node/pptxgenjs，无需联网）

用法：
  python tools/export_pptx.py 数据包.json                 # 从页面导出的 PPT 数据包生成
  python tools/export_pptx.py 数据包.json -o 卷子.pptx    # 指定输出名
  python tools/export_pptx.py --from-html 优题库.html --tpl league1 --count 11
                                                    # 直接从题库组卷并生成

原理：
  页面「导出 PPT 数据包」→ 本工具把每道题排成整页 LaTeX → xelatex 编译 PDF
  → pdftoppm 转 200dpi PNG → 交给 tools/pptx_build.js（pptxgenjs）组装 .pptx

说明：
  - 题目页为整页高清图，公式与中文 100% 保真；文字不可在 PPT 内编辑。
  - 每页的题干/答案原文会写入「演讲者备注」，可在 PPT 中复制检索。
  - 封面、章节页、答案速查表为原生可编辑文字。
"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXDIRS = [r"D:/texlive/2023/bin/windows", r"C:/texlive/2023/bin/windows"]
NODE_MODULES = os.path.join(ROOT, "tools", "node_modules")

# ---------------------------------------------------------------- 基础工具


def tex_bin(name):
    p = shutil.which(name)
    if p:
        return p
    for d in TEXDIRS:
        q = os.path.join(d, name + ".exe")
        if os.path.isfile(q):
            return q
    raise RuntimeError("未找到 %s，请安装 TeX Live 或加入 PATH" % name)


def run(cmd, cwd=None, timeout=300):
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        log = ""
        for lf in ("job.log", "*.log"):
            for f in os.listdir(cwd) if cwd and os.path.isdir(cwd) else []:
                if f.endswith(".log"):
                    log += open(os.path.join(cwd, f), encoding="utf-8", errors="replace").read()[-3000:]
                    break
            break
        raise RuntimeError("命令失败 %s\n%s" % (" ".join(cmd), (log or r.stdout)[-3000:]))
    return r.stdout


# ---------------------------------------------------------------- LaTeX 转义

MATH_SPLIT = re.compile(r"(\$\$.*?\$\$|\$[^$]*\$|\\\[[\s\S]*?\\\])", re.S)
SPECIAL = {"&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
           "$": r"\$", "&": r"\&", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def escape_text(s):
    """转义 LaTeX 文本中的特殊字符（数学段之外才调用）"""
    out = []
    for ch in s:
        out.append(SPECIAL.get(ch, ch))
    return "".join(out)


def tex_inline(s):
    """把题干/答案里的 $...$ 数学原样保留，其余部分做 LaTeX 转义"""
    s = str(s or "")
    parts = MATH_SPLIT.split(s)
    out = []
    for i, p in enumerate(parts):
        if i % 2 == 1:          # 数学段，原样
            out.append(p)
        else:
            out.append(escape_text(p))
    return "".join(out)


def tex_par(s):
    """段落级文本：保留数学，允许换行"""
    lines = str(s or "").split("\n")
    return "\\\\\n".join(tex_inline(l) for l in lines)


def strip_fences(code):
    code = re.sub(r"^```(?:tikz|latex|tex)\s*", "", str(code or "").strip(), flags=re.I)
    code = re.sub(r"\s*```$", "", code)
    return code.strip()


def is_tikz(code):
    return bool(re.search(r"\\begin\s*\{(tikzpicture|axis|tikzcd)\}", str(code or "")))


# ---------------------------------------------------------------- 页面 LaTeX

PREAMBLE = r"""\documentclass[14pt]{extarticle}
\usepackage[UTF8,fontset=windows]{ctex}
\usepackage{amsmath,amssymb,graphicx}
\usepackage{tikz}
\usetikzlibrary{calc,angles,quotes,arrows.meta,positioning,intersections,patterns,decorations.pathreplacing,bending}
\usepackage[paperwidth=13.333in,paperheight=7.5in,margin=0.42in]{geometry}
\usepackage{xcolor}
\usepackage{adjustbox}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{7pt}
\definecolor{ink}{HTML}{1C2430}
\definecolor{sub}{HTML}{5B6B7F}
\definecolor{brand}{HTML}{1D4ED8}
\definecolor{rule}{HTML}{D8E0EA}
\definecolor{ansbg}{HTML}{F1F5FD}
\renewcommand{\baselinestretch}{1.42}
\pagestyle{empty}
"""


def page_template(body, head=None, foot=None, center=False):
    parts = [PREAMBLE, "\n", r"\begin{document}", "\n", r"\color{ink}", "\n"]
    if head:
        parts.append(
            r"{\color{sub}\small " + tex_inline(head) + r"}" "\n"
            r"{\color{rule}\hrule height 0.6pt}" "\n" r"\vspace{9pt}" "\n")
    if center:
        # 用 \vfill 前后夹持实现垂直居中；若正文含图片则改为顶部对齐，避免大图被顶出页面
        if "\\includegraphics" not in body:
            parts.append(r"\vspace*{\fill}" + "\n")
    parts.append(body)
    if center and "\\includegraphics" not in body:
        parts.append(r"\vspace*{\fill}" + "\n")
    if foot:
        parts.append(r"\vfill" + "\n" + r"{\color{sub}\footnotesize " + tex_inline(foot) + r"}" + "\n")
    parts.append(r"\end{document}" + "\n")
    return "".join(parts)


OPT_SPLIT = re.compile(r"(?=[A-D]\s*[.．、])")


def tex_options(opt):
    """选择题选项：题库用全角空格分隔 A/B/C/D，改为竖排两列更清晰"""
    s = str(opt or "").strip()
    if not s:
        return ""
    parts = [p for p in OPT_SPLIT.split(s) if p.strip()]
    if len(parts) < 2:
        return tex_par(s)
    # 每行两个选项
    lines = []
    for i in range(0, len(parts), 2):
        lines.append("　".join(tex_inline(p).strip() for p in parts[i:i + 2]))
    return "\\begin{tabular}{@{}ll@{}}" + " \\\\ ".join(lines) + "\\end{tabular}"


def render_q_body(q, with_ans=False, is_teacher=False, img_dir=None, img_counter=None):
    """一道题的 LaTeX 正文"""
    parts = []
    score = q.get("score") or 0
    head = r"\textbf{%d.}" % int(q.get("no") or 0)
    if score:
        head += r"{\color{sub}（%d 分）}\quad " % int(score)
    parts.append(head + tex_inline(q.get("stem") or "") + r"\par")
    if q.get("options"):
        parts.append(r"\vspace{2pt}" + tex_options(q.get("options")) + r"\par")
    # 图形：TikZ 直接内联；位图落盘后 includegraphics
    fig = q.get("figure") or ""
    if fig and is_tikz(fig):
        parts.append(r"\begin{center}\small " + strip_fences(fig) + r"\end{center}")
    elif fig:
        parts.append(r"{\color{sub}\footnotesize [图形说明：" + tex_inline(fig.replace("\n", " ")) + "]}")
    for im in (q.get("images") or []):
        src = im.get("src") or ""
        if not src or im.get("redrawn"):
            continue
        if img_dir is None:
            continue
        img_counter[0] += 1
        fn = "img%02d.png" % img_counter[0]
        try:
            if src.startswith("data:"):
                b64 = src.split(",", 1)[1]
                with open(os.path.join(img_dir, fn), "wb") as f:
                    f.write(base64.b64decode(b64))
            else:
                continue
        except Exception:
            continue
        cap = tex_inline(im.get("caption") or "")
        parts.append(r"\begin{center}\includegraphics[width=0.55\linewidth]{img/" + fn + r"}"
                     + (r"\\[2pt]{\color{sub}\footnotesize " + cap + r"}" if cap else "")
                     + r"\end{center}")
    if with_ans:
        ans = tex_inline(q.get("answer") or "原资料未提供")
        ana = q.get("analysis") or ""
        inner = (r"{\color{brand}\textbf{答案：}}" + ans + r"\par")
        if ana:
            inner += r"\vspace{3pt}{\color{ink}\textbf{解析：}}" + tex_inline(ana) + r"\par"
        elif is_teacher:
            inner += r"{\color{sub}原资料未提供解析}\par"
        # colorbox 自带 2×fboxsep 内边距，parbox 再扣 2×fboxsep，共 4×fboxsep
        parts.append(r"\noindent\begingroup\setlength{\fboxsep}{8pt}"
                     r"\colorbox{ansbg}{\parbox[t]{\dimexpr\linewidth-4\fboxsep\relax}{" + inner + r"}}"
                     r"\endgroup" "\n")
    else:
        # 学生版：留答题区（按分值给高度），并给出填空/选择作答提示
        sc = q.get("score") or 0
        if q.get("type") == "选择题":
            parts.append(r"\vspace{4pt}{\color{sub}\noindent 答：\underline{\hspace{1.2cm}}}" "\n")
        else:
            h = min(150, max(60, sc * 4))
            parts.append(r"\vspace{4pt}" + "\n" +
                         r"\noindent{\color{rule}\rule{\linewidth}{0.4pt}}" + "\n" +
                         r"\vspace{%dpt}" % h + "\n" +
                         r"\noindent{\color{rule}\rule{\linewidth}{0.4pt}}" + "\n")
    return "\n".join(parts)


def build_tex_pages(data, workdir, per_page=1):
    """把题目排成若干页 LaTeX，返回 [(tex, img)] 列表"""
    qs = data.get("questions") or []
    meta = data.get("meta") or {}
    with_ans = bool(data.get("withAns"))
    is_teacher = bool(data.get("isTeacher"))
    head = "  ·  ".join([x for x in [meta.get("school"), meta.get("term")] if x])
    foot = "  ·  ".join([x for x in [meta.get("tplLabel"), ("满分 %s 分" % meta.get("total")) if meta.get("total") else ""] if x])

    img_dir = os.path.join(workdir, "img")
    os.makedirs(img_dir, exist_ok=True)
    img_counter = [0]
    pages = []
    i = 0
    while i < len(qs):
        chunk = qs[i:i + per_page]
        body = "\n\n".join(render_q_body(q, with_ans, is_teacher, img_dir, img_counter) for q in chunk)
        # 单题独占一页时垂直居中；学生版（含答题区）一律顶部对齐，避免缩放
        is_center = (per_page == 1) and with_ans and ("\\includegraphics" not in body)
        pages.append(page_template(body, head, foot, center=is_center))
        i += per_page
    return pages


# ---------------------------------------------------------------- 渲染流程


def tex_to_png(tex_text, workdir, name, dpi=200):
    """编译单个 LaTeX 页 → PNG，返回 PNG 绝对路径

    题目过长时 LaTeX 会溢出到第 2、3 页，导致内容被截断。
    这里先编译一次探测页数：若超过 1 页，改用 \resizebox 等比缩放到单页，
    保证每道题在 PPT 里完整可见。
    """
    tex_path = os.path.join(workdir, name + ".tex")
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(tex_text)
    run([tex_bin("xelatex"), "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], workdir)
    pdf = os.path.join(workdir, name + ".pdf")
    if not os.path.isfile(pdf):
        raise RuntimeError("未生成 PDF: " + pdf)
    log = os.path.join(workdir, name + ".log")
    pages = 1
    if os.path.isfile(log):
        txt = open(log, encoding="utf-8", errors="replace").read()
        m = re.search(r"Output written on .*?\((\d+) pages?\)", txt)
        if m:
            pages = int(m.group(1))
    if pages > 1:
        # 内容超出一页：整体等比缩放到一页，保证题目完整可见
        # 做法：把正文包进 savebox 量出自然尺寸，再用 \resizebox 按比例缩到页宽
        scaled = tex_text.replace(
            r"\begin{document}",
            r"\begin{document}" "\n"
            r"\newsavebox{\bodybox}" "\n"
            r"\sbox{\bodybox}{\begin{minipage}{\textwidth}" "\n",
            1)
        # 缩放：先按页高等比缩放，再确保宽度不超页宽（必要时再按宽度收一次）
        scaled = scaled.replace(
            r"\end{document}",
            r"\end{minipage}}" "\n"
            r"\noindent\begin{adjustbox}{max totalsize={\textwidth}{\dimexpr\textheight-12pt\relax},center}" "\n"
            r"\usebox{\bodybox}" "\n"
            r"\end{adjustbox}" "\n"
            r"\end{document}",
            1)
        # 去掉居中用的弹性空白（缩放后无意义）
        scaled = scaled.replace(r"\vspace*{\fill}", "")
        with open(tex_path, "w", encoding="utf-8") as f:
            f.write(scaled)
        run([tex_bin("xelatex"), "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], workdir)
        log2 = os.path.join(workdir, name + ".log")
        if os.path.isfile(log2):
            txt = open(log2, encoding="utf-8", errors="replace").read()
            m = re.search(r"Output written on .*?\((\d+) pages?\)", txt)
            if m and int(m.group(1)) > 1:
                raise RuntimeError("题目内容过长，缩放后仍超过一页（%s）" % name)
    run([tex_bin("pdftoppm"), "-png", "-r", str(dpi), "-singlefile", name + ".pdf", os.path.join(workdir, name)], workdir)
    png = os.path.join(workdir, name + ".png")
    if not os.path.isfile(png):
        raise RuntimeError("未生成 PNG: " + png)
    return png


def build_pptx(data, out_path, per_page=1, dpi=200, keep_dir=None):
    workdir = keep_dir or tempfile.mkdtemp(prefix="pptx_")
    os.makedirs(workdir, exist_ok=True)
    try:
        pages = build_tex_pages(data, workdir, per_page)
        slides = []
        # 封面
        slides.append({"kind": "cover", "note": data.get("coverNote", "")})
        # 章节页（按题型分段时插入）
        qs = data.get("questions") or []
        by_type = {}
        for q in qs:
            by_type.setdefault(q.get("type") or "题目", []).append(q)
        type_order = []
        for q in qs:
            t = q.get("type") or "题目"
            if t not in type_order:
                type_order.append(t)
        # 逐段渲染，每段一个章节页
        seg_pages = []
        for t in type_order:
            sub = dict(data)
            sub["questions"] = by_type[t]
            seg_pages.append((t, by_type[t], build_tex_pages(sub, workdir, per_page)))
        for t, subqs, pgs in seg_pages:
            slides.append({"kind": "section", "title": t,
                           "subtitle": "共 %d 题" % len(subqs)})
            for idx, tex in enumerate(pgs):
                png = tex_to_png(tex, workdir, "seg_%d_%d" % (type_order.index(t), idx), dpi)
                rel = os.path.relpath(png, workdir)
                slides.append({"kind": "image", "img": rel, "title": t,
                               "headSub": "第 %d / %d 题" % (idx * per_page + 1, len(subqs)),
                               "notes": plain_notes(subqs[idx * per_page:(idx + 1) * per_page])})
        # 答案速查（教师版）
        if data.get("isTeacher"):
            rows = []
            for q in qs:
                rows.append([str(q.get("no")), plain_one(q.get("answer") or "原资料未提供")])
            slides.append({"kind": "answers", "title": "答案速查",
                           "rows": rows, "notes": "答案速查表"})
        slides.append({"kind": "ending", "title": "本卷结束",
                       "subtitle": (data.get("meta") or {}).get("school") or ""})

        manifest = {
            "out": os.path.basename(out_path),
            "title": data.get("title") or "优题库组卷",
            "subtitle": data.get("subtitle") or (data.get("meta") or {}).get("term") or "",
            "meta": data.get("meta") or {},
            "slides": slides,
        }
        mpath = os.path.join(workdir, "manifest.json")
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)

        node = shutil.which("node")
        if not node:
            raise RuntimeError("未找到 node，请安装 Node.js 18+")
        build_js = os.path.join(ROOT, "tools", "pptx_build.js")
        if not os.path.isdir(NODE_MODULES):
            raise RuntimeError("缺少 pptxgenjs，请先在 tools 目录执行 npm install pptxgenjs")
        env = dict(os.environ)
        env["NODE_PATH"] = NODE_MODULES + os.pathsep + env.get("NODE_PATH", "")
        r = subprocess.run([node, build_js, mpath], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace", env=env, cwd=workdir)
        print(r.stdout)
        if r.returncode != 0:
            raise RuntimeError("PPTX 组装失败:\n" + r.stdout[-3000:])
        # 产物已在 workdir/out，挪到目标位置
        produced = os.path.join(workdir, manifest["out"])
        if os.path.abspath(produced) != os.path.abspath(out_path):
            shutil.move(produced, out_path)
        return out_path, len(slides)
    finally:
        if not keep_dir:
            shutil.rmtree(workdir, ignore_errors=True)


PLAIN_SYMBOLS = [
    (r"\prod\limits", "∏"), (r"\sum\limits", "∑"), (r"\int\limits", "∫"),
    (r"\prod", "∏"), (r"\sum", "∑"), (r"\infty", "∞"),
    (r"\subseteq", "⊆"), (r"\subset", "⊂"), (r"\notin", "∉"), (r"\ni", "∋"),
    (r"\lfloor", "⌊"), (r"\rfloor", "⌋"), (r"\lceil", "⌈"), (r"\rceil", "⌉"),
    (r"\leq", "≤"), (r"\geq", "≥"), (r"\neq", "≠"), (r"\approx", "≈"),
    (r"\equiv", "≡"), (r"\sim", "∼"), (r"\times", "×"), (r"\div", "÷"),
    (r"\mp", "∓"),
    (r"\cdots", "⋯"), (r"\ldots", "…"), (r"\dots", "…"), (r"\cdot", "·"),
    (r"\rightarrow", "→"),
    (r"\Rightarrow", "⇒"), (r"\Leftarrow", "⇐"), (r"\Leftrightarrow", "⇔"),
    (r"\mathbb{R}", "ℝ"), (r"\mathbb{N}", "ℕ"), (r"\mathbb{Z}", "ℤ"),
    (r"\perp", "⊥"), (r"\parallel", "∥"), (r"\angle", "∠"), (r"\triangle", "△"),
    (r"\alpha", "α"), (r"\beta", "β"), (r"\gamma", "γ"),
    (r"\theta", "θ"), (r"\lambda", "λ"), (r"\mu", "μ"), (r"\sigma", "σ"),
    (r"\omega", "ω"), (r"\Delta", "Δ"), (r"\Gamma", "Γ"), (r"\Omega", "Ω"),
    (r"\varepsilon", "ε"), (r"\varphi", "φ"), (r"\emptyset", "∅"), (r"\varnothing", "∅"),
    (r"\overline", "‾"), (r"\underline", "_"), (r"\sqrt", "√"),
    (r"\left", ""), (r"\right", ""), (r"\displaystyle", ""),
    (r"\mathrm", ""), (r"\mathbf", ""), (r"\boldsymbol", ""), (r"\mathbb", ""),
    (r"\quad", " "), (r"\qquad", "  "), (r"\!", ""), (r"\,", " "), (r"\;", " "),
]


def plain_one(s):
    """把 LaTeX 转成可读纯文本（用于备注与答案速查表，尽量保留符号含义）"""
    s = str(s or "")
    s = re.sub(r"\$\$(.+?)\$\$", r"\1", s, flags=re.S)
    s = re.sub(r"\$([^$]*)\$", r"\1", s)
    # 分数优先处理：\dfrac{a}{b} / \frac{a}{b} → (a)/(b)
    for _ in range(6):
        s2 = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"(\1)/(\2)", s)
        if s2 == s:
            break
        s = s2
    # 无花括号简写：\dfrac n2 → (n)/(2)；\dfrac12 → (1)/(2)
    for _ in range(4):
        s2 = re.sub(r"\\[dt]?frac\s*([A-Za-z])\s*(\d)", r"(\1)/(\2)", s)
        s2 = re.sub(r"\\[dt]?frac\s*(\d)\s*([A-Za-z])", r"(\1)/(\2)", s2)
        s2 = re.sub(r"\\[dt]?frac\s*(\d)\s*(\d)", r"(\1)/(\2)", s2)
        if s2 == s:
            break
        s = s2
    # 残留的 \dfrac/\tfrac/\frac 命令名（参数已丢失时）去掉斜杠
    s = re.sub(r"\\[dt]?frac", "", s)
    for pat, rep in PLAIN_SYMBOLS:
        s = s.replace(pat, rep)
    # 易与其它命令前缀冲突的短命令（\le/\ge/\ne/\in/\cup…），用词边界处理
    for pat, rep in ((r"\\le(?![a-zA-Z])", "≤"), (r"\\ge(?![a-zA-Z])", "≥"),
                     (r"\\ne(?![a-zA-Z])", "≠"), (r"\\in(?![a-zA-Z])", "∈"),
                     (r"\\cup(?![a-zA-Z])", "∪"), (r"\\cap(?![a-zA-Z])", "∩"),
                     (r"\\pi(?![a-zA-Z])", "π"), (r"\\pm(?![a-zA-Z])", "±"),
                     (r"\\mid(?![a-zA-Z])", "|"), (r"\\to(?![a-zA-Z])", "→")):
        s = re.sub(pat, lambda _m, _r=rep: _r, s)
    # 剩余命令：保留名字（\alpha → alpha），总比删掉可读性信息好
    s = re.sub(r"\\([a-zA-Z]+)", r"\1", s)
    s = s.replace("\\{", "{").replace("\\}", "}")
    s = s.replace("\\%", "%").replace("\\&", "&").replace("\\#", "#")
    s = s.replace("\\_", "_").replace("\\$", "$").replace("\\,", " ").replace("\\;", " ")
    s = s.replace("{", "").replace("}", "").replace("$", "")
    # 常见符号名 → 符号
    for name, sym in (("cdots", "⋯"), ("ldots", "…"), ("dots", "…"),
                       ("ge", "≥"), ("le", "≤"), ("ne", "≠"), ("pm", "±"),
                       ("mid", "|"), ("nmid", "∤"), ("cdot", "·"), ("times", "×")):
        s = re.sub(r"(?<![A-Za-z])" + name + r"(?![A-Za-z])", sym, s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def plain_notes(chunk):
    out = []
    for q in chunk:
        out.append("第 %s 题：%s" % (q.get("no"), plain_one(q.get("stem"))))
        if q.get("options"):
            out.append("选项：" + plain_one(q.get("options")))
        if q.get("answer"):
            out.append("答案：" + plain_one(q.get("answer")))
        if q.get("analysis"):
            out.append("解析：" + plain_one(q.get("analysis")))
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- 从 HTML 组卷


def load_seed(html_path):
    s = open(html_path, encoding="utf-8").read()
    m = re.search(r"const SEED=(\[.*?\]);\n", s, re.S)
    if not m:
        raise RuntimeError("未在 HTML 中找到 SEED")
    return json.loads(m.group(1))


def pick_from_seed(seed, tpl, count, seednum=2026, only_sure=True):
    """按题型配额抽题（简化版 pickBySpec：知识点轮转 + 难度梯度）"""
    pools = {"填空题": [], "解答题": [], "选择题": []}
    for q in seed:
        if only_sure and q.get("status") != "确定":
            continue
        pools.setdefault(q.get("type") or "解答题", []).append(q)
    for k in pools:
        pools[k].sort(key=lambda q: (q.get("difficulty") or 3, q.get("id") or ""))
    picked, used = [], set()
    plan = []
    if tpl == "league1":
        plan = [("填空题", 8), ("解答题", 3)]
    elif tpl == "league2":
        plan = [("解答题", 4)]
    elif tpl == "cmo":
        plan = [("解答题", 6)]
    elif tpl == "qiangji":
        plan = [("填空题", 14), ("解答题", 1)]
    elif tpl == "prelim":
        plan = [("选择题", 8), ("填空题", 6), ("解答题", 3)]
    elif tpl == "camp":
        plan = [("填空题", 4), ("解答题", 2)]
    else:
        plan = [("填空题", max(1, count // 3)), ("解答题", max(1, count - count // 3))]
    for t, n in plan:
        cand = [q for q in pools.get(t, []) if q.get("id") not in used]
        # 知识点轮转
        groups = {}
        for q in cand:
            kp = (q.get("knowledgePath") or [q.get("chapter") or ""])[-1]
            groups.setdefault(kp, []).append(q)
        ordered, round = [], 0
        while True:
            added = False
            for k in sorted(groups):
                if round < len(groups[k]):
                    ordered.append(groups[k][round])
                    added = True
            if not added:
                break
            round += 1
        for q in ordered[:n]:
            used.add(q.get("id"))
            picked.append(q)
    # 变分值表
    scores = {
        "league1": {"填空题": [8] * 8, "解答题": [16, 20, 20]},
        "league2": {"解答题": [40, 40, 50, 50]},
        "cmo": {"解答题": [21] * 6},
        "qiangji": {"填空题": [6] * 14, "解答题": [16]},
        "prelim": {"选择题": [4] * 8, "填空题": [8] * 6, "解答题": [14, 13, 13]},
        "camp": {"填空题": [10] * 4, "解答题": [30, 30]},
    }.get(tpl, {})
    cnt = {}
    out = []
    for i, q in enumerate(picked):
        t = q.get("type")
        k = cnt.get(t, 0)
        cnt[t] = k + 1
        sc = (scores.get(t) or [0])[k] if k < len(scores.get(t) or []) else 0
        out.append({
            "no": i + 1, "id": q.get("id"), "type": t, "score": sc,
            "chapter": q.get("chapter") or "", "grade": q.get("grade") or "",
            "knowledge": q.get("knowledgePath") or [], "difficulty": q.get("difficulty") or 0,
            "stem": q.get("stem") or "", "options": q.get("options") or "",
            "answer": q.get("answer") or "", "analysis": q.get("analysis") or "",
            "figure": q.get("figure") or "", "figureSvg": q.get("figureSvg") or "",
            "images": [{"caption": im.get("caption") or "", "redrawn": bool(im.get("redrawn")),
                        "src": im.get("dataUrl") or im.get("url") or ""}
                       for im in (q.get("images") or []) if (im.get("dataUrl") or im.get("url"))],
            "status": q.get("status") or "", "source": q.get("source") or "",
        })
    total = sum(x["score"] for x in out)
    labels = {"league1": "联赛一试（120分）", "league2": "联赛加试二试（180分）", "cmo": "CMO 决赛（126分）",
              "qiangji": "强基计划（中科大式100分）", "prelim": "赛区预赛（120分）", "camp": "竞赛培优专题（100分）"}
    return {
        "kind": "you-tiku-ppt-data", "version": 1,
        "title": labels.get(tpl, tpl), "mode": "answer", "modeLabel": "试卷教师版",
        "withAns": True, "isTeacher": True,
        "meta": {"school": "", "term": "", "minutes": "", "seed": seednum,
                 "chapter": "", "knowledge": "", "tpl": tpl,
                 "tplLabel": labels.get(tpl, tpl), "total": total, "strict": True},
        "questions": out,
    }


# ---------------------------------------------------------------- CLI


def main():
    ap = argparse.ArgumentParser(description="从 PPT 数据包生成 .pptx")
    ap.add_argument("data", nargs="?", help="页面导出的 PPT 数据包 JSON")
    ap.add_argument("-o", "--out", default="", help="输出 .pptx 路径")
    ap.add_argument("--per-page", type=int, default=1, help="每页放几道题（默认 1）")
    ap.add_argument("--dpi", type=int, default=200, help="PNG 渲染 DPI（默认 200）")
    ap.add_argument("--keep", default="", help="保留中间文件到指定目录")
    ap.add_argument("--from-html", default="", help="直接从题库 HTML 组卷")
    ap.add_argument("--tpl", default="league1", help="结构模板（league1/league2/cmo/qiangji/prelim/camp）")
    ap.add_argument("--count", type=int, default=0, help="自由组卷题量")
    ap.add_argument("--seed-num", type=int, default=2026, help="随机种子")
    ap.add_argument("--title", default="", help="标题")
    a = ap.parse_args()

    if a.from_html:
        html = a.from_html if os.path.isfile(a.from_html) else os.path.join(ROOT, "优题库.html")
        seed = load_seed(html)
        data = pick_from_seed(seed, a.tpl, a.count or 11, a.seed_num)
        if a.title:
            data["title"] = a.title
        src = html
    elif a.data:
        data = json.load(open(a.data, encoding="utf-8"))
        src = a.data
    else:
        ap.error("请给出数据包 JSON，或用 --from-html 直接从题库组卷")

    out = a.out or os.path.splitext(src)[0] + ".pptx"
    if not os.path.isabs(out):
        out = os.path.join(os.path.dirname(os.path.abspath(src)), out)
    print("题目数: %d" % len(data.get("questions") or []))
    p, n = build_pptx(data, out, per_page=a.per_page, dpi=a.dpi,
                      keep_dir=a.keep or None)
    print("输出: %s（%d 页幻灯片）" % (p, n))


if __name__ == "__main__":
    main()
