#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""比較.py — 多評分者分析（選用）

  python3 評分框架/工具/比較.py --代號 A B C [--基準 A] [--路徑 .]

輸入：同一個工作區下的多個 評分產出_<代號>/成績_<代號>.csv
輸出：評分者比較_<日期>/ 內的報告（md + html/pdf）、圖表、統計 JSON

回答三個問題：
  1. 誰比較嚴？          → 寬鬆度 β、Bland–Altman
  2. 誰跟誰排序比較像？  → Spearman 矩陣、階層聚類
  3. 分歧在哪裡？        → 題目 × 評分者交互作用（操作化指紋）

⚠ 本工具不判定誰對誰錯。最終成績一律由教師決定。
"""
from __future__ import annotations
import os, sys, csv, json, math, argparse, datetime, itertools
from collections import defaultdict
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import 設定, 讀名冊, 框架版本  # noqa
import lib.信度 as S
from lib.轉檔 import 產生文件


def 讀成績(cfg, 代號):
    p = os.path.join(cfg.產出夾(代號), f"成績_{代號}.csv")
    if not os.path.exists(p): raise SystemExit(f"找不到 {p}")
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def 分數欄(cfg):
    from lib.核心 import 欄位規格
    return [c["名"] for c in 欄位規格(cfg)["欄位"] if c["種類"] == "分數"]


def 收集(cfg, 代號們):
    主鍵 = cfg["名冊"].get("主鍵", "學號")
    欄 = 分數欄(cfg)
    X = {}          # (學生, 欄, 代號) -> 分數
    缺交 = defaultdict(set)
    姓名 = {}
    for k in 代號們:
        for r in 讀成績(cfg, k):
            sid = r[主鍵]; 姓名.setdefault(sid, r.get("姓名", ""))
            if r.get("繳交狀態") == "缺交" or r.get("任務完成度") == "未繳交":
                缺交[k].add(sid)
            for c in 欄:
                v = (r.get(c) or "").strip()
                if v and v != cfg.量尺.未繳:
                    try:
                        f = float(v)
                    except ValueError:
                        continue
                    if f > 0: X[(sid, c, k)] = f
    return X, 缺交, 姓名, 欄


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--代號", nargs="+", required=True)
    ap.add_argument("--基準"); ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    cfg = 設定(a.路徑)
    代號們 = list(dict.fromkeys(([a.基準] if a.基準 else []) + a.代號))
    if len(代號們) < 2: raise SystemExit("至少要兩個代號")

    X, 缺交, 姓名, 全欄 = 收集(cfg, 代號們)
    所有生 = sorted({s for s, _, _ in X} | set().union(*缺交.values()) if 缺交 else {s for s, _, _ in X})
    樣本 = [s for s in 所有生 if not any(s in 缺交[k] for k in 代號們)]
    # 只保留所有評分者都有分數的格位
    共同欄 = [c for c in 全欄 if all(any((s, c, k) in X for s in 樣本) for k in 代號們)]
    if not 共同欄: raise SystemExit("這些評分者沒有共同的分數欄位，無法比較")

    出 = os.path.join(cfg.根, f"評分者比較_{datetime.datetime.now():%Y%m%d}")
    os.makedirs(os.path.join(出, "圖表"), exist_ok=True)

    # 學生層矩陣
    def 學生層(s, k):
        v = [X[(s, c, k)] for c in 共同欄 if (s, c, k) in X]
        return float(np.mean(v)) if v else None
    樣本 = [s for s in 樣本 if all(學生層(s, k) is not None for k in 代號們)]
    M = np.array([[學生層(s, k) for k in 代號們] for s in 樣本])
    n, m = M.shape

    R = {"框架版本": 框架版本, "評分者": 代號們, "學生數": n, "共同格位": 共同欄,
         "缺交人數": {k: len(v) for k, v in 缺交.items()},
         "缺交一致": len({frozenset(缺交[k]) for k in 代號們}) == 1}

    # 1 描述與寬鬆度
    def 級(v):
        lv, _ = cfg.量尺.由分數推級分(v); return cfg.量尺.序位(lv)
    R["描述"] = {k: dict(平均=float(M[:, i].mean()), SD=float(M[:, i].std(ddof=1)),
                         最低=float(M[:, i].min()), 最高=float(M[:, i].max()),
                         寬鬆度β=float(M[:, i].mean() - M.mean()))
                 for i, k in enumerate(代號們)}

    # 2 一致性
    類別 = list(range(1, len(cfg.量尺.有效級分) + 1))
    R["配對"] = []
    for i, j in itertools.combinations(range(m), 2):
        xs = [(X[(s, c, 代號們[i])], X[(s, c, 代號們[j])]) for s in 樣本 for c in 共同欄
              if (s, c, 代號們[i]) in X and (s, c, 代號們[j]) in X]
        ba = [級(x) for x, _ in xs]; bb = [級(y) for _, y in xs]
        ba, bb = zip(*[(p, q) for p, q in zip(ba, bb) if p and q]) if xs else ((), ())
        qwk = S.cohen_kappa(ba, bb, 類別, "quadratic")[0] if ba else float("nan")
        ac2 = S.gwet_ac(ba, bb, 類別, "quadratic")[0] if ba else float("nan")
        d = M[:, i] - M[:, j]
        rho = S.spearman(M[:, i], M[:, j]) if hasattr(S, "spearman") else _spear(M[:, i], M[:, j])
        R["配對"].append(dict(A=代號們[i], B=代號們[j], n格位=len(ba),
                              完全一致率=round(sum(1 for p, q in zip(ba, bb) if p == q) / len(ba), 4) if ba else None,
                              QWK=float(qwk), Gwet_AC2=float(ac2), Spearman學生層=float(rho),
                              平均差=float(d.mean()),
                              一致界限=[float(d.mean() - 1.96 * d.std(ddof=1)),
                                        float(d.mean() + 1.96 * d.std(ddof=1))]))

    units = [[級(X[(s, c, k)]) if (s, c, k) in X else None for k in 代號們]
             for s in 樣本 for c in 共同欄]
    α, u = S.krippendorff_alpha(units, 類別, "ordinal")
    R["Krippendorff_α_格位層"] = float(α); R["α_單位數"] = u

    vc = S.變異成分(M)
    R["G理論_學生層"] = {k: float(v) for k, v in vc.items() if isinstance(v, (int, float, np.floating))}
    R["D研究"] = {str(k): {kk: float(vv) for kk, vv in v.items()} for k, v in S.D研究(vc).items()}

    # 3 三面向（需要完整格位）
    完整 = [s for s in 樣本 if all((s, c, k) in X for c in 共同欄 for k in 代號們)]
    ir = None
    if len(完整) >= 10 and len(共同欄) >= 3:
        A = np.array([[[X[(s, c, k)] for k in 代號們] for c in 共同欄] for s in 完整])
        R["G理論_三面向"] = S.三面向變異成分(A)
        ir = S.交互作用項(A)
        R["操作化指紋"] = {c: {k: round(float(ir[ci, ki]), 3) for ki, k in enumerate(代號們)}
                           for ci, c in enumerate(共同欄)}
        ss = float((ir ** 2).sum())
        R["交互作用來源_依評分者"] = {k: round(float((ir[:, ki] ** 2).sum() / ss), 4)
                                     for ki, k in enumerate(代號們)} if ss else {}
        R["交互作用來源_依格位"] = {c: round(float((ir[ci] ** 2).sum() / ss), 4)
                                   for ci, c in enumerate(共同欄)} if ss else {}

    # 4 相關矩陣
    R["Spearman矩陣"] = [[float(_spear(M[:, i], M[:, j])) for j in range(m)] for i in range(m)]

    # 5 個別偏離
    偏離 = sorted(({"學號": s, "姓名": 姓名.get(s, ""),
                    **{k: round(M[i, ki], 2) for ki, k in enumerate(代號們)},
                    "全距": round(float(M[i].max() - M[i].min()), 2)}
                   for i, s in enumerate(樣本)), key=lambda x: -x["全距"])
    R["個別偏離"] = 偏離
    json.dump(R, open(os.path.join(出, "比較統計.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2, default=float)

    圖 = 畫圖(出, 代號們, M, R, 共同欄, ir)
    md = 寫報告(cfg, 出, 代號們, M, R, 共同欄, 圖)
    open(os.path.join(出, "評分者比較.md"), "w", encoding="utf-8").write(md)
    res = 產生文件(md, os.path.join(出, "評分者比較"), "評分者比較", 基準路徑=出)

    P = print
    P("\n" + "═" * 70); P(f"多評分者比較　{len(代號們)} 位　{n} 位學生 × {len(共同欄)} 格"); P("═" * 70)
    P(f"  缺交判定一致：{R['缺交一致']}")
    P(f"\n  {'評分者':<20s}{'平均':>7s}{'SD':>7s}{'寬鬆度β':>9s}")
    for k in 代號們:
        d = R["描述"][k]
        P(f"  {k:<20s}{d['平均']:7.2f}{d['SD']:7.2f}{d['寬鬆度β']:+9.2f}")
    g = R["G理論_學生層"]
    P(f"\n  學生層：ICC(2,1)={g['ICC_2_1']:.3f}　G={g['G係數']:.3f}　Φ={g['Φ係數']:.3f}")
    P(f"  變異占比：學生 {g['占比_受評者']:.1%}｜評分者 {g['占比_評分者']:.1%}｜殘差 {g['占比_殘差']:.1%}")
    P(f"  格位層 Krippendorff 序位 α = {R['Krippendorff_α_格位層']:+.3f}")
    if "G理論_三面向" in R:
        o = R["G理論_三面向"]["占比"]
        P(f"\n  三面向：評分者 {o['評分者 r']:.1%}　題目×評分者（操作化）{o['題目×評分者 ir']:.1%}"
          f"　學生×評分者 {o['學生×評分者 pr']:.1%}")
        top = sorted(R["交互作用來源_依格位"].items(), key=lambda x: -x[1])[:3]
        P(f"  操作化分歧最大的格位：" + "、".join(f"{c}({v:.0%})" for c, v in top))
    P(f"\n  {res.訊息}")
    P(f"  → {出}/")


def _spear(x, y):
    rx = np.argsort(np.argsort(x)).astype(float); ry = np.argsort(np.argsort(y)).astype(float)
    rx -= rx.mean(); ry -= ry.mean()
    d = math.sqrt((rx ** 2).sum() * (ry ** 2).sum())
    return (rx * ry).sum() / d if d else float("nan")


def 畫圖(出, 代號們, M, R, 共同欄, ir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager as fm
    except ImportError:
        return []
    for p in ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
              "C:/Windows/Fonts/msjh.ttc", "/System/Library/Fonts/PingFang.ttc"]:
        if os.path.exists(p):
            try: fm.fontManager.addfont(p)
            except Exception: pass
    cjk = [f.name for f in fm.fontManager.ttflist
           if any(x in f.name for x in ("Noto Sans CJK", "Microsoft JhengHei",
                                        "PingFang", "Heiti", "Source Han Sans"))]
    plt.rcParams["font.sans-serif"] = cjk + ["Noto Sans CJK TC", "Microsoft JhengHei",
                                             "PingFang TC", "DejaVu Sans",
                                             "Droid Sans Fallback"]
    plt.rcParams["axes.unicode_minus"] = False; plt.rcParams["figure.dpi"] = 140
    d = os.path.join(出, "圖表"); 產 = []
    m = len(代號們)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4))
    bp = a1.boxplot([M[:, i] for i in range(m)], patch_artist=True, widths=.5,
                    medianprops=dict(color="black", lw=1.5), showfliers=False)
    for b in bp["boxes"]: b.set_facecolor("#c0562e"); b.set_alpha(.6)
    for i in range(m):
        a1.scatter(np.random.normal(i + 1, .06, len(M)), M[:, i], s=9, color="#333", alpha=.35)
    a1.set_xticks(range(1, m + 1)); a1.set_xticklabels(代號們, fontsize=8, rotation=15, ha="right")
    a1.set_ylabel("學生層平均分數"); a1.set_title("(a) 分數分布", fontsize=11)
    for s in ("top", "right"): a1.spines[s].set_visible(False)
    for r in range(len(M)): a2.plot(range(m), M[r], color="#bbb", lw=.6, alpha=.5)
    a2.plot(range(m), M.mean(0), color="black", lw=2.2, marker="o", ms=6)
    a2.set_xticks(range(m)); a2.set_xticklabels(代號們, fontsize=8, rotation=15, ha="right")
    a2.set_title("(b) 同一位學生的移動", fontsize=11)
    for s in ("top", "right"): a2.spines[s].set_visible(False)
    fig.tight_layout(); f = os.path.join(d, "分數分布.png"); fig.savefig(f, bbox_inches="tight",
                                                                          facecolor="white")
    plt.close(fig); 產.append("圖表/分數分布.png")

    C = np.array(R["Spearman矩陣"])
    fig, ax = plt.subplots(figsize=(1.4 * m + 2.4, 1.2 * m + 1.6))
    im = ax.imshow(C, cmap="RdYlBu_r", vmin=0, vmax=1)
    for i in range(m):
        for j in range(m):
            ax.text(j, i, f"{C[i,j]:.2f}", ha="center", va="center", fontsize=9,
                    color="white" if C[i, j] > .75 or C[i, j] < .35 else "black")
    ax.set_xticks(range(m)); ax.set_xticklabels(代號們, fontsize=8, rotation=25, ha="right")
    ax.set_yticks(range(m)); ax.set_yticklabels(代號們, fontsize=8)
    ax.set_title("Spearman ρ（學生層排序一致性）", fontsize=11)
    fig.colorbar(im, ax=ax, fraction=.046)
    f = os.path.join(d, "相關矩陣.png"); fig.savefig(f, bbox_inches="tight", facecolor="white")
    plt.close(fig); 產.append("圖表/相關矩陣.png")

    if ir is not None:
        vmax = max(abs(ir).max(), 1e-9)
        h = max(3.0, .34 * len(共同欄))
        fig, ax = plt.subplots(figsize=(1.5 * m + 4.5, h))
        im = ax.imshow(ir, cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
        for i in range(len(共同欄)):
            for j in range(m):
                ax.text(j, i, f"{ir[i,j]:+.1f}", ha="center", va="center", fontsize=7.5,
                        color="white" if abs(ir[i, j]) > vmax * .6 else "#222")
        ax.set_xticks(range(m)); ax.set_xticklabels(代號們, fontsize=8, rotation=20, ha="right")
        ax.set_yticks(range(len(共同欄))); ax.set_yticklabels(共同欄, fontsize=7.5)
        ax.set_title("操作化指紋：題目 × 評分者交互作用\n紅=該評分者在該格較寬鬆，藍=較嚴格",
                     fontsize=10.5)
        fig.colorbar(im, ax=ax, fraction=.02, label="偏離（分）")
        f = os.path.join(d, "操作化指紋.png"); fig.savefig(f, bbox_inches="tight", facecolor="white")
        plt.close(fig); 產.append("圖表/操作化指紋.png")
    return 產


def 寫報告(cfg, 出, 代號們, M, R, 共同欄, 圖):
    L = [f"# 評分者比較　{cfg['作業'].get('名稱','')}", "",
         f"**評分者**：{'、'.join(代號們)}　|　**學生數**：{R['學生數']}　"
         f"|　**共同格位**：{len(共同欄)}　|　**產生時間**：{datetime.datetime.now():%Y-%m-%d %H:%M}", "",
         "> 本報告不判定誰對誰錯。最終成績一律由教師決定。", "",
         "## 1. 客觀事實層", "",
         f"缺交判定{'**完全一致**' if R['缺交一致'] else '**不一致——這是應該優先處理的事實問題**'}"
         f"（各評分者判定人數：{R['缺交人數']}）。", ""]
    if not R["缺交一致"]:
        L += ["⚠ 缺交判定不一致代表至少有一位評分者弄錯了客觀事實。",
              "先把這件事查清楚，再看下面的分數比較。", ""]

    L += ["## 2. 誰比較嚴", "",
          "| 評分者 | 平均 | SD | 最低 | 最高 | 寬鬆度 β |", "|---|---:|---:|---:|---:|---:|"]
    for k in 代號們:
        d = R["描述"][k]
        L.append(f"| {k} | {d['平均']:.2f} | {d['SD']:.2f} | {d['最低']:.1f} | "
                 f"{d['最高']:.1f} | {d['寬鬆度β']:+.2f} |")
    β = [R["描述"][k]["寬鬆度β"] for k in 代號們]
    L += ["", f"寬鬆度全距 **{max(β)-min(β):.2f} 分**。", ""]
    if 圖: L += [f"![分數分布]({圖[0]})", ""]

    L += ["## 3. 一致性", "",
          "| 配對 | 格位數 | 完全一致率 | 二次加權 κ | Gwet AC2 | 學生層 ρ | 平均差 | 一致界限 |",
          "|---|---:|---:|---:|---:|---:|---:|---|"]
    for e in R["配對"]:
        L.append(f"| {e['A']} × {e['B']} | {e['n格位']} | "
                 f"{('%.1f%%' % (e['完全一致率']*100)) if e['完全一致率'] is not None else '—'} | "
                 f"{e['QWK']:+.3f} | {e['Gwet_AC2']:+.3f} | {e['Spearman學生層']:+.3f} | "
                 f"{e['平均差']:+.2f} | [{e['一致界限'][0]:.1f}, {e['一致界限'][1]:.1f}] |")
    g = R["G理論_學生層"]
    L += ["", f"格位層 Krippendorff 序位 α = **{R['Krippendorff_α_格位層']:+.3f}**"
          f"（{R['α_單位數']} 個單位）", "",
          "| 學生層指標 | 值 | 怎麼讀 |", "|---|---:|---|",
          f"| 變異占比・學生 | {g['占比_受評者']:.1%} | 越高越好，代表分數主要反映學生差異 |",
          f"| 變異占比・評分者 | {g['占比_評分者']:.1%} | 越低越好，代表換誰評結果差不多 |",
          f"| ICC(2,1) | {g['ICC_2_1']:.3f} | 單一評分者的絕對分數可信度 |",
          f"| G 係數 | {g['G係數']:.3f} | 用於排名／挑示範作品 |",
          f"| Φ 係數 | {g['Φ係數']:.3f} | 用於給絕對分數與等第 |", ""]
    if 圖 and len(圖) > 1: L += [f"![相關矩陣]({圖[1]})", ""]
    L += ["參考：Φ ≥ .80 才適合直接拿分數當成績；G ≥ .80 適合排名。",
          f"若只用一位評分者，本次資料的估計為 G = {R['D研究']['1']['G']:.3f}、"
          f"Φ = {R['D研究']['1']['Φ']:.3f}。", ""]

    if "G理論_三面向" in R:
        o = R["G理論_三面向"]["占比"]
        L += ["## 4. 分歧在哪裡（操作化指紋）", "",
              "把變異拆成七個來源。**「題目 × 評分者」就是操作化差異的統計對應物**——",
              "它衡量的不是誰比較嚴，而是誰認為哪一題該嚴。", "",
              "| 來源 | 占比 |", "|---|---:|"]
        for k, v in sorted(o.items(), key=lambda x: -x[1]):
            mark = " ← 操作化" if "題目×評分者" in k else ""
            L.append(f"| {k}{mark} | {v:.1%} |")
        L += ["", f"G 係數 {R['G理論_三面向']['G係數']:.3f}　Φ 係數 {R['G理論_三面向']['Φ係數']:.3f}"
              "（逐格決策，比學生層低是正常的）", "",
              "**交互作用主要由誰貢獻**（平均分擔應為 "
              f"{1/len(代號們):.0%}）：", ""]
        for k, v in sorted(R["交互作用來源_依評分者"].items(), key=lambda x: -x[1]):
            L.append(f"- {k}：{v:.1%}")
        top = sorted(R["交互作用來源_依格位"].items(), key=lambda x: -x[1])[:6]
        L += ["", "**分歧最大的格位**：", "", "| 格位 | 占交互作用 |", "|---|---:|"]
        for c, v in top: L.append(f"| {c} | {v:.1%} |")
        L += ["", "⚑ 這幾格值得回頭看評分細則——通常是判準寫得不夠可操作，",
              "或不同評分者對該題的「什麼算做到了」有實質不同的理解。", ""]
        if len(圖) > 2: L += [f"![操作化指紋]({圖[2]})", ""]

    L += ["## 5. 建議教師複核的個案", "",
          "全距最大的前 10 位。全距大不代表誰錯，代表這幾份**難評**。", "",
          "| 學號 | 姓名 | " + " | ".join(代號們) + " | 全距 |",
          "|---|---|" + "---|" * (len(代號們) + 1)]
    for r in R["個別偏離"][:10]:
        L.append(f"| {r['學號']} | {r['姓名']} | " +
                 " | ".join(f"{r[k]:.1f}" for k in 代號們) + f" | **{r['全距']:.1f}** |")
    L += ["", "---", "",
          "*本報告由 `評分框架/工具/比較.py` 產生。統計方法與驗證見 `評分框架/工具/lib/信度.py`。*"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
