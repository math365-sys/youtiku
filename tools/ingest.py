# -*- coding: utf-8 -*-
"""优题库统一入库与体检工具（标准库实现，无外部依赖）。

替代各批次 _ingest_*.py 中重复的「正则定位 SEED → ID 冲突检查 → 合并写回 → 写 JSON」样板。

用法：
  # 仅体检现有题库
  python tools/ingest.py --check

  # 从题目 JSON 入库（自动备份 + 校验 + 写批次 JSON）
  python tools/ingest.py --json 竞赛真题/题库/新批次.json --name 新批次

  # 先预演不写入
  python tools/ingest.py --json 新批次.json --dry-run

  # 在 Python 脚本中调用（替代旧脚本的 main()）
  from tools.ingest import ingest
  ingest(QS, "批次名")

题目 JSON 支持数组或 {"questions": [...]}；字段缺失会自动补默认值并给出警告。
"""
import argparse
import copy
import datetime as dt
import difflib
import json
import os
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HTML = BASE / "优题库.html"
BATCH_DIR = BASE / "竞赛真题" / "题库"
SEED_PREFIX = "const SEED="
STATUSES = ("确定", "待确认", "待补答案", "无法识别")
TYPES = ("选择题", "填空题", "解答题")
DEFAULTS = {
    "options": "", "answer": "", "analysis": "", "grade": "高一", "subject": "数学",
    "chapter": "未分类", "knowledgePath": [], "knowledge": [], "type": "解答题",
    "difficulty": 3, "source": "", "page": "", "status": "待确认", "note": "",
    "figure": "", "images": [],
}


def norm_stem(s):
    """题干归一化：去公式定界符、空白与标点，用于查重。"""
    s = re.sub(r"\$+", "", str(s or ""))
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"[，。、；：,.!！?？（）()\[\]{}【】\"'“”‘’\\]", "", s)
    return s.lower()


def load_seed(html_path=HTML):
    """返回 (全文文本, 行列表, SEED行索引0-based, 行尾符, SEED题目列表)。"""
    text = Path(html_path).read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    idx = next((i for i, l in enumerate(lines) if l.startswith(SEED_PREFIX)), None)
    if idx is None:
        raise ValueError("未找到 const SEED= 行")
    eol = "\r\n" if lines[idx].endswith("\r\n") else "\n"
    raw = lines[idx][len(SEED_PREFIX):].rstrip("\r\n").rstrip(";")
    return text, lines, idx, eol, json.loads(raw)


def normalize_question(q, idx=0):
    """补齐缺省字段并规范状态，返回 (题目dict, warnings)。"""
    warns = []
    out = copy.deepcopy(q)
    if not isinstance(out, dict):
        raise ValueError("第 %d 题不是对象" % (idx + 1))
    for k, v in DEFAULTS.items():
        if k not in out:
            out[k] = copy.deepcopy(v)
            warns.append("第 %d 题缺字段 %s，已补默认值" % (idx + 1, k))
    if not str(out.get("id") or "").strip():
        raise ValueError("第 %d 题缺 id" % (idx + 1))
    if not str(out.get("stem") or "").strip():
        raise ValueError("第 %d 题（%s）题干为空" % (idx + 1, out["id"]))
    if out["status"] not in STATUSES:
        warns.append("%s 状态 %r 非法，已重置为待确认" % (out["id"], out["status"]))
        out["status"] = "待确认"
    try:
        d = int(out["difficulty"])
    except (TypeError, ValueError):
        d = 3
    out["difficulty"] = max(1, min(5, d))
    if out["status"] == "待补答案":
        out["answer"] = ""
        out["analysis"] = ""
        if not str(out["note"] or "").startswith("【缺答案·缺解析】"):
            out["note"] = "【缺答案·缺解析】" + str(out["note"] or "")
    return out, warns


def validate(questions, seed, threshold=0.88, allow_dup=False):
    """校验批次题目，返回 (errors, warnings, dup_pairs)。"""
    errors, warns, dups = [], [], []
    seed_ids = {q["id"]: q for q in seed}
    batch_ids = {}
    for i, q in enumerate(questions):
        try:
            q, w = normalize_question(q, i)
            questions[i] = q
            warns.extend(w)
        except ValueError as e:
            errors.append(str(e))
            continue
        qid = q["id"]
        if qid in seed_ids:
            errors.append("ID 与库内冲突: %s" % qid)
        if qid in batch_ids:
            errors.append("批次内 ID 重复: %s" % qid)
        batch_ids[qid] = q
        blob = " ".join(str(q.get(k) or "") for k in ("stem", "options", "answer", "analysis", "figure"))
        dbl = blob.count("$$")
        if dbl % 2 or (blob.count("$") - dbl * 2) % 2:
            errors.append("%s LaTeX $ 配对异常" % qid)
        if blob.count(r"\begin{tikzpicture}") != blob.count(r"\end{tikzpicture}"):
            errors.append("%s TikZ 环境配对异常" % qid)
        if q["type"] == "选择题":
            marks = set(re.findall(r"(?<![A-Za-z])([A-D])[\.．、]", str(q["options"] or "")))
            if marks != {"A", "B", "C", "D"}:
                errors.append("%s 选择题选项不完整（需 A/B/C/D）" % qid)
        if q["status"] == "确定" and not str(q["answer"] or "").strip():
            warns.append("%s 状态为「确定」但答案为空" % qid)
        if q["status"] == "待补答案" and (q["answer"] or q["analysis"]):
            errors.append("%s 状态为「待补答案」但答案/解析非空" % qid)

    # 题干查重（归一化完全相同直接报错，高相似给警告）
    norm_seed = {}
    for q in seed:
        norm_seed.setdefault(norm_stem(q["stem"]), []).append(q["id"])
    norm_batch = {}
    for q in questions:
        if "id" not in q:
            continue
        ns = norm_stem(q["stem"])
        if not ns:
            continue
        if ns in norm_seed:
            dups.append((q["id"], norm_seed[ns][0], 1.0))
        if ns in norm_batch:
            dups.append((q["id"], norm_batch[ns], 1.0))
        norm_batch[ns] = q["id"]
    if dups and not allow_dup:
        for a, b, s in dups:
            errors.append("题干重复: %s 与 %s（相似度 %.3f，可用 --allow-dup 放行）" % (a, b, s))

    # 高相似候选（仅在新题数不多时计算，避免大库开销）
    if len(questions) <= 60 and seed:
        nb = [(q["id"], norm_stem(q["stem"])) for q in questions if q.get("id")]
        sb = [(q["id"], norm_stem(q["stem"])) for q in seed]
        for a, na in nb:
            if not na:
                continue
            for b, ns in sb:
                if not ns or abs(len(na) - len(ns)) > max(len(na), len(ns)) * 0.25:
                    continue
                r = difflib.SequenceMatcher(None, na, ns).ratio()
                if r >= threshold and not (a, b, 1.0) in dups:
                    warns.append("疑似相似: %s 与库内 %s（%.3f，A/B 卷同型题属正常）" % (a, b, r))
    return errors, warns, dups


def ingest(questions, batch_name, *, html_path=HTML, out_json=None, allow_dup=False,
           dry_run=False, backup=True, threshold=0.88, verbose=True):
    """统一入库入口。返回摘要 dict；校验失败时抛 ValueError。"""
    _, lines, idx, eol, seed = load_seed(html_path)
    errors, warns, dups = validate(questions, seed, threshold=threshold, allow_dup=allow_dup)
    if errors:
        msg = "入库校验未通过（%d 项）：\n  " % len(errors) + "\n  ".join(errors)
        raise ValueError(msg)
    if verbose:
        for w in warns:
            print("  [提示]", w)
    if dry_run:
        summary = {"dry_run": True, "before": len(seed), "after": len(seed) + len(questions),
                   "added": len(questions), "warnings": len(warns), "backup": None, "json": None}
        if verbose:
            print("预演通过（未写入）：%d → %d 题（新增 %d），提示 %d 项" %
                  (summary["before"], summary["after"], summary["added"], summary["warnings"]))
        return summary

    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = None
    if backup:
        backup_path = Path(html_path).with_name("优题库_备份_入库前_%s.html" % ts)
        backup_path.write_text("".join(lines), encoding="utf-8")
    lines[idx] = SEED_PREFIX + json.dumps(seed + questions, ensure_ascii=False, separators=(",", ":")) + ";" + eol
    Path(html_path).write_text("".join(lines), encoding="utf-8", newline="")

    json_path = None
    if out_json is not False:
        json_path = Path(out_json) if out_json else (BATCH_DIR / ("%s_题库.json" % batch_name))
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps({"questions": questions, "basket": [], "pendingFiles": [], "doc": []},
                                        ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    summary = {"dry_run": False, "before": len(seed), "after": len(seed) + len(questions),
               "added": len(questions), "warnings": len(warns),
               "backup": str(backup_path) if backup_path else None,
               "json": str(json_path) if json_path else None}
    if verbose:
        print("入库完成：%d → %d 题（新增 %d），提示 %d 项" %
              (summary["before"], summary["after"], summary["added"], summary["warnings"]))
        if summary["backup"]:
            print("备份：", summary["backup"])
        if summary["json"]:
            print("批次 JSON：", summary["json"])
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="优题库统一入库与体检工具")
    ap.add_argument("--json", help="题目 JSON 文件（数组或 {\"questions\":[...]}）")
    ap.add_argument("--name", help="批次名（默认取 JSON 文件名，决定批次 JSON 文件名）")
    ap.add_argument("--html", default=str(HTML), help="题库 HTML 路径")
    ap.add_argument("--check", action="store_true", help="仅体检现有题库，不入库")
    ap.add_argument("--dry-run", action="store_true", help="只校验与预演，不写文件")
    ap.add_argument("--allow-dup", action="store_true", help="放行题干完全重复的题")
    ap.add_argument("--no-backup", action="store_true", help="不生成入库前备份")
    ap.add_argument("--no-batch-json", action="store_true", help="不写批次 JSON")
    ap.add_argument("--out-json", help="指定批次 JSON 输出路径")
    args = ap.parse_args(argv)

    _, _, _, _, seed = load_seed(args.html)
    if args.check:
        errs, warns, dups = validate(copy.deepcopy(seed), [], allow_dup=True)
        print("体检：%d 题，%d 项错误，%d 项提示，%d 组题干完全重复" %
              (len(seed), len(errs), len(warns), len(dups)))
        for e in errs[:30]:
            print("  [错误]", e)
        for w in warns[:30]:
            print("  [提示]", w)
        return 1 if errs else 0
    if not args.json:
        ap.error("请提供 --json 或使用 --check")

    raw = Path(args.json).read_text(encoding="utf-8-sig")
    data = json.loads(raw)
    qs = data if isinstance(data, list) else data.get("questions")
    if not isinstance(qs, list):
        raise ValueError("需要题目 JSON 数组或 {\"questions\": [...]}")

    name = args.name or Path(args.json).stem
    ingest(qs, name, html_path=args.html, out_json=False if args.no_batch_json else args.out_json,
           allow_dup=args.allow_dup, dry_run=args.dry_run, backup=not args.no_backup)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, json.JSONDecodeError) as e:
        print("失败：", e, file=sys.stderr)
        sys.exit(1)
