#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盤點.py — 掃描使用者丟進來的材料，猜測每個檔案是什麼，偵測闕漏

  python3 評分框架/工具/盤點.py [--材料 材料] [--路徑 .]

輸出 `_設定/盤點結果.json` 與文字摘要。
⚠ 這只是啟發式猜測。AI 讀完摘要後應以自己的判斷修正，再向使用者確認。
"""
from __future__ import annotations
import os, re, sys, json, argparse
from collections import Counter, defaultdict

文件副檔 = {"pdf", "docx", "doc", "txt", "md", "rtf", "odt", "pages"}
表格副檔 = {"xlsx", "xls", "csv", "tsv", "ods", "numbers"}
圖片副檔 = {"png", "jpg", "jpeg", "heic", "webp", "avif", "gif", "bmp", "tiff"}
簡報副檔 = {"pptx", "ppt", "key", "odp"}
程式副檔 = {"py", "ipynb", "js", "r", "java", "c", "cpp", "sql"}
壓縮副檔 = {"zip", "rar", "7z", "tar", "gz"}

名單詞 = ["名單", "名冊", "清單", "學生", "修課", "roster", "students", "名冊表"]
題目詞 = ["題目", "作業要求", "作業說明", "說明", "prompt", "assignment", "spec", "指引", "規定"]
標準詞 = ["評分標準", "rubric", "評量", "配分", "計分", "標準", "grading", "criteria"]
教材詞 = ["教材", "講義", "投影片", "課本", "slides", "lecture", "ch0", "ch1", "單元"]
作答詞 = ["作答", "繳交", "作業內容", "submissions", "答案", "上傳", "student", "hw"]

學號樣式 = re.compile(r"(?<!\d)(\d{6,12})(?!\d)")


def 副檔(f): return f.rsplit(".", 1)[-1].lower() if "." in f else ""


def 類別(ext):
    if ext in 表格副檔: return "表格"
    if ext in 文件副檔: return "文件"
    if ext in 圖片副檔: return "圖片"
    if ext in 簡報副檔: return "簡報"
    if ext in 程式副檔: return "程式"
    if ext in 壓縮副檔: return "壓縮檔"
    return "其他"


def 命中(name, words):
    n = name.lower()
    return [w for w in words if w.lower() in n]


def 讀表頭(p):
    try:
        if 副檔(p) in ("xlsx", "xlsm", "xls"):
            import openpyxl
            wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
            out = {}
            for ws in wb.worksheets:
                it = ws.iter_rows(values_only=True)
                hdr = next(it, None)
                if hdr: out[ws.title] = [str(x).strip() for x in hdr if x is not None]
            return out
        if 副檔(p) in ("csv", "tsv"):
            import csv as _c
            with open(p, encoding="utf-8-sig", errors="ignore") as f:
                return {"(csv)": next(_c.reader(f))}
    except Exception as e:
        return {"(讀取失敗)": [str(e)[:60]]}
    return {}


def 掃描(材料夾):
    項 = []
    for r, ds, fs in os.walk(材料夾):
        ds[:] = [d for d in ds if not d.startswith(".")]
        for f in fs:
            if f.startswith(".") or f.startswith("~$"): continue
            p = os.path.join(r, f)
            項.append({"路徑": os.path.relpath(p, os.path.dirname(材料夾)),
                       "檔名": f, "副檔": 副檔(f), "類別": 類別(副檔(f)),
                       "位元組": os.path.getsize(p),
                       "所在夾": os.path.relpath(r, 材料夾),
                       "_abs": p})
    return 項


def 猜作答夾(材料夾, 項):
    """找出「一個資料夾裡有很多學生」的結構。回傳候選清單。"""
    候選 = []
    for r, ds, fs in os.walk(材料夾):
        ds_v = [d for d in ds if not d.startswith(".")]
        fs_v = [f for f in fs if not f.startswith(".")]
        rel = os.path.relpath(r, 材料夾)
        # 型態一：底下有很多子資料夾，且子資料夾名含學號
        有號 = [d for d in ds_v if 學號樣式.search(d)]
        if len(ds_v) >= 5 and len(有號) >= len(ds_v) * 0.6:
            候選.append({"路徑": rel, "型態": "每人一個子資料夾",
                         "數量": len(ds_v), "含學號的": len(有號),
                         "樣本": ds_v[:3]})
        # 型態二：底下有很多檔案，且檔名含學號
        有號f = [f for f in fs_v if 學號樣式.search(f)]
        if len(fs_v) >= 5 and len(有號f) >= len(fs_v) * 0.6:
            候選.append({"路徑": rel, "型態": "每人一個檔案",
                         "數量": len(fs_v), "含學號的": len(有號f),
                         "樣本": fs_v[:3]})
        # 型態三：很多子資料夾但沒學號（可能用姓名）
        if len(ds_v) >= 5 and len(有號) < len(ds_v) * 0.3 and not 候選:
            候選.append({"路徑": rel, "型態": "每人一個子資料夾（未偵測到學號）",
                         "數量": len(ds_v), "含學號的": len(有號),
                         "樣本": ds_v[:3]})
    return 候選


def 權限自檢(根):
    """AI 需要在工作區根目錄建立 _設定/、作業文本/、評分產出_*/。
    若使用者只開放了 評分框架/ 與 材料/，這裡會擋下來——
    否則 AI 會被迫把成績檔案寫進 評分框架/，之後更新框架就會蓋掉使用者的資料。"""
    if os.access(根, os.W_OK):
        return True
    probe = os.path.join(根, "_權限自檢_可刪除.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        try: os.remove(probe)          # 刪不掉不算失敗——框架只需要「能建立」
        except OSError: pass
        return True
    except Exception as e:
        print("\n" + "═" * 66)
        print("✗ 無法在工作區根目錄建立檔案")
        print("═" * 66)
        print(f"  路徑：{根}")
        print(f"  錯誤：{type(e).__name__}: {str(e)[:100]}")
        print()
        print("  ⚑ 給 AI：停下來，把下面這段告訴使用者，**不要**改把產出寫進 評分框架/。")
        print()
        print("  ──────────────────────────────────────────────────")
        print("  我需要在工作區建立三個資料夾（_設定／作業文本／評分產出_*），")
        print("  但目前沒有權限。請把**整個工作區資料夾**的存取權開給我，")
        print("  不要只開放 評分框架/ 與 材料/。")
        print()
        print("  你的工作區/     ← 請開放「這一層」")
        print("  ├── 評分框架/   ← 不要只開放這一層")
        print("  └── 材料/       ← 也不要只開放這兩個")
        print("  ──────────────────────────────────────────────────")
        print()
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--路徑", default=".")
    ap.add_argument("--材料", default="材料")
    a = ap.parse_args()
    根 = os.path.abspath(a.路徑)
    if not 權限自檢(根):
        sys.exit(3)
    材料夾 = os.path.join(根, a.材料)
    if not os.path.isdir(材料夾):
        cand = [d for d in os.listdir(根)
                if os.path.isdir(os.path.join(根, d)) and not d.startswith((".", "_"))
                and d not in ("評分框架",)]
        print(f"✗ 找不到 {a.材料}/")
        print(f"  根目錄下的資料夾：{cand}")
        print(f"  請使用者把材料放進 {a.材料}/，或用 --材料 指定資料夾名稱。")
        sys.exit(2)

    項 = 掃描(材料夾)
    if not 項:
        print(f"✗ {a.材料}/ 是空的。請使用者放入材料。"); sys.exit(2)

    # 分類
    分類 = defaultdict(list)
    for it in 項:
        n = it["檔名"]; 夾 = it["所在夾"]
        全名 = f"{夾}/{n}"
        if it["類別"] == "表格" and 命中(全名, 名單詞): 分類["學生名單"].append(it)
        elif 命中(全名, 標準詞): 分類["評分標準"].append(it)
        elif 命中(全名, 題目詞): 分類["作業題目"].append(it)
        elif 命中(全名, 教材詞) or it["類別"] == "簡報": 分類["參考教材"].append(it)
        elif 命中(全名, 作答詞): 分類["學生作答"].append(it)
        else: 分類["未分類"].append(it)

    作答候選 = 猜作答夾(材料夾, 項)
    # 名單候選：所有表格檔，讀表頭找學號欄
    名單候選 = []
    for it in 項:
        if it["類別"] != "表格": continue
        hdr = 讀表頭(it["_abs"])
        像名單 = any(any(re.sub(r"\s", "", str(c)) in
                         ("學號", "學生證號", "id", "studentid", "座號") for c in cols)
                     for cols in hdr.values())
        名單候選.append({"路徑": it["路徑"], "工作表與欄位": hdr, "疑似名單": 像名單})

    # 統計
    副檔統計 = Counter(it["副檔"] for it in 項)
    類別統計 = Counter(it["類別"] for it in 項)

    缺漏 = []
    if not any(c["疑似名單"] for c in 名單候選): 缺漏.append("學生名單（未找到含「學號」欄的表格）")
    if not 分類["作業題目"]: 缺漏.append("作業題目")
    if not 分類["評分標準"]: 缺漏.append("評分標準 rubric")
    if not 作答候選: 缺漏.append("學生作答（未偵測到「很多人」的資料夾結構）")
    if not 分類["參考教材"]: 缺漏.append("參考教材（沒有的話無法判斷概念正確性，非必要）")

    需辨識 = [it["路徑"] for it in 項 if it["類別"] == "圖片"]

    結果 = {
        "材料夾": a.材料, "檔案總數": len(項),
        "副檔統計": dict(副檔統計), "類別統計": dict(類別統計),
        "名單候選": 名單候選, "作答結構候選": 作答候選,
        "依關鍵字分類": {k: [x["路徑"] for x in v] for k, v in 分類.items()},
        "疑似需文字辨識的圖片數": len(需辨識),
        "缺漏": 缺漏,
        "說明": "本檔為啟發式猜測，AI 應以自身判斷修正後再向使用者確認",
    }
    設定夾 = os.path.join(根, "_設定"); os.makedirs(設定夾, exist_ok=True)
    json.dump(結果, open(os.path.join(設定夾, "盤點結果.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    # 文字摘要
    P = print
    P(f"\n{'═'*66}\n材料盤點\n{'═'*66}")
    P(f"  {a.材料}/ 共 {len(項)} 個檔案")
    P(f"  類別：{dict(類別統計)}")
    P(f"  副檔：{dict(副檔統計)}")
    P(f"\n── 疑似學生名單 ──")
    if 名單候選:
        for c in 名單候選:
            P(f"  {'✓' if c['疑似名單'] else '?'} {c['路徑']}")
            for ws, cols in c["工作表與欄位"].items(): P(f"      [{ws}] {cols}")
    else: P("  （未找到表格檔）")
    P(f"\n── 疑似學生作答結構 ──")
    if 作答候選:
        for c in 作答候選:
            P(f"  ✓ {c['路徑'] or '(材料根層)'}　{c['型態']}　{c['數量']} 筆"
              f"（{c['含學號的']} 筆含學號）")
            P(f"      樣本：{c['樣本']}")
    else: P("  ✗ 未偵測到")
    P(f"\n── 依關鍵字分類 ──")
    for k in ["作業題目", "評分標準", "參考教材", "學生作答", "未分類"]:
        v = 分類.get(k, [])
        if not v: P(f"  {k}：（無）"); continue
        P(f"  {k}：{len(v)} 個")
        for x in v[:6]: P(f"      {x['路徑']}")
        if len(v) > 6: P(f"      …另 {len(v)-6} 個")
    if 需辨識:
        P(f"\n  ⚠ 有 {len(需辨識)} 個圖片檔，若為學生手寫作答或 rubric，需要你自己讀圖辨識")
    P(f"\n── 可能的缺漏 ──")
    if 缺漏:
        for x in 缺漏: P(f"  ⚠ {x}")
    else: P("  （無）")
    P(f"\n  → _設定/盤點結果.json")
    P(f"\n  ⚠ 以上是啟發式猜測。請用你自己的判斷修正，")
    P(f"    然後用表格向使用者報告，並把缺漏與認不出來的東西一次問完（AGENTS.md 階段 ②）。")


if __name__ == "__main__":
    main()
