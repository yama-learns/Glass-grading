#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交換.py — 把「rubric 的操作化」做成可交換的模組

  python3 評分框架/工具/交換.py --匯出 <名稱> [--路徑 .]
  python3 評分框架/工具/交換.py --匯入 <模組包路徑> [--路徑 .] [--強制]
  python3 評分框架/工具/交換.py --列出 [--路徑 .]

**為什麼需要這個**
三評分者實測顯示：評分者的整體寬鬆度只解釋 0.1% 的分數變異，
而「題目 × 評分者」交互作用解釋 10.3%——也就是說，
**操作化（誰認為哪一題該嚴）是這套系統裡最大的可控變異源，是模型差異的 100 倍。**

因此操作化必須是一個能被取出、命名、雜湊、交換的物件，而不是散在工作區裡的檔案。
把 A 模型寫的評分細則餵給 B 模型，就能把「模型」與「操作化」分離做對照。

模組包內容：
    模組包_<名稱>/
    ├─ 設定.yaml        結構（向度、任務、量尺、欄位）
    ├─ 評分細則.md      操作化 ← 核心
    ├─ 概念索引.md      學科知識（若有）
    ├─ 模組.json        ID、SHA-256、作者、來源、相容性指紋
    └─ README.md        自動產生的說明
"""
from __future__ import annotations
import os, sys, json, shutil, hashlib, datetime, argparse
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import 設定, sha16, 框架版本  # noqa

模組檔 = ["設定.yaml", "評分細則.md", "概念索引.md"]


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 16), b""): h.update(c)
    return h.hexdigest()


def 相容性指紋(cfg):
    """兩個模組能不能互換，取決於結構對不對得上，而不是文字內容。"""
    return {
        "量尺類型": cfg.量尺.類型,
        "級分名": list(cfg.量尺.級分),
        "任務ids": [t["id"] for t in cfg.任務],
        "向度ids": [d["id"] for d in cfg.向度],
        "向度適用任務": {d["id"]: d.get("適用任務", ["整體"]) for d in cfg.向度},
        "標記欄ids": [m["id"] for m in cfg.標記欄],
    }


def 匯出(路徑, 名稱, 作者=None):
    cfg = 設定(路徑)
    dst = os.path.join(os.path.abspath(路徑), f"模組包_{名稱}")
    os.makedirs(dst, exist_ok=True)
    含 = {}
    for f in 模組檔:
        src = os.path.join(cfg.設定夾, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dst, f))
            含[f] = _sha(src)
    if "設定.yaml" not in 含:
        raise SystemExit("找不到 _設定/設定.yaml，無法匯出")
    if "評分細則.md" not in 含:
        print("  ⚠ 沒有 _設定/評分細則.md——這個模組包只有結構，沒有操作化，交換價值有限")

    fp = 相容性指紋(cfg)
    模組 = {
        "模組名稱": 名稱,
        "模組ID": f"{名稱}-{list(含.values())[0][:8] if 含 else '00000000'}",
        "框架版本": 框架版本,
        "匯出時間": datetime.datetime.now().isoformat(timespec="seconds"),
        "來源作業": cfg["作業"].get("名稱", ""),
        "作者": 作者 or "未記錄",
        "檔案雜湊": 含,
        "相容性指紋": fp,
        "說明": "把本資料夾複製到另一個工作區，用 交換.py --匯入 載入。"
                "相容性指紋不符時工具會擋下並說明差在哪。",
    }
    json.dump(模組, open(os.path.join(dst, "模組.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    rd = [f"# 評分模組：{名稱}", "",
          f"- **來源作業**：{模組['來源作業']}",
          f"- **作者**：{模組['作者']}",
          f"- **匯出時間**：{模組['匯出時間']}",
          f"- **模組 ID**：`{模組['模組ID']}`", "",
          "## 這個模組定義了什麼", "",
          f"- 量尺：{fp['量尺類型']}（{'、'.join(fp['級分名'])}）",
          f"- 任務：{'、'.join(fp['任務ids']) or '（單一）'}",
          f"- 向度：{'、'.join(fp['向度ids'])}", "",
          "## 怎麼用", "",
          "```bash",
          f"python3 評分框架/工具/交換.py --匯入 模組包_{名稱}",
          "```", "",
          "匯入後，AI 在階段 ③ 不需要重新跟你討論評分標準——它會直接使用這份操作化。",
          "這是控制變異的作法：**同一份操作化 × 不同模型**，或**同一個模型 × 不同操作化**，",
          "兩種比較都能做，而且事後可以用雜湊證明用的是哪一份。", "",
          "## 檔案", ""]
    for f, h in 含.items():
        rd.append(f"- `{f}`　SHA-256 `{h[:16]}…`")
    open(os.path.join(dst, "README.md"), "w", encoding="utf-8").write("\n".join(rd) + "\n")

    print(f"\n✓ 已匯出 → {os.path.basename(dst)}/")
    for f in 含: print(f"    {f}")
    print(f"  模組 ID：{模組['模組ID']}")
    print(f"  把整個資料夾複製到別的工作區，用 --匯入 載入即可。")
    return dst


def 匯入(路徑, 包, 強制=False):
    cfg = None
    設定夾 = os.path.join(os.path.abspath(路徑), "_設定")
    mj = os.path.join(包, "模組.json")
    if not os.path.exists(mj):
        raise SystemExit(f"{包} 不像是模組包（找不到 模組.json）")
    模組 = json.load(open(mj, encoding="utf-8"))

    # 若已有設定，先檢查相容性
    if os.path.exists(os.path.join(設定夾, "設定.yaml")):
        try:
            cfg = 設定(路徑)
        except SystemExit:
            cfg = None
    if cfg is not None:
        現 = 相容性指紋(cfg); 新 = 模組["相容性指紋"]
        差 = [(k, 現[k], 新[k]) for k in 現 if 現[k] != 新.get(k)]
        if 差:
            print("\n⚠ 相容性指紋不一致：")
            for k, a, b in 差:
                print(f"    {k}\n      目前：{a}\n      模組：{b}")
            if not 強制:
                print("\n  匯入會改變成績表的欄位結構，已評分的資料會對不上。")
                print("  若確定要換（例如你正要重評），加上 --強制。")
                print("  若只是想借用別人的判準文字，建議只複製 評分細則.md 的內容，")
                print("  由 AI 依你現有的結構改寫。")
                sys.exit(2)
            print("\n  --強制：繼續匯入。**已評分的資料需要重評。**")

    os.makedirs(設定夾, exist_ok=True)
    寫入 = []
    for f in 模組檔:
        src = os.path.join(包, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(設定夾, f)); 寫入.append(f)

    清單p = os.path.join(設定夾, "模組清單.json")
    清單 = json.load(open(清單p, encoding="utf-8")) if os.path.exists(清單p) else {"歷程": []}
    清單["目前模組"] = {k: 模組[k] for k in ("模組名稱", "模組ID", "作者", "來源作業", "匯出時間")}
    清單["歷程"].append({"動作": "匯入", "時間": datetime.datetime.now().isoformat(timespec="seconds"),
                         "模組ID": 模組["模組ID"], "檔案": 寫入})
    json.dump(清單, open(清單p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(f"\n✓ 已匯入模組 {模組['模組ID']}")
    for f in 寫入: print(f"    → _設定/{f}")
    print(f"  來源作業：{模組['來源作業']}　作者：{模組['作者']}")
    print(f"\n  ⚑ 給 AI：你現在**不需要**在階段 ③ 重新跟使用者討論評分標準。")
    print(f"    但你**必須**把 _設定/評分細則.md 完整讀過，並向使用者確認：")
    print(f"    「我載入了 {模組['模組名稱']} 這份判準，它是為《{模組['來源作業']}》寫的。")
    print(f"     請確認這次的作業題目與它相符。」")
    print(f"    使用者確認後才進入階段 ④。")


def 列出(路徑):
    根 = os.path.abspath(路徑)
    包 = [d for d in sorted(os.listdir(根))
          if d.startswith("模組包_") and os.path.isdir(os.path.join(根, d))]
    清單p = os.path.join(根, "_設定", "模組清單.json")
    print("\n── 工作區內的模組包 ──")
    if not 包: print("  （無）")
    for d in 包:
        try:
            m = json.load(open(os.path.join(根, d, "模組.json"), encoding="utf-8"))
            print(f"  {d}　ID={m['模組ID']}　作者={m['作者']}　來源={m['來源作業']}")
        except Exception:
            print(f"  {d}　（模組.json 讀取失敗）")
    print("\n── 目前套用的模組 ──")
    if os.path.exists(清單p):
        c = json.load(open(清單p, encoding="utf-8"))
        cur = c.get("目前模組")
        print(f"  {cur}" if cur else "  （本工作區的判準是自行撰寫的，非匯入）")
        print(f"  歷程 {len(c.get('歷程', []))} 筆")
    else:
        print("  （本工作區的判準是自行撰寫的，非匯入）")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--匯出"); ap.add_argument("--匯入"); ap.add_argument("--列出", action="store_true")
    ap.add_argument("--作者"); ap.add_argument("--強制", action="store_true")
    ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    if a.匯出: 匯出(a.路徑, a.匯出, a.作者)
    elif a.匯入: 匯入(a.路徑, a.匯入, a.強制)
    elif a.列出: 列出(a.路徑)
    else: ap.error("請指定 --匯出 / --匯入 / --列出")


if __name__ == "__main__":
    main()
