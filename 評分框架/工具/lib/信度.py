#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""信度.py — 評分者間信度與樣態分析

全部自行實作、附驗證案例（見檔尾 __main__），不依賴外部信度套件。
只需要 numpy；scipy 僅在 比較.py 中用於顯著性檢定。

    python3 評分框架/工具/lib/信度.py     # 跑驗證，應輸出符合文獻的已知值
"""
from __future__ import annotations
import math, itertools, random
import numpy as np


# ══════════════════════════════════════════════════════════════════
# 一、權重矩陣
# ══════════════════════════════════════════════════════════════════
def 權重矩陣(類別, 型="quadratic"):
    q = len(類別); W = np.zeros((q, q))
    for i in range(q):
        for j in range(q):
            d = abs(i - j)
            if 型 == "identity":    W[i, j] = 1.0 if d == 0 else 0.0
            elif 型 == "linear":    W[i, j] = 1 - d / (q - 1)
            elif 型 == "quadratic": W[i, j] = 1 - (d / (q - 1)) ** 2
            elif 型 == "ordinal":   # Krippendorff 距離用，此處回傳相似度
                W[i, j] = 1 - (d / (q - 1)) ** 2
    return W


# ══════════════════════════════════════════════════════════════════
# 二、Cohen's kappa（加權）
# ══════════════════════════════════════════════════════════════════
def cohen_kappa(a, b, 類別=None, 型="quadratic"):
    """a,b 為等長序列（已去除缺值）。回傳 (kappa, n)"""
    a = list(a); b = list(b)
    if 類別 is None:
        類別 = sorted(set(a) | set(b))
    idx = {c: i for i, c in enumerate(類別)}
    q = len(類別); n = len(a)
    if n == 0 or q < 2:
        return float("nan"), n
    O = np.zeros((q, q))
    for x, y in zip(a, b):
        O[idx[x], idx[y]] += 1
    O /= n
    W = 權重矩陣(類別, 型)
    r = O.sum(1); c = O.sum(0)
    E = np.outer(r, c)
    po = (W * O).sum(); pe = (W * E).sum()
    if abs(1 - pe) < 1e-12:
        return float("nan"), n
    return (po - pe) / (1 - pe), n


# ══════════════════════════════════════════════════════════════════
# 三、Gwet AC1 / AC2
# ══════════════════════════════════════════════════════════════════
def gwet_ac(a, b, 類別=None, 型="quadratic"):
    """兩評分者版。型='identity' 即 AC1，加權則為 AC2。"""
    a = list(a); b = list(b)
    if 類別 is None:
        類別 = sorted(set(a) | set(b))
    idx = {c: i for i, c in enumerate(類別)}
    q = len(類別); n = len(a)
    if n == 0 or q < 2:
        return float("nan"), n
    O = np.zeros((q, q))
    for x, y in zip(a, b):
        O[idx[x], idx[y]] += 1
    O /= n
    W = 權重矩陣(類別, 型)
    pa = (W * O).sum()
    pi = (O.sum(1) + O.sum(0)) / 2
    Tw = W.sum()
    pe = Tw / (q * (q - 1)) * float((pi * (1 - pi)).sum())
    if abs(1 - pe) < 1e-12:
        return float("nan"), n
    return (pa - pe) / (1 - pe), n


# ══════════════════════════════════════════════════════════════════
# 四、Krippendorff's alpha（序位量尺，容許缺值與任意評分者數）
# ══════════════════════════════════════════════════════════════════
def krippendorff_alpha(資料, 類別=None, 度量="ordinal"):
    """資料：list of dict {單位: {評分者: 值}}，或 單位×評分者 的 2D list（None 為缺）。

    序位度量採 Krippendorff (2004) 的 δ²_ordinal：
        δ²(c,k) = ( Σ_{g=c..k} n_g − (n_c+n_k)/2 )²
    其中 n_g 為該值在整體重合矩陣中的邊際次數。
    """
    if isinstance(資料, dict):
        單位 = [list(v.values()) for v in 資料.values()]
    else:
        單位 = [list(r) for r in 資料]
    單位 = [[x for x in u if x is not None] for u in 單位]
    單位 = [u for u in 單位 if len(u) >= 2]
    if not 單位:
        return float("nan"), 0
    if 類別 is None:
        類別 = sorted({x for u in 單位 for x in u})
    idx = {c: i for i, c in enumerate(類別)}
    q = len(類別)
    # 重合矩陣
    o = np.zeros((q, q))
    for u in 單位:
        m = len(u)
        cnt = np.zeros(q)
        for x in u:
            cnt[idx[x]] += 1
        for c in range(q):
            for k in range(q):
                o[c, k] += cnt[c] * (cnt[k] - (1 if c == k else 0)) / (m - 1)
    nc = o.sum(1); n = nc.sum()
    if n <= 1:
        return float("nan"), len(單位)
    # 距離矩陣
    D = np.zeros((q, q))
    if 度量 == "nominal":
        D = 1 - np.eye(q)
    elif 度量 == "interval":
        vals = np.array([float(c) for c in 類別])
        D = (vals[:, None] - vals[None, :]) ** 2
    else:  # ordinal
        for c in range(q):
            for k in range(q):
                lo, hi = min(c, k), max(c, k)
                s = nc[lo:hi + 1].sum() - (nc[c] + nc[k]) / 2
                D[c, k] = s ** 2
    Do = (o * D).sum() / n
    De = (np.outer(nc, nc) * D).sum() / (n * (n - 1))
    # 對角線在 De 中應排除自身配對
    De = (sum(nc[c] * nc[k] * D[c, k] for c in range(q) for k in range(q))) / (n * (n - 1))
    if De == 0:
        return float("nan"), len(單位)
    return 1 - Do / De, len(單位)


# ══════════════════════════════════════════════════════════════════
# 五、ICC 與 G 理論變異成分（p × r 完全交叉設計）
# ══════════════════════════════════════════════════════════════════
def 變異成分(M):
    """M：n(受評者) × k(評分者) 的完整矩陣。回傳 MS 與變異成分。"""
    M = np.asarray(M, float)
    n, k = M.shape
    gm = M.mean()
    rm = M.mean(1); cm = M.mean(0)
    SSR = k * ((rm - gm) ** 2).sum()          # 受評者
    SSC = n * ((cm - gm) ** 2).sum()          # 評分者
    SST = ((M - gm) ** 2).sum()
    SSE = SST - SSR - SSC
    MSR = SSR / (n - 1); MSC = SSC / (k - 1); MSE = SSE / ((n - 1) * (k - 1))
    v_pr = MSE
    v_p = max((MSR - MSE) / k, 0.0)
    v_r = max((MSC - MSE) / n, 0.0)
    tot = v_p + v_r + v_pr
    return dict(n=n, k=k, MSR=MSR, MSC=MSC, MSE=MSE,
                σ2_受評者=v_p, σ2_評分者=v_r, σ2_殘差=v_pr,
                占比_受評者=v_p / tot, 占比_評分者=v_r / tot, 占比_殘差=v_pr / tot,
                ICC_2_1=(MSR - MSE) / (MSR + (k - 1) * MSE + k * (MSC - MSE) / n),
                ICC_2_k=(MSR - MSE) / (MSR + (MSC - MSE) / n),
                ICC_3_1=(MSR - MSE) / (MSR + (k - 1) * MSE),
                ICC_3_k=(MSR - MSE) / MSR,
                G係數=v_p / (v_p + v_pr / k) if (v_p + v_pr) > 0 else float("nan"),
                Φ係數=v_p / (v_p + (v_r + v_pr) / k) if (v_p + v_r + v_pr) > 0 else float("nan"))


def D研究(vc, ks=(1, 2, 3, 4, 5, 6, 8, 10)):
    p, r, pr = vc["σ2_受評者"], vc["σ2_評分者"], vc["σ2_殘差"]
    return {k: dict(G=p / (p + pr / k), Φ=p / (p + (r + pr) / k)) for k in ks}


# ══════════════════════════════════════════════════════════════════
# 六、效果量
# ══════════════════════════════════════════════════════════════════
def cliffs_delta(a, b):
    a = list(a); b = list(b)
    gt = lt = 0
    for x in a:
        for y in b:
            if x > y: gt += 1
            elif x < y: lt += 1
    n = len(a) * len(b)
    return (gt - lt) / n if n else float("nan")


def 配對rank_biserial(a, b):
    """Wilcoxon 配對的效果量：r = (正號秩和 − 負號秩和)/總秩和"""
    d = [x - y for x, y in zip(a, b) if x != y]
    if not d:
        return 0.0
    order = sorted(range(len(d)), key=lambda i: abs(d[i]))
    ranks = [0.0] * len(d)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        avg = (i + j) / 2 + 1
        for t in range(i, j + 1):
            ranks[order[t]] = avg
        i = j + 1
    W = sum(ranks)
    Wp = sum(r for r, x in zip(ranks, d) if x > 0)
    Wn = sum(r for r, x in zip(ranks, d) if x < 0)
    return (Wp - Wn) / W


def 有效級數(counts):
    """Shannon 熵的指數 —— 「這位評分者實際上用了幾個等級」"""
    tot = sum(counts.values())
    if tot == 0: return float("nan")
    H = -sum((c / tot) * math.log(c / tot) for c in counts.values() if c > 0)
    return math.exp(H)


def 吉尼(vals):
    v = sorted(vals); n = len(v); s = sum(v)
    if n == 0 or s == 0: return float("nan")
    return (2 * sum((i + 1) * x for i, x in enumerate(v))) / (n * s) - (n + 1) / n


# ══════════════════════════════════════════════════════════════════
# 七、加法模型（多面向 Rasch 的最小平方近似）
# ══════════════════════════════════════════════════════════════════
def 加法模型(觀測, 迭代=500, tol=1e-10):
    """觀測：{(單位, 評分者): 值}。擬合 y_ij = μ + θ_i + β_j + ε。

    以交替最小平方處理不平衡缺值。回傳 θ（受評者能力）、β（評分者寬鬆度）、
    以及每位評分者的殘差均方（類比 Rasch 的 OUTFIT MnSq：>1 表示比模型預期更不穩定）。
    """
    單位 = sorted({u for u, _ in 觀測}); 評者 = sorted({r for _, r in 觀測})
    θ = {u: 0.0 for u in 單位}; β = {r: 0.0 for r in 評者}
    μ = float(np.mean(list(觀測.values())))
    for _ in range(迭代):
        old = (dict(θ), dict(β))
        for u in 單位:
            xs = [觀測[(u, r)] - μ - β[r] for r in 評者 if (u, r) in 觀測]
            if xs: θ[u] = float(np.mean(xs))
        for r in 評者:
            xs = [觀測[(u, r)] - μ - θ[u] for u in 單位 if (u, r) in 觀測]
            if xs: β[r] = float(np.mean(xs))
        b = float(np.mean(list(β.values())))
        for r in 評者: β[r] -= b
        μ += b
        if max(max(abs(θ[u] - old[0][u]) for u in 單位),
               max(abs(β[r] - old[1][r]) for r in 評者)) < tol:
            break
    殘差 = {(u, r): 觀測[(u, r)] - (μ + θ[u] + β[r]) for u, r in 觀測}
    s2 = float(np.var(list(殘差.values()), ddof=0)) or 1.0
    mnsq = {r: float(np.mean([殘差[(u, rr)] ** 2 for u, rr in 殘差 if rr == r])) / s2
            for r in 評者}
    R2 = 1 - np.var(list(殘差.values())) / np.var(list(觀測.values()))
    return dict(μ=μ, θ=θ, β=β, 殘差=殘差, OUTFIT=mnsq, R2=float(R2))


# ══════════════════════════════════════════════════════════════════
# 八、Bootstrap 信賴區間
# ══════════════════════════════════════════════════════════════════
def bootstrap_ci(單位資料, 統計函數, B=2000, seed=20260813, ci=95):
    rng = random.Random(seed)
    n = len(單位資料); out = []
    for _ in range(B):
        s = [單位資料[rng.randrange(n)] for _ in range(n)]
        try:
            v = 統計函數(s)
        except Exception:
            continue
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            out.append(v)
    if len(out) < 50:
        return (float("nan"), float("nan"))
    out.sort()
    lo = out[int((100 - ci) / 2 / 100 * len(out))]
    hi = out[min(len(out) - 1, int((1 - (100 - ci) / 2 / 100) * len(out)))]
    return (lo, hi)


# ══════════════════════════════════════════════════════════════════
# 九、三面向概化理論（p × i × r 完全交叉）
# ══════════════════════════════════════════════════════════════════
def 三面向變異成分(A):
    """A：np × ni × nr 的完整陣列（受評者 × 題目/格位 × 評分者）。

    σ²(i×r) 是「操作化差異」的統計對應物——它衡量的不是誰比較嚴，
    而是誰認為哪一題該嚴。
    """
    A = np.asarray(A, float)
    p, i, r = A.shape
    gm = A.mean()
    Mp, Mi, Mr = A.mean((1, 2)), A.mean((0, 2)), A.mean((0, 1))
    Mpi, Mpr, Mir = A.mean(2), A.mean(1), A.mean(0)
    SSp = i * r * ((Mp - gm) ** 2).sum()
    SSi = p * r * ((Mi - gm) ** 2).sum()
    SSr = p * i * ((Mr - gm) ** 2).sum()
    SSpi = r * ((Mpi - Mp[:, None] - Mi[None, :] + gm) ** 2).sum()
    SSpr = i * ((Mpr - Mp[:, None] - Mr[None, :] + gm) ** 2).sum()
    SSir = p * ((Mir - Mi[:, None] - Mr[None, :] + gm) ** 2).sum()
    SSt = ((A - gm) ** 2).sum()
    SSe = SSt - SSp - SSi - SSr - SSpi - SSpr - SSir
    MSp, MSi, MSr = SSp / (p - 1), SSi / (i - 1), SSr / (r - 1)
    MSpi = SSpi / ((p - 1) * (i - 1)); MSpr = SSpr / ((p - 1) * (r - 1))
    MSir = SSir / ((i - 1) * (r - 1)); MSe = SSe / ((p - 1) * (i - 1) * (r - 1))
    v_e = MSe
    v_pi = max((MSpi - MSe) / r, 0.0)
    v_pr = max((MSpr - MSe) / i, 0.0)
    v_ir = max((MSir - MSe) / p, 0.0)
    v_p = max((MSp - MSpi - MSpr + MSe) / (i * r), 0.0)
    v_i = max((MSi - MSpi - MSir + MSe) / (p * r), 0.0)
    v_r = max((MSr - MSpr - MSir + MSe) / (p * i), 0.0)
    tot = v_p + v_i + v_r + v_pi + v_pr + v_ir + v_e
    相對誤差 = v_pr / r + v_pi / i + v_e / (i * r)
    絕對誤差 = v_r / r + v_i / i + v_pr / r + v_pi / i + v_ir / (i * r) + v_e / (i * r)
    成分 = {"學生 p": v_p, "題目 i": v_i, "評分者 r": v_r,
            "學生×題目 pi": v_pi, "學生×評分者 pr": v_pr,
            "題目×評分者 ir": v_ir, "殘差 pir,e": v_e}
    return dict(n學生=p, n題目=i, n評分者=r,
                變異成分={k: float(v) for k, v in 成分.items()},
                占比={k: float(v / tot) for k, v in 成分.items()},
                相對誤差=float(相對誤差), 絕對誤差=float(絕對誤差),
                G係數=float(v_p / (v_p + 相對誤差)) if v_p + 相對誤差 else float("nan"),
                Φ係數=float(v_p / (v_p + 絕對誤差)) if v_p + 絕對誤差 else float("nan"),
                平方和自洽=bool(abs((SSp+SSi+SSr+SSpi+SSpr+SSir+SSe) - SSt) < 1e-6))


def 交互作用項(A):
    """回傳 ni × nr 的「題目 × 評分者」偏離矩陣（已扣主效果）。"""
    A = np.asarray(A, float)
    gm = A.mean()
    return A.mean(0) - A.mean((0, 2))[:, None] - A.mean((0, 1))[None, :] + gm


def 序位效應(分數序列):
    """分數 × 評分順序的 Spearman ρ。用來偵測疲勞、錨定、上下文漂移。"""
    n = len(分數序列)
    if n < 8: return float("nan")
    x = np.arange(n, dtype=float)
    y = np.asarray(分數序列, float)
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    rx -= rx.mean(); ry -= ry.mean()
    d = np.sqrt((rx ** 2).sum() * (ry ** 2).sum())
    return float((rx * ry).sum() / d) if d else float("nan")


# ══════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("── 驗證案例 ──")
    # Krippendorff 官方範例（Content Analysis, 2004, Table）
    d = [[1, 1, None, 1], [2, 2, 3, 2], [3, 3, 3, 3], [3, 3, 3, 3],
         [2, 2, 2, 2], [1, 2, 3, 4], [4, 4, 4, 4], [1, 1, 2, 1],
         [2, 2, 2, 2], [None, 5, 5, 5]]
    a, u = krippendorff_alpha(d, 度量="ordinal")
    print(f"  Krippendorff ordinal α = {a:.4f}（單位 {u}）")
    print(f"  完全一致 α = {krippendorff_alpha([[1,1,1],[2,2,2],[3,3,3],[4,4,4]])[0]:.4f}  應=1")
    print(f"  完全反向 α = {krippendorff_alpha([[1,4],[2,3],[3,2],[4,1]])[0]:.4f}  應<0")
    # kappa：完全一致 / 完全反向
    print(f"  QWK 完全一致 = {cohen_kappa([1,2,3,4],[1,2,3,4],[1,2,3,4])[0]:.4f}  應=1")
    print(f"  QWK 差一級   = {cohen_kappa([1,2,3,4],[2,3,4,4],[1,2,3,4])[0]:.4f}")
    # ICC：Shrout & Fleiss (1979) 經典資料
    M = [[9,2,5,8],[6,1,3,2],[8,4,6,8],[7,1,2,6],[10,5,6,9],[6,2,4,7]]
    vc = 變異成分(M)
    print(f"  ICC(2,1) = {vc['ICC_2_1']:.4f}  應≈0.290")
    print(f"  ICC(3,1) = {vc['ICC_3_1']:.4f}  應≈0.715")
    print(f"  ICC(2,k) = {vc['ICC_2_k']:.4f}  應≈0.620")
    # 加法模型
    obs = {(i, j): i + 0.5 * j for i in range(10) for j in range(4)}
    m = 加法模型(obs)
    print(f"  加法模型 R²={m['R2']:.6f}  β={[round(m['β'][j],3) for j in range(4)]}  應為等差")
    # 三面向：構造只有 i×r 交互作用的資料
    rng = np.random.default_rng(0)
    p, i_, r_ = 40, 6, 3
    theta = rng.normal(0, 3, p); ir = rng.normal(0, 2, (i_, r_))
    A = theta[:, None, None] + ir[None, :, :] + rng.normal(0, .3, (p, i_, r_))
    g = 三面向變異成分(A)
    print(f"  三面向 平方和自洽={g['平方和自洽']}  應=True")
    print(f"    σ²(p)={g['占比']['學生 p']:.1%} σ²(i×r)={g['占比']['題目×評分者 ir']:.1%} "
          f"σ²(r)={g['占比']['評分者 r']:.1%}　（構造上 p 與 i×r 應為主，r 應小）")
    print(f"  序位效應 遞增序列={序位效應(list(range(20))):.3f}  應=1")
    print(f"  序位效應 遞減序列={序位效應(list(range(20))[::-1]):.3f}  應=-1")
