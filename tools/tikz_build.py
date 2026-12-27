# -*- coding: utf-8 -*-
r"""TikZ / LaTeX 本地编译工具（依赖本机 TeX Live，无需联网）

用法：
  python tools/tikz_build.py svg --code '\begin{tikzpicture}\draw (0,0)--(2,1);\end{tikzpicture}' --out a.svg
  python tools/tikz_build.py svg --code-file code.tex --out a.svg
  python tools/tikz_build.py cache                     # 给 优题库.html 中带 tikzpicture 的题写入 figureSvg 缓存
  python tools/tikz_build.py pdf path/to/export.tex    # 导出印刷级 PDF

说明：
  - svg 模式用 pdflatex(standalone) + dvisvgm 生成矢量 SVG，供 file:// 双击离线秒开；
  - cache 模式把 SVG 内联进 SEED 的 figureSvg 字段，浏览器端无需等待 WASM 即可显示图形；
  - pdf 模式用于把题库导出的 .tex 编译为可直接印刷的 PDF，TikZ 原生矢量输出。
"""
import argparse, base64, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXDIRS = [r"D:/texlive/2023/bin/windows", r"C:/texlive/2023/bin/windows"]

PREAMBLE = r"""\documentclass[12pt,a4paper]{article}
\usepackage[UTF8,fontset=windows]{ctex}
\usepackage{amsmath,amssymb,graphicx}
\usepackage{tikz}
\usetikzlibrary{calc,angles,quotes,arrows.meta,positioning,intersections,patterns,decorations.pathreplacing,bending}
"""
STANDALONE = r"""\documentclass[border=6pt]{standalone}
\usepackage[UTF8,fontset=windows]{ctex}
\usepackage{amsmath,amssymb}
\usepackage{tikz}
\usetikzlibrary{calc,angles,quotes,arrows.meta,positioning,intersections,patterns,decorations.pathreplacing,bending}
\begin{document}
%s
\end{document}
"""


def tex_bin(name):
    p = shutil.which(name)
    if p:
        return p
    for d in TEXDIRS:
        q = os.path.join(d, name + ".exe")
        if os.path.isfile(q):
            return q
    raise RuntimeError("未找到 %s，请安装 TeX Live 或加入 PATH" % name)


def strip_fences(code):
    code = re.sub(r"^```(?:tikz|latex|tex)\s*", "", code.strip())
    code = re.sub(r"\s*```$", "", code)
    return code.strip()


def wrap_tikz(code):
    code = strip_fences(code)
    if "\\begin{tikzpicture}" in code or "\\begin{axis}" in code:
        return code
    return "\\begin{tikzpicture}\n" + code + "\n\\end{tikzpicture}"


def run_tex(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        log = ""
        logf = os.path.join(cwd, "job.log")
        if os.path.isfile(logf):
            log = open(logf, encoding="utf-8", errors="replace").read()[-1500:]
        raise RuntimeError("TeX 编译失败：\n" + (log or r.stdout[-1500:]))
    return r.stdout


def compile_svg(code, out=None):
    """把 TikZ 片段编译为 SVG 字符串，并可选写出文件"""
    body = wrap_tikz(code)
    with tempfile.TemporaryDirectory(prefix="tikz_") as td:
        tex = os.path.join(td, "job.tex")
        open(tex, "w", encoding="utf-8").write(STANDALONE % body)
        run_tex([tex_bin("xelatex"), "-interaction=nonstopmode", "-halt-on-error", "job.tex"], td)
        pdf = os.path.join(td, "job.pdf")
        svg = os.path.join(td, "job.svg")
        run_tex([tex_bin("dvisvgm"), "--pdf", "--output=job.svg", "job.pdf"], td)
        s = open(svg, encoding="utf-8", errors="replace").read()
        if out:
            open(out, "w", encoding="utf-8").write(s)
        return s


def svg_data_uri(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def compile_pdf(tex_path, out_dir=None):
    tex_path = os.path.abspath(tex_path)
    cwd = out_dir or os.path.dirname(tex_path)
    base = os.path.splitext(os.path.basename(tex_path))[0]
    run_tex([tex_bin("xelatex"), "-interaction=nonstopmode", "-halt-on-error", tex_path], cwd)
    pdf = os.path.join(cwd, base + ".pdf")
    if not os.path.isfile(pdf):
        raise RuntimeError("未生成 PDF：" + pdf)
    return pdf


def cache_seed(limit=None):
    """给 优题库.html 的 SEED 中带 TikZ 的题预编译 figureSvg"""
    path = os.path.join(ROOT, "优题库.html")
    s = open(path, encoding="utf-8").read()
    m = re.search(r"const SEED=(\[.*?\]);\n", s, re.S)
    seed = json.loads(m.group(1))
    todo = [q for q in seed if q.get("figure") and re.search(r"\\begin\s*\{(tikzpicture|axis)\}", q["figure"])]
    if limit:
        todo = todo[:limit]
    ok = 0
    for i, q in enumerate(todo, 1):
        try:
            svg = compile_svg(q["figure"])
            q["figureSvg"] = svg_data_uri(svg)
            ok += 1
            print("[%d/%d] %s OK (%d bytes)" % (i, len(todo), q["id"], len(svg)))
        except Exception as e:
            print("[%d/%d] %s FAIL: %s" % (i, len(todo), q["id"], str(e).splitlines()[0]))
    seed_txt = json.dumps(seed, ensure_ascii=False, separators=(",", ":"))
    s2 = s[:m.start(1)] + seed_txt + s[m.end(1):]
    open(path, "w", encoding="utf-8").write(s2)
    print("cached %d/%d -> %s" % (ok, len(todo), path))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("svg")
    p.add_argument("--code", default="")
    p.add_argument("--code-file", default="")
    p.add_argument("--out", default="")
    p.add_argument("--uri", action="store_true")
    p = sub.add_parser("cache")
    p.add_argument("--limit", type=int, default=0)
    p = sub.add_parser("pdf")
    p.add_argument("tex")
    p.add_argument("--out-dir", default="")
    a = ap.parse_args()
    if a.cmd == "svg":
        code = a.code or (open(a.code_file, encoding="utf-8").read() if a.code_file else "")
        if not code.strip():
            raise SystemExit("请提供 --code 或 --code-file")
        svg = compile_svg(code, a.out)
        print(svg_data_uri(svg) if a.uri else (("written " + a.out) if a.out else svg))
    elif a.cmd == "cache":
        cache_seed(a.limit or None)
    elif a.cmd == "pdf":
        print("PDF:", compile_pdf(a.tex, a.out_dir))


if __name__ == "__main__":
    main()
