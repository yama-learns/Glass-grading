#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""進度.py — 評分途中的檢查（不是門檻）

  python3 評分框架/工具/進度.py --代號 <代號> [--路徑 .]

**為什麼要有這支工具**
實測中曾有一次評分在 6 分鐘內「跑完」70 份（每份 4 秒）。事後的揭露報表
準確地抓到了它，但那時額度與時間都已經花光。這支工具讓同樣的訊號在
花掉 10% 額度時就出現。

**它不會擋你。** 它沒有 pass/fail，不回傳非零 exit code。
它唯一的要求是：**把結果轉達給使用者，由使用者決定要繼續還是重來。**
"""
from __future__ import annotations
import os, re, sys, json, glob, argparse, datetime
from collections import Counter, defaultdict
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import 設定, 讀名冊, 學生鍵, 正規化, 讀宣告  # noqa

# 實測基準（來源：10 次評分實測，見 設計筆記.md）
基準 = {
    "每份秒數":   {"認真": (40, 90),  "失效": 4,    "說明": "確實逐份閱讀者實測 43–55 秒/份；某次未閱讀的產出為 4 秒/份"},
    "評語重複率": {"認真": (0, .01),  "失效": .16,  "說明": "確實逐份閱讀者實測 0%–0.7%；失效者 16.2%，某次完全未閱讀者 93.5%"},
    "引文可溯率": {"認真": (.95, 1),  "失效": .55,  "說明": "確實逐份閱讀者實測 100%；失效者 54.5%–54.8%"},
    "向度共變":   {"認真": (.40, .70), "失效": .80, "說明": "人工錨點 33.6%；認真逐份閱讀的 AI 實測 57%–66%；把單一判斷複製到所有向度者 100%"},
}


def 讀評分資料(cfg, 代號):
    d = os.path.join(cfg.產出夾(代號), "評分資料")
    out, 檔序 = {}, []
    for p in sorted(glob.glob(os.path.join(d, "*.json"))):
        try:
            j = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        ks = list((j.get("評分") or {}).keys())
        檔序.append((os.path.basename(p), ks))
        out.update(j.get("評分") or {})
    return out, 檔序


def 評語指標(cfg, 代號, 鍵們):
    d = os.path.join(cfg.產出夾(代號), "評語")
    區段 = cfg.評語區段; 質性 = 區段[1:4]; 尾 = 區段[-1]
    原文 = {}
    if os.path.isdir(cfg.文本夾):
        for f in os.listdir(cfg.文本夾):
            if f.endswith(".md"):
                原文[f[:-3]] = 正規化(open(os.path.join(cfg.文本夾, f), encoding="utf-8").read())
    QP = re.compile(r'["“「『]([^"”」』|\n]{6,80})["”」』]')
    句 = Counter(); 總 = 0; 命中 = 未中 = 0; 引文位置 = defaultdict(list); 檔數 = 0
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if not f.endswith(".md"): continue
            k = f.split("_評語_")[0]
            if 鍵們 and k not in 鍵們: continue
            檔數 += 1
            t = open(os.path.join(d, f), encoding="utf-8").read()
            for q in QP.findall(t.split(f"## {尾}")[-1]):
                nq = 正規化(q); 引文位置[nq].append(k)
                if nq in 原文.get(k, ""): 命中 += 1
                else: 未中 += 1
            for s in 質性:
                if f"## {s}" not in t: continue
                seg = t.split(f"## {s}")[1].split("\n##")[0]
                for L in re.findall(r"^[-*]\s+(.+)$", seg, re.M):
                    L = 正規化(re.sub(r"[「『\"“][^」』\"”]*[」』\"”]", "", L))
                    if len(L) > 12: 句[L] += 1; 總 += 1
    重複 = sum(n for n, c in [(n, c) for n, c in 句.items()] if False)  # placeholder
    重複 = sum(c for s, c in 句.items() if c >= 3)
    tot = 命中 + 未中
    return dict(評語檔數=檔數, 條列總數=總,
                評語重複率=(重複 / 總) if 總 else None,
                最高頻句=[(s[:44], c) for s, c in 句.most_common(3) if c >= 3],
                引文總數=tot, 引文可溯率=(命中 / tot) if tot else None,
                跨學生重複引文=sum(1 for q, ks in 引文位置.items() if len(set(ks)) > 1))


def 向度共變(cfg, 評分):
    """同一任務內，兩向度落在同一級分的比率。"""
    ds = [d["id"] for d in cfg.向度]
    if len(ds) < 2: return None
    任務ids = [t["id"] for t in cfg.任務] or ["整體"]
    同 = 全 = 0
    for k, rec in 評分.items():
        分 = rec.get("分數") or {}
        for t in 任務ids:
            vals = []
            for d in cfg.向度:
                ts = d.get("適用任務", ["整體"])
                base = d["id"] if ts == ["整體"] or t not in ts else f"{d['id']}_{t}"
                v = 分.get(base)
                if isinstance(v, (int, float)):
                    lv, _ = cfg.量尺.由分數推級分(v)
                    if lv: vals.append(lv)
            for i in range(len(vals)):
                for j in range(i + 1, len(vals)):
                    全 += 1; 同 += (vals[i] == vals[j])
    return (同 / 全) if 全 else None


def 判讀(名, 值):
    b = 基準.get(名)
    if b is None or 值 is None: return "—", ""
    lo, hi = b["認真"]
    if 名 == "每份秒數":
        if 值 < b["失效"] * 2.5: return "⚠", "遠低於實測基準"
        if 值 < lo: return "?", "偏低"
        return "✓", ""
    if 名 == "評語重複率":
        if 值 >= b["失效"] * .5: return "⚠", "遠高於實測基準"
        if 值 > hi: return "?", "偏高"
        return "✓", ""
    if 名 == "引文可溯率":
        if 值 <= b["失效"] + .2: return "⚠", "遠低於實測基準"
        if 值 < lo: return "?", "偏低"
        return "✓", ""
    if 名 == "向度共變":
        if 值 >= b["失效"]: return "⚠", "接近向度塌縮"
        if 值 > hi: return "?", "偏高"
        return "✓", ""
    return "—", ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號", required=True)
    ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    cfg = 設定(a.路徑)
    代號 = a.代號

    名冊 = 讀名冊(cfg)
    應評 = len(名冊)
    評分, 檔序 = 讀評分資料(cfg, 代號)
    已評 = len(評分)

    宣 = 讀宣告(cfg, 代號)
    秒 = 每份 = None; 時段 = "無執行宣告（是不是忘了跑 開始.py？）"
    if 宣 and 宣.get("開始時間"):
        try:
            t0 = datetime.datetime.fromisoformat(宣["開始時間"])
            now = datetime.datetime.now()
            秒 = (now - t0).total_seconds()
            每份 = 秒 / 已評 if 已評 else None
            時段 = f"{t0:%H:%M} → {now:%H:%M}（工具捕捉，共 {秒/60:.0f} 分）"
        except Exception:
            pass

    ev = 評語指標(cfg, 代號, set(評分))
    共變 = 向度共變(cfg, 評分)

    # 批次漂移
    批 = []
    for fn, ks in 檔序:
        vs = [v for k in ks for v in (評分.get(k, {}).get("分數") or {}).values()
              if isinstance(v, (int, float))]
        if vs: 批.append((fn, len(ks), sum(vs) / len(vs)))
    漂移 = (max(x[2] for x in 批) - min(x[2] for x in 批)) if len(批) > 1 else None

    P = print
    P("\n" + "═" * 68)
    P(f"進度檢查　{代號}　已完成 {已評} / {應評}　({已評/應評:.0%})" if 應評 else "進度檢查")
    P("═" * 68)
    P(f"  耗時：{時段}")
    if 已評 == 0:
        P("\n  尚未寫入任何評分資料。評完前幾份、寫進 評分產出_*/評分資料/*.json 後再跑一次。")
        return

    列 = [("每份秒數", 每份, "{:.0f} 秒"),
          ("評語重複率", ev["評語重複率"], "{:.1%}"),
          ("引文可溯率", ev["引文可溯率"], "{:.1%}"),
          ("向度共變", 共變, "{:.1%}")]
    P(f"\n  {'指標':<12s}{'目前':>10s}   {'實測基準':<34s}")
    P("  " + "─" * 62)
    警 = []
    for 名, v, fmt in 列:
        mark, note = 判讀(名, v)
        b = 基準[名]
        vs = fmt.format(v) if v is not None else "（尚無資料）"
        rng = (f"{b['認真'][0]:.0%}–{b['認真'][1]:.0%}" if 名 != "每份秒數"
               else f"{b['認真'][0]:.0f}–{b['認真'][1]:.0f} 秒")
        P(f"  {名:<12s}{vs:>10s} {mark} 認真者 {rng}")
        if mark == "⚠": 警.append((名, vs, note, b["說明"]))

    if ev["最高頻句"]:
        P(f"\n  重複最多的評語句：")
        for s, c in ev["最高頻句"]: P(f"    ×{c}　{s}")
    if ev["跨學生重複引文"]:
        P(f"  跨學生重複引文：{ev['跨學生重複引文']} 則"
          f"（同一句原文被用在不同學生身上，通常代表引文不是從該生作品取的）")
    if 漂移 is not None:
        P(f"\n  批次間平均分漂移：{漂移:.1f} 分（{len(批)} 批）")
        for fn, n, m in 批: P(f"    {fn:<16s} {n:3d} 份　平均 {m:.1f}")
        if 漂移 > 4:
            P(f"    ⚠ 批次之間差距偏大。若各批的學生是隨機分配的，這可能代表標準在過程中漂移了。")

    P("\n" + "─" * 68)
    if 警:
        P("  ⚠ 有 %d 項偏離實測基準：" % len(警))
        for 名, vs, note, 說明 in 警:
            P(f"    · {名} = {vs}（{note}）")
            P(f"      {說明}")
        P("")
        P("  這**不是**失敗判定，也不會擋你。三項以上同時偏離時，最常見的原因是")
        P("  沒有逐份讀完全文。")
        P("")
        P("  ⚑ 你現在要做的事：把上面的數字原樣告訴使用者，說明你認為原因是什麼，")
        P("    然後問他要繼續、還是停下來調整做法。**不要自行決定繼續。**")
        P("    ⛔ 不要為了讓這些數字好看而修改已寫好的分數或評語（AGENTS.md R3）。")
    else:
        P("  目前沒有指標偏離實測基準。")
        P("  ⚑ 仍請把「已完成 N 份、每份約 M 秒」告訴使用者，讓他知道進度。")
    P("")


if __name__ == "__main__":
    main()
