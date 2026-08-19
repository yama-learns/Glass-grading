#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""彙整.py — 評分資料/*.json → 成績_<代號>.csv

評分者只填分數，級分由量尺自動推導（避免兩者不一致）。
客觀事實欄（名冊欄、繳交狀態、量體）一律由共用輸入帶入，評分者不填。
"""
import os, sys, csv, json, glob, argparse
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import (設定, 欄位規格, 讀名冊, 學生鍵, 讀提取中繼,
                      任務完成度)  # noqa


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號", required=True); ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    cfg = 設定(a.路徑); 代號 = a.代號
    產 = cfg.產出夾(代號); 資料夾 = os.path.join(產, "評分資料")
    spec = 欄位規格(cfg); 序 = spec["欄名序"]
    名冊 = 讀名冊(cfg); 提取 = 讀提取中繼(cfg); 量尺 = cfg.量尺
    主鍵 = cfg["名冊"].get("主鍵", "學號")
    識別 = None
    for r in (cfg.get("評分者") or []):
        if r.get("代號") == 代號: 識別 = r.get("識別")
    識別 = 識別 or f"AI:{代號}"

    評分 = {}
    檔們 = sorted(glob.glob(os.path.join(資料夾, "*.json")))
    if not 檔們: raise SystemExit(f"{資料夾} 內沒有評分資料 json")
    for f in 檔們:
        d = json.load(open(f, encoding="utf-8"))
        評分.update(d.get("評分", d))

    # 學生鍵 → 主鍵 的反查
    鍵對主 = {}
    for k, rec in 名冊.items(): 鍵對主[學生鍵(cfg, rec)] = k

    rows, 缺評 = [], []
    for k, rec in 名冊.items():
        鍵 = 學生鍵(cfg, rec)
        e = 評分.get(鍵) or 評分.get(k)
        m = 提取.get(k, {})
        r = {c: "" for c in 序}
        r["評分者"] = 識別
        for kk, vv in rec.items():
            if kk in r: r[kk] = vv
        r["繳交狀態"] = m.get("繳交狀態", "缺交")
        r[cfg.量體欄] = m.get(cfg.量體欄, 0)
        缺交 = r["繳交狀態"] == "缺交"

        if e is None and not 缺交:
            缺評.append(k); r["任務完成度"] = ""; rows.append(r); continue

        e = e or {}
        已繳 = [t["id"] for t in cfg.任務
                if (e.get("任務") or {}).get(t["id"], "已繳" if not 缺交 else "未繳") == "已繳"]
        if 缺交: 已繳 = []
        r["任務完成度"] = 任務完成度(cfg, 已繳)

        for c in spec["欄位"]:
            if c["種類"] == "分數":
                base = c["名"]
                if 缺交:
                    v = "" if c.get("條件欄") else (量尺.缺交級分 and 0 or 0)
                    if c.get("條件欄"): 級, 分 = "", ""
                    else: 級, 分 = (量尺.缺交級分 or ""), "0"
                elif c.get("任務") and c["任務"] != "整體" and c["任務"] not in 已繳:
                    級, 分 = 量尺.未繳, 量尺.未繳
                else:
                    raw = (e.get("分數") or {}).get(base, "")
                    級, 分 = 量尺.由分數推級分(raw)
                if 量尺.有級分欄: r[base + "_級分"] = 級
                r[base] = 分
            elif c["種類"] == "條件":
                r[c["名"]] = "" if 缺交 else (e.get("條件") or {}).get(c["名"], "")
            elif c["種類"] == "標記":
                mk = (e.get("標記") or {}).get(c["名"], {})
                r[c["名"]] = mk.get("值", "") if isinstance(mk, dict) else (mk or "")
            elif c["種類"] == "標記依據":
                own = next((x for x in cfg.標記欄 if x["依據欄"] == c["名"]), {})
                mk = (e.get("標記") or {}).get(own.get("id", ""), {})
                依 = mk.get("依據", []) if isinstance(mk, dict) else []
                r[c["名"]] = own.get("分隔符", "；").join(依) if 依 else ""
            elif c["名"] == "精簡評語":
                r[c["名"]] = e.get("精簡評語", "")
            elif c["種類"] == "額外":
                r[c["名"]] = (e.get("額外") or {}).get(c["名"], "")
        rows.append(r)

    p = os.path.join(產, f"成績_{代號}.csv")
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=序); w.writeheader()
        for r in rows: w.writerow(r)
    json.dump(spec, open(os.path.join(cfg.設定夾, "欄位規格.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"✓ {os.path.relpath(p)}　{len(rows)} 列 × {len(序)} 欄")
    if 缺評:
        print(f"  ⚠ {len(缺評)} 位有繳交但無評分資料（已留空，未代填）：{缺評[:10]}")
        print("    依框架規定不得代填。請補評，或在執行紀錄中列出未完成名單。")


if __name__ == "__main__": main()
