#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""對帳.py — 唯一的 pass/fail

收錄標準（兩題都要通過才收）：
  1. 真值來自評分者之外（名冊／提取中繼／檔案系統／算術）
  2. 修正它不需要改動評分者的判斷

任何只能靠改分數或改評語內容才能通過的檢查，都不在這裡——那些在 報表.py。
"""
import os, re, sys, csv, json, argparse, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import (設定, 欄位規格, 讀名冊, 學生鍵, 讀提取中繼,
                      正規化, 讀宣告, sha16, 框架版本)  # noqa


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號", required=True); ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    cfg = 設定(a.路徑); 代號 = a.代號
    產 = cfg.產出夾(代號); spec = 欄位規格(cfg); 序 = spec["欄名序"]
    名冊 = 讀名冊(cfg); 提取 = 讀提取中繼(cfg); 量尺 = cfg.量尺
    主鍵 = cfg["名冊"].get("主鍵", "學號")
    項 = []
    def chk(id_, 名, ok, 數據=None, 修正=""):
        項.append({"id": id_, "名": 名, "通過": bool(ok),
                   "數據": 數據 or {}, "修正方式": 修正})

    # ── 檔案系統 ──
    csvp = os.path.join(產, f"成績_{代號}.csv")
    if not os.path.exists(csvp):
        chk("V0", "成績 CSV 存在", False, {"路徑": csvp}, "執行 彙整.py")
        return 輸出(cfg, 代號, 項)
    raw = open(csvp, "rb").read()
    rows = list(csv.DictReader(open(csvp, encoding="utf-8-sig")))

    chk("V1", "CSV 編碼為 UTF-8-SIG", raw.startswith(b"\xef\xbb\xbf"), {}, "重跑 彙整.py")
    chk("V2", "欄位名稱與順序符合欄位規格",
        list(rows[0].keys()) == 序 if rows else False,
        {"應有": len(序), "實際": len(rows[0].keys()) if rows else 0,
         "缺": [c for c in 序 if rows and c not in rows[0]][:8]}, "重跑 彙整.py")

    csv鍵 = {r.get(主鍵, "") for r in rows}
    chk("V3", "名冊人數 == CSV 列數", len(名冊) == len(rows) and not (set(名冊) ^ csv鍵),
        {"名冊": len(名冊), "CSV": len(rows),
         "名冊獨有": sorted(set(名冊) - csv鍵)[:10],
         "CSV獨有": sorted(csv鍵 - set(名冊))[:10]}, "重跑 彙整.py")

    評語夾 = os.path.join(產, "評語")
    最小 = (cfg.get("評語") or {}).get("最小位元組", 300)
    有檔 = {}
    if os.path.isdir(評語夾):
        for f in os.listdir(評語夾):
            if f.endswith(".md"): 有檔[f.split("_評語_")[0]] = os.path.getsize(
                os.path.join(評語夾, f))
    應有 = {學生鍵(cfg, r) for r in 名冊.values()}
    缺檔 = sorted(應有 - set(有檔)); 空檔 = sorted(k for k, s in 有檔.items() if s < 最小)
    chk("V4", "每位學生都有評語且非空", not 缺檔 and not 空檔,
        {"應有": len(應有), "實得": len(有檔), "缺": 缺檔[:10], "過小": 空檔[:10],
         "最小位元組": 最小}, "補寫缺少的評語檔")

    # ── 名冊／提取中繼對帳 ──
    名冊錯, 事實錯 = [], []
    for r in rows:
        k = r.get(主鍵, ""); nm = 名冊.get(k); m = 提取.get(k)
        if nm:
            for kk in list(cfg["名冊"].get("額外攜出欄位", []) or []) + ["姓名"]:
                if kk in r and kk in nm and str(r[kk]).strip() != str(nm[kk]).strip():
                    名冊錯.append(f"{k}/{kk}: CSV={r[kk]!r} 名冊={nm[kk]!r}")
        if m:
            if str(r.get(cfg.量體欄, "")) != str(m.get(cfg.量體欄, "")):
                事實錯.append(f"{k}/{cfg.量體欄}: CSV={r.get(cfg.量體欄)} 提取={m.get(cfg.量體欄)}")
            if r.get("繳交狀態") != m.get("繳交狀態"):
                事實錯.append(f"{k}/繳交狀態: CSV={r.get('繳交狀態')} 提取={m.get('繳交狀態')}")
    chk("V5", "名冊欄位對帳", not 名冊錯, {"筆數": len(名冊錯), "例": 名冊錯[:6]}, "重跑 彙整.py")
    chk("V6", "客觀事實欄與提取中繼對帳", not 事實錯,
        {"筆數": len(事實錯), "例": 事實錯[:6]}, "重跑 彙整.py")

    # ── 算術／格式 ──
    枚舉錯, 區間錯, 哨符錯, 條件錯, 缺交錯 = [], [], [], [], []
    條件級分欄 = {c["名"] + "_級分" for c in spec["欄位"]
                  if c["種類"] == "分數" and c.get("條件欄")}
    for r in rows:
        k = r.get(主鍵, "")
        for c in spec["欄位"]:
            v = r.get(c["名"], "")
            if c.get("枚舉") and v not in c["枚舉"]:
                if not (v == "" and (c["種類"] in ("條件", "標記")
                                     or c["名"] in 條件級分欄)):
                    枚舉錯.append(f"{k}/{c['名']}={v!r}")
            if c["種類"] != "分數": continue
            base = c["名"]; 級 = r.get(base + "_級分", "") if 量尺.有級分欄 else ""
            if 級 == 量尺.未繳 and str(v) != 量尺.未繳:
                哨符錯.append(f"{k}/{base}={v!r}")
            if v not in ("", 量尺.未繳):
                推級, _ = 量尺.由分數推級分(v)
                if 量尺.有級分欄 and 推級 != 級:
                    區間錯.append(f"{k}/{base}: 分數 {v} 應為 {推級!r}，實填 {級!r}")
                if 量尺.類型 == "points":
                    lo, hi = 量尺.值域
                    if not lo <= float(v) <= hi:
                        區間錯.append(f"{k}/{base}={v} 超出值域 {lo}-{hi}")
            cid = c.get("條件欄")
            if cid:
                成立 = r.get(cid, "") == (next(
                    (x.get("枚舉") for x in spec["欄位"] if x["名"] == cid), ["是"]) or ["是"])[0]
                有值 = str(v) not in ("",)
                if 成立 != 有值: 條件錯.append(f"{k}/{base}（{cid}={r.get(cid)!r}）")
        if r.get("繳交狀態") == "缺交":
            for c in spec["欄位"]:
                if c["種類"] == "分數" and not c.get("條件欄") and str(r.get(c["名"], "")) != "0":
                    缺交錯.append(f"{k}/{c['名']}={r.get(c['名'])!r}")
    chk("V7", "枚舉值合法", not 枚舉錯, {"筆數": len(枚舉錯), "例": 枚舉錯[:6]}, "重跑 彙整.py")
    chk("V8", "分數與級分自洽、落在值域內", not 區間錯,
        {"筆數": len(區間錯), "例": 區間錯[:6]}, "修正評分資料中的分數（不是改判斷，是改填錯的值）")
    chk("V9", "未繳哨符正確（非 0／NA／X）", not 哨符錯,
        {"筆數": len(哨符錯), "例": 哨符錯[:6]}, "重跑 彙整.py")
    chk("V10", "條件向度僅在條件成立時有值", not 條件錯,
        {"筆數": len(條件錯), "例": 條件錯[:6]}, "修正評分資料的條件欄或分數")
    chk("V11", "缺交者全欄為缺交值", not 缺交錯,
        {"筆數": len(缺交錯), "例": 缺交錯[:6]}, "重跑 彙整.py")

    # ── 引文存在性（改引文不動判斷，故收錄） ──
    區段 = cfg.評語區段; 尾段 = 區段[-1]
    原文 = {}
    if os.path.isdir(cfg.文本夾):
        for f in os.listdir(cfg.文本夾):
            if f.endswith(".md"):
                原文[f[:-3]] = 正規化(open(os.path.join(cfg.文本夾, f),
                                            encoding="utf-8").read())
    缺交鍵 = {m["學生鍵"] for m in 提取.values() if m.get("繳交狀態") == "缺交"}
    QP = re.compile(r'["“「『]([^"”」』|\n]{6,80})["”」』]')
    未中 = []; 命中 = 0; 缺區段 = []
    for k, path in [(k, os.path.join(評語夾, f)) for f in sorted(os.listdir(評語夾))
                    if f.endswith(".md") for k in [f.split("_評語_")[0]]] \
            if os.path.isdir(評語夾) else []:
        t = open(path, encoding="utf-8").read()
        if k in 缺交鍵: continue
        for s in 區段:
            if f"## {s}" not in t: 缺區段.append(f"{k}/{s}")
        for q in QP.findall(t.split(f"## {尾段}")[-1]):
            if 正規化(q) in 原文.get(k, ""): 命中 += 1
            else: 未中.append(f"{k}: 「{q[:24]}」")
    chk("V12", "評語區段齊全", not 缺區段, {"筆數": len(缺區段), "例": 缺區段[:6]},
        "補上缺少的區段")
    chk("V13", "依據檢核的引文都能在原文找到", not 未中,
        {"命中": 命中, "未中": len(未中), "例": 未中[:6]},
        "修正引文的錯字或截斷（改引文，不動判斷）")

    輸出(cfg, 代號, 項)


def 輸出(cfg, 代號, 項):
    產 = cfg.產出夾(代號)
    未過 = [x for x in 項 if not x["通過"]]
    out = {"評分者": 代號, "框架版本": 框架版本,
           "執行時間": datetime.datetime.now().isoformat(timespec="seconds"),
           "通過": not 未過, "未通過數": len(未過), "檢查": 項}
    os.makedirs(產, exist_ok=True)
    p = os.path.join(產, f"對帳結果_{代號}.json")
    json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n{'═'*62}\n對帳：{代號}\n{'═'*62}")
    for x in 項:
        print(f"  {'✓' if x['通過'] else '✗'} {x['id']:<4s} {x['名']}")
        if not x["通過"]:
            d = {k: v for k, v in x["數據"].items() if v not in ([], {}, None, "")}
            print(f"        {json.dumps(d, ensure_ascii=False)[:230]}")
            if x["修正方式"]: print(f"        → 修正方式：{x['修正方式']}")
    print(f"\n  {'全部通過' if not 未過 else f'未通過 {len(未過)} 項'}")
    if 未過:
        print("  這些都是可修正的真實錯誤，修正它們不需要改動你的判斷。")
        print("  ⛔ 不要為了通過而調整分數或評語內容。")
    print(f"  → {os.path.relpath(p)}")
    sys.exit(1 if 未過 else 0)


if __name__ == "__main__": main()
