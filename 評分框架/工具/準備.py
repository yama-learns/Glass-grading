#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""準備.py — 轉檔 + 產生欄位規格 + 設定完整性檢查

  python3 評分框架/工具/準備.py [--路徑 .] [--重跑]

學生原始檔 → 統一文本 + 提取中繼.json（凍結共用輸入，只做一次）
跑完會列出需要 AI 自己讀圖辨識的份數。
"""
import os, re, sys, json, argparse, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import 設定, 讀名冊, 學生鍵, 量體, 欄位規格  # noqa
import json as _json


def 清理(t):
    t = unicodedata.normalize("NFKC", t or "").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", t)).strip()


def _pdf(p):
    import pymupdf
    d = pymupdf.open(p)
    t = "\n".join(pg.get_text() for pg in d)
    info = {"頁數": len(d), "圖片數": sum(len(pg.get_images(full=True)) for pg in d)}
    d.close(); return t, info


def _docx(p):
    from docx import Document
    doc = Document(p); out = [x.text for x in doc.paragraphs]
    for tb in doc.tables:
        for row in tb.rows: out.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(out), {"段落": len(doc.paragraphs), "表格": len(doc.tables)}


def _ipynb(p):
    nb = json.load(open(p, encoding="utf-8")); out = []
    for c in nb.get("cells", []):
        s = "".join(c.get("source", []))
        out.append(f"```python\n{s}\n```" if c.get("cell_type") == "code" else s)
    return "\n\n".join(out), {"cells": len(nb.get("cells", []))}


def _txt(p):
    for e in ("utf-8", "utf-8-sig", "big5", "gbk", "latin-1"):
        try: return open(p, encoding=e).read(), {"編碼": e}
        except UnicodeDecodeError: pass
    return "", {"錯誤": "無法解碼"}


抽 = {"pdf": _pdf, "docx": _docx, "doc": _docx, "ipynb": _ipynb}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--路徑", default="."); ap.add_argument("--重跑", action="store_true")
    a = ap.parse_args()
    cfg = 設定(a.路徑); ex = cfg["提取"]
    SRC = os.path.join(cfg.根, ex["來源資料夾"]); OUT = cfg.文本夾
    if not os.path.isdir(SRC): raise SystemExit(f"找不到 {SRC}")
    if os.path.isdir(OUT) and os.listdir(OUT) and not a.重跑:
        raise SystemExit(f"{OUT} 已有內容（凍結共用輸入，不應重產）。確定要重跑請加 --重跑")
    os.makedirs(OUT, exist_ok=True)

    名冊 = 讀名冊(cfg); 主鍵 = cfg["名冊"].get("主鍵", "學號")
    方式 = (ex.get("量體") or {}).get("計算方式", "中文字元數")
    支援 = [f.lower() for f in ex.get("支援格式", ["pdf", "docx", "txt", "md"])]
    分隔 = ex.get("多檔分隔標記", "<!-- 來源檔案: {檔名} -->")
    門檻 = ex.get("缺交門檻", 30)

    # 支援兩種常見結構（盤點.py 會偵測是哪一種）：
    #   型態一 每人一個子資料夾：學生作答/S001_王小明/xxx.pdf
    #   型態二 每人一個檔案：    學生作答/S001_王小明.pdf
    # 對應到名冊的方式：取項目名稱中最長的、能在名冊中找到的前綴。
    def 配對(名):
        base = 名.rsplit(".", 1)[0] if "." in 名 else 名
        if base in 名冊: return 名冊[base]
        for sep in ("_", "-", " "):
            if sep in base and base.split(sep)[0] in 名冊:
                return 名冊[base.split(sep)[0]]
        for k in 名冊:                       # 檔名中任一處含主鍵
            if k and k in base: return 名冊[k]
        return None

    項們 = sorted(x for x in os.listdir(SRC) if not x.startswith("."))
    夾們 = [x for x in 項們 if os.path.isdir(os.path.join(SRC, x))]
    檔們 = [x for x in 項們 if not os.path.isdir(os.path.join(SRC, x))]
    # 單位 = (顯示名稱, 名冊紀錄, [(檔名, 絕對路徑)], 原件路徑)
    單位, 已配 = [], set()
    for d in 夾們:
        rec = 配對(d)
        if rec is None: continue
        fp = os.path.join(SRC, d)
        fs = sorted(f for f in os.listdir(fp) if not f.startswith("."))
        單位.append((d, rec, [(f, os.path.join(fp, f)) for f in fs],
                     os.path.relpath(fp, cfg.根)))
        已配.add(rec[主鍵])
    群 = {}
    for f in 檔們:
        rec = 配對(f)
        if rec is None or rec[主鍵] in 已配: continue
        群.setdefault(rec[主鍵], (rec, []))[1].append((f, os.path.join(SRC, f)))
    for k, (rec, fs) in 群.items():
        單位.append((f"{k}（{len(fs)} 檔）", rec, sorted(fs),
                     os.path.relpath(SRC, cfg.根)))
    未配 = [x for x in 項們 if 配對(x) is None]

    meta = []
    for 顯示, rec, 檔清單, 原件路徑 in 單位:
        鍵 = 學生鍵(cfg, rec)
        files = [f for f, _ in 檔清單]
        chunks, 備註 = [], []
        for f, absp in 檔清單:
            ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
            if ext not in 支援: 備註.append(f"{f}: 格式 {ext} 未處理"); continue
            try:
                t, info = 抽.get(ext, _txt)(absp); t = 清理(t)
                if ext == "pdf" and 量體(t, 方式) < 100 and info.get("圖片數", 0) > 0:
                    備註.append(f"{f}: 疑似掃描檔（量體 {量體(t,方式)}，{info['圖片數']} 張圖），需 OCR")
                chunks.append((f, t))
            except Exception as e:
                備註.append(f"{f}: 讀取失敗 {e}"); chunks.append((f, ""))
        body = "\n\n".join(f"{分隔.format(檔名=f)}\n{t}" for f, t in chunks) if chunks else ""
        量 = 量體(body, 方式); n = len(files)
        狀態 = "缺交" if (n == 0 or 量 < 門檻) else ("多檔合併" if n > 1 else "正常")
        fm = ["---", f"主鍵: {rec[主鍵]}"] + [f"{k}: {v}" for k, v in rec.items() if k != 主鍵]
        fm += [f"作業: {cfg['作業']['代號']}", f"繳交狀態: {狀態}", f"檔案數: {n}",
               "檔案清單: [" + ", ".join(f'"{x}"' for x in files) + "]",
               f"{cfg.量體欄}: {量}"]
        if 備註: fm.append("提取備註: " + " / ".join(備註))
        fm.append("---")
        open(os.path.join(OUT, f"{鍵}.md"), "w", encoding="utf-8").write(
            "\n".join(fm) + "\n\n" + body + "\n")
        meta.append({"主鍵": rec[主鍵], "學生鍵": 鍵, **rec, "繳交狀態": 狀態,
                     cfg.量體欄: 量, "檔案數": n, "檔案清單": files,
                     "原件路徑": 原件路徑, "備註": 備註})

    有夾 = {rec[主鍵] for _, rec, _, _ in 單位}
    for k, rec in 名冊.items():
        if k in 有夾: continue
        鍵 = 學生鍵(cfg, rec)
        open(os.path.join(OUT, f"{鍵}.md"), "w", encoding="utf-8").write(
            f"---\n主鍵: {k}\n繳交狀態: 缺交\n檔案數: 0\n檔案清單: []\n{cfg.量體欄}: 0\n---\n")
        meta.append({"主鍵": k, "學生鍵": 鍵, **rec, "繳交狀態": "缺交", cfg.量體欄: 0,
                     "檔案數": 0, "檔案清單": [], "原件路徑": None,
                     "備註": ["名冊有此人，但作答資料夾中找不到對應的檔案或子資料夾"]})

    if 未配:
        print(f"\n  ⚠ {len(未配)} 個項目無法對應到名冊，已略過：")
        for x in 未配[:8]: print(f"      {x}")
        if len(未配) > 8: print(f"      …另 {len(未配)-8} 個")
        print("      → 請用你自己的判斷確認這些是不是學生作答；是的話請問使用者對應到誰。")

    meta.sort(key=lambda m: m["主鍵"])
    json.dump(meta, open(os.path.join(OUT, "提取中繼.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    from collections import Counter
    print(f"✓ {len(meta)} 份 → {os.path.relpath(OUT)}")
    print(f"  {dict(Counter(m['繳交狀態'] for m in meta))}")
    有註 = [(m["主鍵"], m["備註"]) for m in meta if m["備註"]]
    if 有註:
        print(f"  ⚠ {len(有註)} 份有提取備註（需人工確認）：")
        for k, b in 有註[:8]: print(f"      {k}: {b}")
    print("\n  這是凍結共用輸入，所有評分者共用，請勿修改。")

    # ── 產生欄位規格 ──
    spec = 欄位規格(cfg)
    p = os.path.join(cfg.設定夾, "欄位規格.json")
    _json.dump(spec, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n✓ 欄位規格.json　共 {len(spec['欄名序'])} 欄")
    for i, n in enumerate(spec["欄名序"], 1):
        print(f"    {i:2d}. {n}")

    # ── 設定完整性檢查 ──
    問題 = []
    細 = os.path.join(cfg.設定夾, "評分細則.md")
    if not os.path.exists(細):
        問題.append("_設定/評分細則.md 不存在")
    else:
        s = open(細, encoding="utf-8").read()
        for mark in ["待填", "<向度A>", "<最高>", "YYYY-MM-DD", "（貼上題目全文）"]:
            if mark in s:
                問題.append(f"評分細則.md 仍含未填寫的佔位符「{mark}」"); break
    for t_ in cfg.任務:
        if "待填" in str(t_.get("繳交判準", "")):
            問題.append(f"任務「{t_['id']}」的繳交判準尚未填寫")
    掃描份 = [m for m in meta if any("需 OCR" in b or "掃描" in b for b in m["備註"])]
    圖片份 = [m for m in meta if m["檔案數"] and all(
        f.rsplit(".",1)[-1].lower() in ("png","jpg","jpeg","heic","webp","tiff","bmp")
        for f in m["檔案清單"])]
    需辨識 = {m["學生鍵"] for m in 掃描份} | {m["學生鍵"] for m in 圖片份}

    print(f"\n{'─'*60}")
    if 需辨識:
        print(f"⚠ {len(需辨識)} 份需要你自己讀圖做文字辨識，並把結果寫進 作業文本/：")
        for k in sorted(需辨識)[:15]: print(f"    {k}")
        if len(需辨識) > 15: print(f"    …另 {len(需辨識)-15} 份")
        print("  辨識品質有疑慮者請在該檔的 front-matter 加「提取備註:」，")
        print("  並於報告中列出請使用者複核。⛔ 不要跳過，也不要猜測內容。")
    if 問題:
        print(f"\n⚠ 設定尚未完成 {len(問題)} 項：")
        for x in 問題: print(f"    - {x}")
        print("  請回到 AGENTS.md 階段 ③，與使用者確認後補齊。")
    else:
        print("\n✓ 設定完整。")
    print("\n  接下來：向使用者報告準備結果，然後說")
    print('  「準備完成，隨時可以開始評分。請說『開始評分』。」再停下來等。')


if __name__ == "__main__": main()
