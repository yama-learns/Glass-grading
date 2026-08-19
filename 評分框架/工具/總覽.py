#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""總覽.py — 教學用總覽報告（給使用者看的那一份）

  python3 評分框架/工具/總覽.py --代號 A [--路徑 .]     # 產生骨架 + 統計 + 圖表
  python3 評分框架/工具/總覽.py --代號 A --轉檔          # 填完質性章節後轉 PDF

工具負責：資訊區塊、繳交概況、分數分布（含圖）、示範名單、檔案說明。
AI 負責：執行摘要、常見錯誤、質性特徵、推薦理由、教學建議（標記為 <!-- 待填 -->）。
"""
from __future__ import annotations
import os, re, sys, csv, json, argparse, datetime
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import (設定, 欄位規格, 讀名冊, 學生鍵, 讀提取中繼, 實際耗時)  # noqa

CSS = """
@page { size:A4; margin:17mm 15mm 18mm 15mm;
  @bottom-center{ content:counter(page)" / "counter(pages);
    font-family:"Noto Serif CJK TC"; font-size:8pt; color:#9a9a9a; } }
@page:first { margin-top:24mm; }
body{ font-family:"Noto Serif CJK TC",serif; font-size:9.5pt; line-height:1.68; color:#1c1c1c; }
h1{ font-size:19pt; margin:0 0 4px; letter-spacing:.5px; }
h1 + p{ color:#666; font-size:9pt; margin:0 0 4px; }
.rule{ height:3px; background:linear-gradient(90deg,#c0562e 0%,#c0562e 22%,#ddd 22%);
  margin:10px 0 20px; }
h2{ font-size:12.5pt; margin:22px 0 9px; padding:3px 0 3px 10px;
  border-left:4px solid #c0562e; color:#222; page-break-after:avoid; }
h3{ font-size:10.5pt; margin:14px 0 5px; color:#444; page-break-after:avoid; }
p{ margin:6px 0; text-align:justify; }
table{ border-collapse:collapse; width:100%; margin:9px 0; font-size:8.5pt;
  page-break-inside:avoid; }
th{ background:#f2ede9; border:none; border-bottom:2px solid #c0562e;
  padding:5px 7px; text-align:left; font-weight:bold; }
td{ border:none; border-bottom:1px solid #e3e3e3; padding:4px 7px; vertical-align:top; }
tr:nth-child(even) td{ background:#fbfaf9; }
ol,ul{ margin:6px 0 6px 20px; } li{ margin:3px 0; }
blockquote{ border-left:3px solid #c0562e; background:#fdf7f4; margin:9px 0;
  padding:5px 12px; font-size:9pt; }
code{ background:#f2f2f2; padding:0 3px; font-size:8.5pt; }
.fig{ text-align:center; margin:12px 0; page-break-inside:avoid; }
.fig img{ width:100%; }
.todo{ background:#fff6d6; border:1px dashed #c9a227; padding:6px 10px;
  color:#7a5c00; font-size:8.5pt; margin:6px 0; }
hr{ border:0; border-top:1px solid #e0e0e0; margin:18px 0; }
"""


def 畫圖(cfg, 代號, rows, spec, 出):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
    except ImportError:
        return None
    for fp in ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
               "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]:
        if os.path.exists(fp):
            font_manager.fontManager.addfont(fp)
            matplotlib.rcParams["font.family"] = font_manager.FontProperties(
                fname=fp).get_name()
            break
    matplotlib.rcParams["axes.unicode_minus"] = False
    量尺 = cfg.量尺
    級分欄 = [c["名"] for c in spec["欄位"] if c["種類"] == "級分"]
    級序 = 量尺.有效級分
    if not 級分欄 or not 級序: return None
    n = len(級分欄)
    每列 = min(3, n); 列數 = (n + 每列 - 1) // 每列
    fig, axes = plt.subplots(列數, 每列, figsize=(4.3 * 每列, 3.5 * 列數), squeeze=False)
    flat = [ax for row in axes for ax in row]
    for ax in flat[n:]: ax.axis("off")
    cols = ["#8c3a1b", "#c0562e", "#e0a678", "#d9d2cb"][::-1]
    for ax, col in zip(flat, 級分欄):
        bs = [r[col] for r in rows if r.get(col) not in ("", 量尺.未繳, 量尺.缺交級分)]
        cnt = Counter(bs); tot = len(bs) or 1
        vals = [cnt.get(b, 0) for b in 級序]
        ax.bar(range(len(級序)), vals,
               color=[cols[i % len(cols)] for i in range(len(級序))], width=.66)
        for i, v in enumerate(vals):
            if v: ax.text(i, v + tot * .015, f"{v}\n{v/tot*100:.0f}%",
                          ha="center", fontsize=7.5, linespacing=1.1)
        ax.set_xticks(range(len(級序)))
        ax.set_xticklabels(級序, fontsize=8)
        ax.set_title(col.replace("_級分", ""), fontsize=9.5)
        ax.set_ylim(0, max(vals + [1]) * 1.28)
        for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
        ax.tick_params(left=False); ax.set_yticks([])
        ax.grid(axis="y", alpha=.18)
    fig.suptitle("各向度級分分布", fontsize=11.5, y=1.0)
    fig.tight_layout()
    p = os.path.join(出, "分布圖.png")
    fig.savefig(p, dpi=150, bbox_inches="tight"); plt.close(fig)
    return p


def 產生(cfg, 代號):
    產 = cfg.產出夾(代號)
    csvp = os.path.join(產, f"成績_{代號}.csv")
    if not os.path.exists(csvp): raise SystemExit(f"找不到 {csvp}，請先跑 彙整.py")
    rows = list(csv.DictReader(open(csvp, encoding="utf-8-sig")))
    spec = 欄位規格(cfg); 量尺 = cfg.量尺
    主鍵 = cfg["名冊"].get("主鍵", "學號")
    提取 = 讀提取中繼(cfg)
    分數欄 = [c["名"] for c in spec["欄位"] if c["種類"] == "分數"]
    級分欄 = [c["名"] for c in spec["欄位"] if c["種類"] == "級分"]
    圖夾 = os.path.join(產, "圖表"); os.makedirs(圖夾, exist_ok=True)
    圖 = 畫圖(cfg, 代號, rows, spec, 圖夾)

    識別 = next((r["識別"] for r in (cfg.get("評分者") or [])
                 if r.get("代號") == 代號), f"AI:{代號}")
    秒, 說明 = 實際耗時(cfg, 代號)
    L = []
    def P(s=""): L.append(str(s))

    作 = cfg["作業"]
    P(f"# {作['名稱']}　評分總覽報告")
    P("")
    P(f"{cfg['課程'].get('名稱','')}　{cfg['課程'].get('學期','')}　|　"
      f"評分者：{識別}　|　{datetime.date.today()}")
    P('<div class="rule"></div>')
    P("")
    if 作.get("說明"): P(f"> {作['說明']}")
    P("")
    P("| | |")
    P("|---|---|")
    P(f"| 評分者 | `{識別}` |")
    P(f"| 判準版本 | 設定 v{cfg.get('框架版本','')}　評分細則見 `_設定/評分細則.md` |")
    P(f"| 實際耗時 | {說明 if 秒 else '未記錄'} |")
    P(f"| 獨立性 | 本次評分未參考其他評分者的任何結果 |")
    P("")

    # 1 執行摘要
    P("## 1. 執行摘要")
    P("")
    P('<div class="todo">待填：3–5 點編號核心發現，每點含具體數字。'
      '寫完後把本 div 刪掉。</div>')
    P("")
    P("<!-- 待填：執行摘要 -->")
    P("")

    # 2 繳交概況
    P("## 2. 繳交概況")
    P("")
    完成度 = Counter(r["任務完成度"] for r in rows)
    P("| 任務完成度 | 人數 | 占比 |")
    P("|---|---:|---:|")
    for k, v in 完成度.most_common():
        P(f"| {k or '（空）'} | {v} | {v/len(rows)*100:.1f}% |")
    P(f"| **合計** | **{len(rows)}** | **100%** |")
    P("")
    缺 = [r for r in rows if r["繳交狀態"] == "缺交"]
    if 缺:
        P(f"**缺交名單（{len(缺)} 人）**")
        P("")
        P("| " + " | ".join([主鍵, "姓名"]) + " |")
        P("|---|---|")
        for r in 缺: P(f"| {r[主鍵]} | {r.get('姓名','')} |")
        P("")
    多檔 = [r[主鍵] for r in rows if r["繳交狀態"] == "多檔合併"]
    if 多檔: P(f"*多檔合併 {len(多檔)} 人：{', '.join(多檔)}*"); P("")
    註 = [(m["主鍵"], m["備註"]) for m in 提取.values() if m.get("備註")]
    if 註:
        P(f"**提取備註（{len(註)} 份，建議複核）**")
        P("")
        for k, b in 註[:12]: P(f"- {k}：{'；'.join(b)}")
        P("")

    # 3 分數分布
    P("## 3. 分數分布")
    P("")
    P("| 向度 | n | 平均 | 標準差 | " + " | ".join(量尺.有效級分) + " |")
    P("|---|---:|---:|---:|" + "---:|" * len(量尺.有效級分))
    for c in spec["欄位"]:
        if c["種類"] != "分數": continue
        col = c["名"]; 級 = col + "_級分"
        vals = []
        for r in rows:
            v = r.get(col, "")
            if v in ("", 量尺.未繳): continue
            try: fv = float(v)
            except ValueError: continue
            if fv == 0 and r["繳交狀態"] == "缺交": continue
            vals.append(fv)
        if not vals: continue
        mean = sum(vals) / len(vals)
        sd = (sum((x - mean) ** 2 for x in vals) / len(vals)) ** .5
        bs = Counter(r.get(級, "") for r in rows
                     if r.get(級) not in ("", 量尺.未繳, 量尺.缺交級分))
        P(f"| {col} | {len(vals)} | {mean:.1f} | {sd:.1f} | " +
          " | ".join(str(bs.get(b, 0)) for b in 量尺.有效級分) + " |")
    P("")
    P("*分母已排除缺交與未繳。*")
    P("")
    if 圖:
        P('<div class="fig">')
        P(f'<img src="{os.path.relpath(圖, 產)}" />')
        P('</div>')
        P("")

    # 4 常見錯誤
    P("## 4. 常見錯誤")
    P("")
    P('<div class="todo">待填：表格「錯誤 | 人數 | 正解 | 答對的學生」。'
      '這是全報告教學價值最高的一章，直接對應下次授課重點。</div>')
    P("")
    P("<!-- 待填：常見錯誤 -->")
    P("")

    # 5 質性特徵
    P("## 5. 質性特徵")
    P("")
    P('<div class="todo">待填：高分作品的共通特徵 2–4 點、低分的典型瑕疵 2–4 點，'
      '各附具體例證（學號或引文）。</div>')
    P("")
    P("<!-- 待填：質性特徵 -->")
    P("")

    # 6 示範名單
    P("## 6. 建議示範名單")
    P("")
    姓名 = {r[主鍵]: r.get("姓名", "") for r in rows}
    for c in spec["欄位"]:
        if c["種類"] != "分數": continue
        col = c["名"]
        t = []
        for r in rows:
            v = r.get(col, "")
            if v in ("", 量尺.未繳): continue
            try: fv = float(v)
            except ValueError: continue
            if fv == 0 and r["繳交狀態"] == "缺交": continue
            t.append((fv, r[主鍵]))
        if not t: continue
        t.sort(reverse=True)
        top = t[:5]
        P(f"- **{col}**：" + "、".join(f"{k} {姓名.get(k,'')}（{v:g}）" for v, k in top))
    P("")
    P('<div class="todo">待填：從上列名單挑 2–3 份特別推薦，寫出推薦理由與'
      '建議的課堂用途。</div>')
    P("")
    P("<!-- 待填：特別推薦 -->")
    P("")

    # 7 教學建議
    P("## 7. 教學建議")
    P("")
    P('<div class="todo">待填：3 項以上，每項必須連結到前面章節的具體數據。'
      '禁止泛泛之言。</div>')
    P("")
    P("<!-- 待填：教學建議 -->")
    P("")

    # 8 檔案說明
    P("## 8. 本次產出")
    P("")
    P("| 檔案 | 內容 |")
    P("|---|---|")
    P(f"| `成績_{代號}.csv` | 全班成績表，可直接匯入試算表 |")
    P(f"| `評語/` | 每位一份，含亮點、待改進、具體建議與原文引證 |")
    P(f"| `總覽報告_{代號}.pdf` | 本報告 |")
    P(f"| `揭露報表_{代號}.pdf` | 供檢查本次評分是否可信，判讀方式見 `評分框架/規範/教師指南.md` |")
    P(f"| `對帳結果_{代號}.json` | 客觀事實欄位的逐項比對結果 |")
    P(f"| `執行紀錄_{代號}.md` | 評分過程的決定、困難與最沒把握的判定 |")
    P("")
    P("---")
    P("")
    P("*最終成績由授課教師決定。本報告為輔助與稽核用途。*")

    p = os.path.join(產, f"總覽報告_{代號}.md")
    open(p, "w", encoding="utf-8").write("\n".join(L))
    return p


def 轉檔(cfg, 代號):
    產 = cfg.產出夾(代號)
    md = os.path.join(產, f"總覽報告_{代號}.md")
    if not os.path.exists(md): raise SystemExit(f"找不到 {md}")
    src = open(md, encoding="utf-8").read()
    留 = re.findall(r"<!-- 待填：(.+?) -->", src)
    from lib.轉檔 import 產生文件
    res = 產生文件(src, os.path.join(產, f"總覽報告_{代號}"), "總覽報告", 基準路徑=產)
    print(f"  {res.訊息}")
    return (res.pdf or res.html), 留


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號", required=True); ap.add_argument("--路徑", default=".")
    ap.add_argument("--轉檔", action="store_true")
    a = ap.parse_args()
    cfg = 設定(a.路徑)
    if a.轉檔:
        pdf, 留 = 轉檔(cfg, a.代號)
        print(f"✓ {os.path.relpath(pdf)}")
        if 留:
            print(f"\n⚠ 還有 {len(留)} 個章節未填：{留}")
            print("  請在 md 中把 <!-- 待填：… --> 換成內容，並刪掉黃色提示框，再重跑 --轉檔。")
        else:
            print("  所有章節已填寫完成。")
    else:
        p = 產生(cfg, a.代號)
        print(f"✓ {os.path.relpath(p)}")
        print("\n  工具已填好：資訊區塊、繳交概況、分數分布（含圖）、示範名單、檔案說明。")
        print("  請你填寫這 5 處 <!-- 待填 --> 章節：")
        print("    1 執行摘要　4 常見錯誤　5 質性特徵　6 特別推薦　7 教學建議")
        print(f"  填完後執行：python3 評分框架/工具/總覽.py --代號 {a.代號} --轉檔")


if __name__ == "__main__": main()
