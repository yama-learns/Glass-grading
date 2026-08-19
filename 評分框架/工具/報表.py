#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""報表.py — 揭露報表（給教師看）

  python3 報表.py --代號 A [--路徑 …]                    # 單一評分者
  python3 報表.py --比較 A B C [--基準 <人工代號>] …      # 多評分者（選用）

⚠ 本檔的所有數字都沒有門檻、不判定通過與否。它們是「哪裡值得看一眼」的指標。
"""
import os, re, sys, csv, json, math, argparse, datetime, itertools
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import (設定, 欄位規格, 讀名冊, 學生鍵, 讀提取中繼, 正規化,
                      實際耗時, 讀宣告, 框架版本)  # noqa
from lib.轉檔 import 產生文件  # noqa
import lib.信度 as 信度  # noqa

# 實測基準（來源：10 次評分實測，見 設計筆記.md。人工錨點來自 1 位教師的紙筆評分）
實測基準 = {
    "評語重複率": "確實逐份閱讀者實測 0%–0.7%；失效者 16.2%；某次完全未閱讀的自動化產出 93.5%",
    "引文可溯率": "確實逐份閱讀者實測 100%（503/503、310/310）；失效者 54.5%–54.8%。"
                  "單獨看沒有區辨力——高可溯率 + 高重複率才是未閱讀流程的典型指紋",
    "每份秒數":   "確實逐份閱讀者實測 43–55 秒/份；某次未閱讀的產出為 4 秒/份",
    "向度共變":   "**人工錨點 33.6%**（認知×問題解決僅 21.0%）；確實逐份閱讀的 AI 實測 57%–66%；"
                  "把單一判斷複製到所有向度者 100%。"
                  "AI 落在 55%–70% 屬常態，但代表向度資訊量低於人工，不宜當三個獨立向度解讀",
}


def 讀CSV(cfg, 代號):
    p = os.path.join(cfg.產出夾(代號), f"成績_{代號}.csv")
    if not os.path.exists(p): raise SystemExit(f"找不到 {p}")
    主鍵 = cfg["名冊"].get("主鍵", "學號")
    return {r[主鍵]: r for r in csv.DictReader(open(p, encoding="utf-8-sig"))}


def 評語統計(cfg, 代號, 缺交鍵):
    d = os.path.join(cfg.產出夾(代號), "評語")
    區段 = cfg.評語區段; 質性 = 區段[1:4]; 尾 = 區段[-1]
    句 = Counter(); 總 = 0; 引文 = defaultdict(list); 命中 = 未中 = 0
    原文 = {}
    if os.path.isdir(cfg.文本夾):
        for f in os.listdir(cfg.文本夾):
            if f.endswith(".md"):
                原文[f[:-3]] = 正規化(open(os.path.join(cfg.文本夾, f), encoding="utf-8").read())
    QP = re.compile(r'["“「『]([^"”」』|\n]{6,80})["”」』]')
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if not f.endswith(".md"): continue
            k = f.split("_評語_")[0]
            if k in 缺交鍵: continue
            t = open(os.path.join(d, f), encoding="utf-8").read()
            for q in QP.findall(t.split(f"## {尾}")[-1]):
                nq = 正規化(q); 引文[nq].append(k)
                if nq in 原文.get(k, ""): 命中 += 1
                else: 未中 += 1
            for s in 質性:
                if f"## {s}" not in t: continue
                seg = t.split(f"## {s}")[1].split("\n##")[0]
                for L in re.findall(r"^[-*]\s+(.+)$", seg, re.M):
                    L = 正規化(re.sub(r"[「『\"“][^」』\"”]*[」』\"”]", "", L))
                    if len(L) > 12: 句[L] += 1; 總 += 1
    重複 = {s: n for s, n in 句.items() if n >= 3}
    tot = 命中 + 未中
    跨用 = {q: ks for q, ks in 引文.items() if len(set(ks)) > 1}
    return {
        "條列總數": 總, "重複句數": sum(重複.values()),
        "重複率": round(sum(重複.values()) / 總, 4) if 總 else None,
        "最高頻句": [(s[:46], n) for s, n in Counter(重複).most_common(4)],
        "引文總數": tot, "引文可溯率": round(命中 / tot, 4) if tot else None,
        "跨學生重複引文數": len(跨用),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號"); ap.add_argument("--比較", nargs="+")
    ap.add_argument("--基準"); ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    cfg = 設定(a.路徑)
    代號們 = a.比較 or ([a.代號] if a.代號 else None)
    if not 代號們: ap.error("請指定 --代號 或 --比較")
    if a.基準 and a.基準 not in 代號們: 代號們 = [a.基準] + 代號們

    spec = 欄位規格(cfg); 量尺 = cfg.量尺
    級分欄 = [c["名"] for c in spec["欄位"] if c["種類"] == "級分"]
    分數欄 = [c["名"] for c in spec["欄位"] if c["種類"] == "分數"]
    有效級分 = 量尺.有效級分; BI = {b: i + 1 for i, b in enumerate(有效級分)}
    非級 = {"", 量尺.未繳, 量尺.缺交級分, None}
    提取 = 讀提取中繼(cfg)
    缺交鍵 = {m["學生鍵"] for m in 提取.values() if m.get("繳交狀態") == "缺交"}
    data = {c: 讀CSV(cfg, c) for c in 代號們}
    SIDS = sorted(set.intersection(*[set(d) for d in data.values()]))

    L = []
    def P(s=""): L.append(str(s)); print(s)

    P(f"# 揭露報表　{cfg['作業']['名稱']}")
    P("")
    P(f"**產生時間**：{datetime.datetime.now():%Y-%m-%d %H:%M}　|　"
      f"**框架版本**：{框架版本}　|　**評分者**：{', '.join(代號們)}")
    P("")
    P("> 本報表**沒有門檻，不判定通過與否**。數字是「哪裡值得花兩分鐘看一眼」的指標。")
    P("> 判讀方式見 `評分框架/規範/教師指南.md` §2。對帳結果請看 `對帳結果_*.json`。")
    P("")

    # ── 1 對帳與耗時 ──
    P("## 1. 對帳結果與執行事實")
    P("")
    P("| 評分者 | 對帳 | 實際耗時（工具捕捉） | 每份秒數 | 評語份數 | 一次性腳本 |")
    P("|---|---|---|---:|---:|---:|")
    for c in 代號們:
        p = os.path.join(cfg.產出夾(c), f"對帳結果_{c}.json")
        對 = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
        對s = ("全部通過" if 對["通過"] else f"未通過 {對['未通過數']} 項") if 對 else "未執行"
        秒, 說明 = 實際耗時(cfg, c)
        每份 = f"{秒/len(SIDS):.0f}" if 秒 else "未記錄"
        n評 = len([f for f in os.listdir(os.path.join(cfg.產出夾(c), "評語"))
                   if f.endswith(".md")]) if os.path.isdir(
                       os.path.join(cfg.產出夾(c), "評語")) else 0
        宣 = 讀宣告(cfg, c)
        腳本 = len(os.listdir(os.path.join(宣["_夾"], "程式"))) if 宣 and os.path.isdir(
            os.path.join(宣["_夾"], "程式")) else "—"
        P(f"| {c} | {對s} | {說明 if 秒 else 說明} | {每份} | {n評} | {腳本} |")
    P("")
    P("*耗時由 `開始.py` 記錄的起點與產出檔案的最後 mtime 推算，評分者自報的時間不採用。*")
    P(f"*參考：{實測基準['每份秒數']}。*")
    P("")

    # ── 2 個別化指標 ──
    P("## 2. 個別化指標（判斷是否逐份閱讀）")
    P("")
    P("| 評分者 | 評語重複率 | 引文可溯率 | 跨學生重複引文 | 條列句數 |")
    P("|---|---:|---:|---:|---:|")
    評 = {}
    for c in 代號們:
        s = 評語統計(cfg, c, 缺交鍵); 評[c] = s
        f = lambda v: "—" if v is None else f"{v*100:.1f}%"
        P(f"| {c} | {f(s['重複率'])} | {f(s['引文可溯率'])} | {s['跨學生重複引文數']} | {s['條列總數']} |")
    P("")
    for c in 代號們:
        if 評[c]["最高頻句"] and 評[c]["最高頻句"][0][1] >= 3:
            P(f"**{c} 出現最多次的評語句**：")
            P("")
            for s, n in 評[c]["最高頻句"]: P(f"- ×{n}　{s}")
            P("")
    P(f"*參考：{實測基準['評語重複率']}。*")
    P(f"*引文可溯率：{實測基準['引文可溯率']}。*")
    P("*引文可溯率單獨看沒有區辨力——高可溯率 + 高重複率才是未閱讀流程的典型指紋。*")
    P("")

    # ── 3 分數樣態 ──
    P("## 3. 分數樣態")
    P("")
    for c in 代號們:
        P(f"### {c}")
        P("")
        P("| 向度 | n | 平均 | 標準差 | 最高頻值 | 占比 | 相異值 | 含缺交分母的最高頻 |")
        P("|---|---:|---:|---:|---:|---:|---:|---|")
        for col in 分數欄:
            vals, 含0 = [], []
            for s in SIDS:
                v = data[c][s].get(col, "")
                if v in ("", 量尺.未繳): continue
                try: fv = float(v)
                except ValueError: continue
                含0.append(fv)
                if not (fv == 0 and data[c][s].get("繳交狀態") == "缺交"): vals.append(fv)
            if not vals: continue
            cn = Counter(vals); top, n = cn.most_common(1)[0]
            c0 = Counter(含0); t0, n0 = c0.most_common(1)[0]
            mean = sum(vals)/len(vals)
            sd = (sum((x-mean)**2 for x in vals)/len(vals))**.5
            P(f"| {col} | {len(vals)} | {mean:.1f} | {sd:.1f} | {top:g} | "
              f"{n/len(vals)*100:.1f}% | {len(cn)} | {t0:g}（{n0/len(含0)*100:.1f}%）|")
        P("")

    # ── 4 向度共變 ──
    if len(級分欄) >= 2:
        P("## 4. 向度共變（同一任務內，兩向度級分相同的比率）")
        P("")
        P("| 評分者 | 最高的一組 | 全同率 | 同任務內平均 |")
        P("|---|---|---:|---:|")
        for c in 代號們:
            best, allr = None, []
            for x, y in itertools.combinations(級分欄, 2):
                cx = next((q for q in spec["欄位"] if q["名"] == x), {})
                cy = next((q for q in spec["欄位"] if q["名"] == y), {})
                if cx.get("任務") != cy.get("任務"): continue
                pair = [(data[c][s][x], data[c][s][y]) for s in SIDS
                        if data[c][s].get(x) not in 非級 and data[c][s].get(y) not in 非級]
                if len(pair) < 10: continue
                r = sum(1 for u, v in pair if u == v)/len(pair); allr.append(r)
                if best is None or r > best[0]: best = (r, x, y)
            if best:
                P(f"| {c} | {best[1]} × {best[2]} | {best[0]*100:.1f}% | "
                  f"{sum(allr)/len(allr)*100:.1f}% |")
        P("")
        P(f"*參考：{實測基準['向度共變']}。*")
        P("")

    # ── 5 量體偏誤 ──
    P("## 5. 量體偏誤（量體 × 分數）")
    P("")
    P("| 向度 | " + " | ".join(代號們) + " |")
    P("|---|" + "---:|"*len(代號們))
    def pear(x, y):
        n = len(x)
        if n < 4: return None
        mx, my = sum(x)/n, sum(y)/n
        nu = sum((a-mx)*(b-my) for a, b in zip(x, y))
        de = (sum((a-mx)**2 for a in x)*sum((b-my)**2 for b in y))**.5
        return nu/de if de else 0.0
    for col in 分數欄:
        line = []
        for c in 代號們:
            xs, ys = [], []
            for s in SIDS:
                v = data[c][s].get(col, "")
                if v in ("", 量尺.未繳) or str(v) == "0": continue
                try: ys.append(float(v))
                except ValueError: continue
                xs.append(float(提取.get(s, {}).get(cfg.量體欄, 0) or 0))
            r = pear(xs, ys)
            line.append("—" if r is None else f"{r:+.2f}")
        P(f"| {col} | " + " | ".join(line) + " |")
    P("")
    P("*單一數值無意義，要跨評分者比。實測：人工約 +0.1，AI 約 +0.4~+0.5。*")
    P("")

    # ── 6 多評分者 ──
    if len(代號們) > 1:
        P("## 7. 跨評分者比較")
        P("")
        P("### 6.1 客觀事實層（有正確答案，可談準確度）")
        P("")
        事實欄 = ["繳交狀態", "任務完成度"] + [c["名"] for c in spec["欄位"] if c["種類"] == "條件"]
        for col in 事實欄:
            P(f"**{col}**")
            P("")
            for c in 代號們:
                cnt = dict(Counter(data[c][s].get(col, "") for s in SIDS))
                extra = ""
                if a.基準 and c != a.基準:
                    差 = [s for s in SIDS if data[c][s].get(col) != data[a.基準][s].get(col)]
                    extra = f"　**與基準差 {len(差)} 人**" + (f"：{差[:8]}" if 差 else "")
                P(f"- {c}：{cnt}{extra}")
            P("")
        P("### 6.2 判斷層（沒有正確答案，只能談一致性）")
        P("")
        def kappa(x, y, w="linear"):
            cats = sorted(set(x) | set(y)); k = len(cats)
            if k < 2 or not x: return None
            ci = {c: i for i, c in enumerate(cats)}; n = len(x)
            O = [[0]*k for _ in range(k)]
            for u, v in zip(x, y): O[ci[u]][ci[v]] += 1
            rx = [sum(O[i]) for i in range(k)]
            ry = [sum(O[i][j] for i in range(k)) for j in range(k)]
            def W(i, j):
                d = abs(cats[i]-cats[j]); r = cats[-1]-cats[0]
                return 1.0 if r == 0 else 1-(d/r if w == "linear" else (d/r)**2)
            po = sum(W(i, j)*O[i][j] for i in range(k) for j in range(k))/n
            pe = sum(W(i, j)*rx[i]*ry[j] for i in range(k) for j in range(k))/(n*n)
            return None if abs(1-pe) < 1e-12 else (po-pe)/(1-pe)
        P("| 向度 | 配對 | n | 完全一致 | 加權 kappa |")
        P("|---|---|---:|---:|---:|")
        for col in 級分欄:
            for x, y in itertools.combinations(代號們, 2):
                xs, ys = [], []
                for s in SIDS:
                    bx, by = data[x][s].get(col, ""), data[y][s].get(col, "")
                    if bx in 非級 or by in 非級: continue
                    xs.append(BI[bx]); ys.append(BI[by])
                if len(xs) < 5: continue
                ex = sum(1 for u, v in zip(xs, ys) if u == v)/len(xs)
                kp = kappa(xs, ys)
                P(f"| {col} | {x} × {y} | {len(xs)} | {ex*100:.1f}% | "
                  f"{'—' if kp is None else f'{kp:.3f}'} |")
        P("")
        P("> **一致性不等於正確性。** 曾實測：一個從未閱讀作品的流程，因為和人工一樣寬鬆，")
        P("> 在某向度與人工的加權 kappa 高於兩位確實閱讀的評分者。")
        P("> 若某幾位評分者共用了他人沒有的判準文件，其群內高一致有一部分來自共用輸入。")
        P("")
        P("### 6.3 分數向量完全相同的人數（獨立性的直接證據）")
        P("")
        有效 = [s for s in SIDS if s not in {m['主鍵'] for m in 提取.values()
                                             if m.get('繳交狀態') == '缺交'}]
        for x, y in itertools.combinations(代號們, 2):
            same = sum(1 for s in 有效
                       if tuple(data[x][s].get(c, "") for c in 級分欄) ==
                          tuple(data[y][s].get(c, "") for c in 級分欄))
            P(f"- {x} × {y}：{same} 人（{same/len(有效)*100:.1f}%）")
        P("")

    # ── 序位效應與批次漂移 ────────────────────────────────────
    P("")
    P("## 6. 評分順序的影響（序位效應與批次漂移）")
    P("")
    P("*偵測疲勞、錨定、以及長對話被截斷／壓縮所造成的標準漂移。*")
    P("*若某些平台會無預警壓縮上下文，症狀會出現在這裡。*")
    P("")
    P("| 評分者 | 序位效應 ρ | 批次數 | 批次間平均分全距 | 判讀 |")
    P("|---|---:|---:|---:|---|")
    for 代 in 代號們:
        d = os.path.join(cfg.產出夾(代), "評分資料")
        序 = []; 批 = []
        if os.path.isdir(d):
            import glob as _g
            for fp in sorted(_g.glob(os.path.join(d, "*.json"))):
                try:
                    j = json.load(open(fp, encoding="utf-8"))
                except Exception:
                    continue
                vs_批 = []
                for k, rec in (j.get("評分") or {}).items():
                    vs = [v for v in (rec.get("分數") or {}).values()
                          if isinstance(v, (int, float))]
                    if vs:
                        序.append(sum(vs) / len(vs)); vs_批 += vs
                if vs_批: 批.append((os.path.basename(fp), sum(vs_批) / len(vs_批)))
        if len(序) < 8:
            P(f"| {代} | — | {len(批)} | — | 評分資料不足或未分批 |"); continue
        ρ = 信度.序位效應(序)
        漂 = (max(b for _, b in 批) - min(b for _, b in 批)) if len(批) > 1 else None
        judge = []
        if abs(ρ) >= .30: judge.append(f"順序{'越後越高' if ρ > 0 else '越後越低'}，值得看一眼")
        if 漂 is not None and 漂 > 4: judge.append("批次間差距偏大")
        P(f"| {代} | {ρ:+.3f} | {len(批)} | "
          f"{f'{漂:.1f}' if 漂 is not None else '—'} | {'；'.join(judge) or '無明顯樣態'} |")
    P("")
    P("*若各批學生是隨機分配的，序位效應與批次漂移都應接近 0。*")
    P("*|ρ| ≥ 0.30 或批次全距 > 4 分時，建議抽看最早與最晚評的各 2 份，比較標準是否一致。*")
    P("")

    P("---")
    P("")
    P("**下一步**：對帳未通過者請評分者修正（不影響判斷）。")
    P("揭露數字若有異常，抽 3 份評語把「依據檢核」的引文貼回原文，確認引文是否**真的支持那個判定**。")

    產 = cfg.產出夾(代號們[0]) if len(代號們) == 1 else os.path.join(cfg.根, "評分分析")
    os.makedirs(產, exist_ok=True)
    名 = f"揭露報表_{代號們[0]}.md" if len(代號們) == 1 else "揭露報表_比較.md"
    p = os.path.join(產, 名)
    open(p, "w", encoding="utf-8").write("\n".join(L))
    print(f"\n✓ {os.path.relpath(p)}")
    res = 產生文件("\n".join(L), p[:-3], "揭露報表", 基準路徑=產)
    print(f"  {res.訊息}")


if __name__ == "__main__": main()
