#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""開始.py — 建立作業／開始一次評分執行

  python3 開始.py --建立作業 [--路徑 <作業資料夾>]      # 互動式，教師用
  python3 開始.py --代號 <評分者代號> [--路徑 …]        # 評分者用：記錄開始時間與輸入雜湊

時間由本工具捕捉，評分者自報的任何時間一律不採信。
"""
import os, sys, json, shutil, argparse, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib.核心 import 設定, 欄位規格, 共用輸入雜湊, 模組雜湊, 執行夾, 讀名冊, 框架版本  # noqa

範本 = os.path.join(os.path.dirname(HERE), "範本")


def 問(t, d=None, 必填=True):
    while True:
        v = input(f"  {t}{f'（預設 {d}）' if d is not None else ''}：").strip()
        if not v and d is not None: return d
        if v or not 必填: return v
        print("    ⚠ 必填")


def 問多(t):
    print(f"  {t}（一行一項，空行結束）：")
    out = []
    while True:
        v = input("    - ").strip()
        if not v: return out
        out.append(v)


def 建立作業(路徑):
    路徑 = os.path.abspath(路徑); 設定夾 = os.path.join(路徑, "_設定")
    os.makedirs(設定夾, exist_ok=True)
    out = os.path.join(設定夾, "設定.yaml")
    if os.path.exists(out) and input(f"  {out} 已存在，覆寫？(y/N)：").strip().lower() != "y":
        return print("  已取消")
    import yaml
    c = yaml.safe_load(open(os.path.join(範本, "設定.template.yaml"), encoding="utf-8"))

    print("\n── 作業 ──")
    c["課程"]["名稱"] = 問("課程名稱", c["課程"]["名稱"])
    c["課程"]["學期"] = 問("學期", c["課程"]["學期"])
    c["作業"]["代號"] = 問("作業代號（英數底線）", "HW01")
    c["作業"]["名稱"] = 問("作業名稱")
    c["作業"]["說明"] = 問("一句話說明要學生做什麼", 必填=False)

    print("\n── 名冊 ──")
    c["名冊"]["檔案"] = 問("名冊檔（相對於作業資料夾）", "../學生名單.xlsx")
    p = os.path.join(路徑, c["名冊"]["檔案"]); 欄 = []
    if os.path.exists(p):
        try:
            if p.lower().endswith((".xlsx", ".xlsm")):
                import openpyxl
                ws = openpyxl.load_workbook(p, data_only=True).active
                欄 = [str(x).strip() for x in next(ws.iter_rows(values_only=True)) if x]
            else:
                import csv as _c; 欄 = next(_c.reader(open(p, encoding="utf-8-sig")))
            print(f"    偵測到欄位：{欄}")
        except Exception as e:
            print(f"    ⚠ 讀取失敗 {e}")
    def 挑(n):
        cand = [x for x in 欄 if x.replace(" ", "") == n]
        if cand: print(f"    {n} → 「{cand[0]}」"); return cand[0]
        return 問(f"{n} 對應的欄名", n)
    c["名冊"]["欄位對應"] = {"學號": 挑("學號"), "姓名": 挑("姓名")}
    其他 = [x for x in 欄 if x not in c["名冊"]["欄位對應"].values()]
    c["名冊"]["額外攜出欄位"] = 其他 if (其他 and input(
        f"  把 {其他} 帶進成績 CSV？(Y/n)：").strip().lower() != "n") else []

    print("\n── 量尺 ──")
    print("    1 四級分＋分數(band_score)　2 只有級分(band_only)　3 給分(points)　4 通過制(binary)")
    t = 問("選擇", "1")
    if t == "2":
        c["量尺"] = {"類型": "band_only", "級分": 問多("級分名稱（由低到高，第一個為缺交）")
                     or ["缺交", "待改進", "尚可", "良好", "優秀"], "未繳哨符": "未繳"}
    elif t == "3":
        lo, hi = 問("最低分", "0"), 問("最高分", "100")
        c["量尺"] = {"類型": "points", "值域": [int(lo), int(hi)], "缺交值": 0, "未繳哨符": "未繳"}
    elif t == "4":
        c["量尺"] = {"類型": "binary", "值": {"通過": 1, "未通過": 0}, "缺交值": 0, "未繳哨符": "未繳"}

    print("\n── 任務（學生要交的、可獨立完成的部分。只有一項就寫一項）──")
    ts = []
    while True:
        i = 問(f"任務 {len(ts)+1} 的 id（空白結束）", 必填=False)
        if not i: break
        ts.append({"id": i, "名稱": 問("  完整名稱", i),
                   "繳交判準": "待填：寫到不同評分者看了會做出相同判定的程度"})
    c["任務"] = ts or c["任務"]

    print("\n── 向度（要評的能力面向）──")
    ds = []
    while True:
        i = 問(f"向度 {len(ds)+1} 的 id（空白結束）", 必填=False)
        if not i: break
        d = {"id": i, "名稱": 問("  顯示名稱", i)}
        print(f"    可選：{[t['id'] for t in c['任務']]} 或 整體")
        d["適用任務"] = 問多("  適用任務") or ["整體"]
        if input(f"  「{d['名稱']}」是條件向度嗎（只在某條件成立時才評）？(y/N)：").strip().lower() == "y":
            d["條件"] = 問("  條件描述")
            d["條件欄位"] = {"id": 問("  條件欄位 id", f"有{i}"),
                             "值域": 問多("  值域") or ["是", "否", "—"]}
        ds.append(d)
    c["向度"] = ds or c["向度"]

    print("\n── 提取 ──")
    c["提取"]["來源資料夾"] = 問("學生原始檔資料夾", "作業原件")
    fm = 問多("要處理的副檔名（空行＝用預設）")
    if fm: c["提取"]["支援格式"] = [x.lstrip(".").lower() for x in fm]

    c["框架版本"] = 框架版本
    with open(out, "w", encoding="utf-8") as f:
        yaml.safe_dump(c, f, allow_unicode=True, sort_keys=False, width=100)
    print(f"\n  ✓ {os.path.relpath(out)}")
    dst = os.path.join(設定夾, "評分細則.md")
    if not os.path.exists(dst):
        shutil.copy(os.path.join(範本, "評分細則.template.md"), dst)
        print(f"  ✓ {os.path.relpath(dst)}（範本，**請務必填寫**）")
    for d in [c["提取"]["來源資料夾"], "_執行"]:
        os.makedirs(os.path.join(路徑, d), exist_ok=True)
    cfg = 設定(路徑)
    spec = 欄位規格(cfg)
    json.dump(spec, open(os.path.join(設定夾, "欄位規格.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"  ✓ 欄位規格.json　共 {len(spec['欄名序'])} 欄：")
    for i, n in enumerate(spec["欄名序"], 1): print(f"      {i:2d}. {n}")
    print("\n  下一步（對照 AGENTS.md 的六階段）：")
    print("    階段 ③ 寫出 _設定/評分細則.md，並請使用者確認（這份決定評分品質的八成）")
    print(f"    階段 ④ 學生檔案放進 {c['提取']['來源資料夾']}/，執行 工具/準備.py")
    print("    階段 ⑤ 等使用者說「開始評分」後，執行 工具/開始.py --代號 <你的代號>")


def 開始執行(路徑, 代號):
    cfg = 設定(路徑)
    now = datetime.datetime.now()
    執行id = f"{now:%Y%m%d-%H%M}_{代號}"
    d = 執行夾(cfg, 執行id)
    os.makedirs(os.path.join(d, "程式"), exist_ok=True)
    os.makedirs(os.path.join(d, "中間資料"), exist_ok=True)
    宣 = {
        "執行ID": 執行id, "評分者代號": 代號, "框架版本": 框架版本,
        "開始時間": now.isoformat(timespec="seconds"),
        "開始時間說明": "由 開始.py 自動寫入。評分者自報的時間一律不採信。",
        "共用輸入雜湊": 共用輸入雜湊(cfg),
        "模組雜湊": 模組雜湊(cfg),
        "應評人數": len(讀名冊(cfg)),
        "執行環境": {"python": sys.version.split()[0], "平台": sys.platform},
    }
    json.dump(宣, open(os.path.join(d, "執行宣告.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    產 = cfg.產出夾(代號)
    for s in ["評分資料", "評語", "評分程式"]:
        os.makedirs(os.path.join(產, s), exist_ok=True)
    print(f"✓ 執行 ID：{執行id}")
    print(f"  開始時間 {now:%Y-%m-%d %H:%M:%S}（已記錄，你不需要也不應該自己填時間）")
    print(f"  共用輸入 {len(宣['共用輸入雜湊'])} 個檔案已計算雜湊")
    mh = {k: v for k, v in 宣["模組雜湊"].items() if not k.startswith("_")}
    print(f"  評分模組：" + "、".join(f"{k}={v[:8]}" for k, v in mh.items()))
    if 宣["模組雜湊"].get("_來源"):
        print(f"    （本次判準匯入自模組 {宣['模組雜湊']['_來源'].get('模組ID')}）")
    print(f"  應評 {宣['應評人數']} 人")
    print(f"  一次性腳本請放：{os.path.relpath(os.path.join(d,'程式'))}")
    print(f"\n  接下來：讀 _設定/評分細則.md，**逐位讀完全文再評**，一次只讀一份。")
    print(f"  分數寫入 {os.path.relpath(os.path.join(產,'評分資料'))}/*.json（可分批，每批 ≤10 份）")
    print(f"\n  ⚑ 評完約 10 份後請跑一次：")
    print(f"     python3 評分框架/工具/進度.py --代號 {代號}")
    print(f"     它會告訴你目前的每份秒數、評語重複率、引文可溯率。不會擋你，但要轉達給使用者。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--建立作業", action="store_true")
    ap.add_argument("--代號"); ap.add_argument("--路徑", default=".")
    a = ap.parse_args()
    if a.建立作業: 建立作業(a.路徑)
    elif a.代號: 開始執行(a.路徑, a.代號)
    else: ap.error("請指定 --建立作業 或 --代號 <評分者代號>")
