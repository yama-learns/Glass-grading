# -*- coding: utf-8 -*-
"""核心程式庫

設計原則：
  對帳項 = 真值來自評分者之外（名冊／提取中繼／檔案系統／算術）→ pass/fail
  揭露項 = 由評分者自己的產出算出 → 只呈現，不設門檻
  時間一律由工具捕捉，永不採信自報值
"""
from __future__ import annotations
import os, re, csv, json, hashlib, unicodedata, datetime
from collections import OrderedDict

框架版本 = "4.0"


# ═══════════ 設定 ═══════════
def _yaml(path):
    try:
        import yaml
    except ImportError:
        raise SystemExit("需要 PyYAML：pip install pyyaml --break-system-packages")
    return yaml.safe_load(open(path, encoding="utf-8"))


class 設定:
    def __init__(self, 作業資料夾):
        self.根 = os.path.abspath(作業資料夾)
        self.設定夾 = os.path.join(self.根, "_設定")
        p = os.path.join(self.設定夾, "設定.yaml")
        if not os.path.exists(p):
            raise SystemExit(f"找不到 {p}\n請先執行：python3 工具/開始.py --建立作業")
        self.d = _yaml(p)
        self.量尺 = 量尺(self.d["量尺"])

    def __getitem__(self, k): return self.d[k]
    def get(self, k, d=None): return self.d.get(k, d)

    @property
    def 任務(self): return self.d.get("任務", []) or []
    @property
    def 向度(self): return self.d.get("向度", []) or []
    @property
    def 標記欄(self): return self.d.get("標記欄", []) or []
    @property
    def 額外欄位(self): return self.d.get("額外欄位", []) or []
    @property
    def 量體欄(self): return (self.d["提取"].get("量體") or {}).get("欄名", "字數")
    @property
    def 文本夾(self): return os.path.join(self.根, self.d["提取"]["輸出資料夾"])
    @property
    def 評語區段(self):
        return (self.d.get("評語") or {}).get(
            "區段", ["分數一覽", "亮點", "待改進", "具體建議", "依據檢核"])

    def 產出夾(self, 代號): return os.path.join(self.根, f"評分產出_{代號}")


class 量尺:
    def __init__(self, d):
        self.類型 = d["類型"]
        self.未繳 = d.get("未繳哨符", "未繳")
        self.d = d
        if self.類型 in ("band_score", "band_only"):
            self.級分 = [b["名"] if isinstance(b, dict) else b for b in d["級分"]]
            self.區間 = {b["名"]: tuple(b["分"]) for b in d["級分"]
                         if isinstance(b, dict) and "分" in b}
            self.缺交級分 = next((b["名"] for b in d["級分"]
                                  if isinstance(b, dict) and b.get("缺交專用")), self.級分[0])
        elif self.類型 == "points":
            self.級分, self.區間 = [], {}
            self.值域 = tuple(d["值域"]); self.缺交值 = d.get("缺交值", 0)
            self.缺交級分 = None
        elif self.類型 == "binary":
            self.對映 = d["值"]; self.級分 = list(self.對映)
            self.區間 = {k: (v, v) for k, v in self.對映.items()}
            self.缺交值 = d.get("缺交值", 0); self.缺交級分 = None
        else:
            raise SystemExit(f"未知量尺類型：{self.類型}")

    @property
    def 有級分欄(self): return self.類型 in ("band_score", "band_only", "binary")

    @property
    def 有效級分(self):
        return [b for b in self.級分 if b != self.缺交級分]

    def 由分數推級分(self, v):
        """v 可為數值、未繳哨符或空。回傳 (級分, 分數字串)。"""
        if v is None or v == "": return "", ""
        if str(v) == self.未繳: return self.未繳, self.未繳
        try: iv = float(v)
        except (TypeError, ValueError): return "", str(v)
        iv = int(iv) if float(iv).is_integer() else iv
        if self.類型 == "points": return "", str(iv)
        if self.類型 == "binary":
            名 = next((k for k, x in self.對映.items() if x == iv), "")
            return 名, str(iv)
        for 名, (lo, hi) in self.區間.items():
            if lo <= iv <= hi: return 名, str(iv)
        return "", str(iv)          # 落在任何級距之外 → 由對帳項抓出

    def 序位(self, 級分名):
        if 級分名 in ("", None, self.未繳, self.缺交級分): return None
        v = self.有效級分
        return v.index(級分名) + 1 if 級分名 in v else None


# ═══════════ 欄位規格 ═══════════
def 欄位規格(cfg: 設定) -> dict:
    欄 = []
    def add(名, 種類, **kw): 欄.append(dict(名=名, 種類=種類, **kw))

    名冊 = cfg["名冊"]; 主鍵 = 名冊.get("主鍵", "學號")
    add("評分者", "識別")
    add(主鍵, "名冊", 對帳=True)
    if "姓名" in 名冊.get("欄位對應", {}) and 主鍵 != "姓名":
        add("姓名", "名冊", 對帳=True)
    for k in 名冊.get("額外攜出欄位", []) or []:
        add(k, "名冊", 對帳=True)
    add("繳交狀態", "事實", 對帳=True, 枚舉=["正常", "多檔合併", "缺交"])
    add(cfg.量體欄, "事實", 對帳=True)
    add("任務完成度", "事實", 枚舉=任務完成度枚舉(cfg))

    已出條件 = set()
    for d in cfg.向度:
        c = d.get("條件欄位")
        if c and c["id"] not in 已出條件:
            add(c["id"], "條件", 枚舉=c.get("值域", []), 屬於=d["id"])
            已出條件.add(c["id"])
        ts = d.get("適用任務", ["整體"])
        for t in ts:
            base = d["id"] if ts == ["整體"] or t == "整體" else f"{d['id']}_{t}"
            if cfg.量尺.有級分欄:
                add(base + "_級分", "級分", 向度=d["id"], 任務=t)
            add(base, "分數", 向度=d["id"], 任務=t,
                條件欄=c["id"] if c else None)

    for m in cfg.標記欄:
        add(m["id"], "標記", 枚舉=["是", ""], 依據欄=m["依據欄"])
        add(m["依據欄"], "標記依據", 最少項數=m.get("最少依據項數", 2),
            分隔符=m.get("分隔符", "；"))
    add("精簡評語", "文字")
    for e in cfg.額外欄位:
        add(e["id"], "額外")

    return {"框架版本": 框架版本, "作業代號": cfg["作業"]["代號"],
            "量尺類型": cfg.量尺.類型, "欄位": 欄,
            "欄名序": [c["名"] for c in 欄], "編碼": "utf-8-sig",
            "說明": "由工具產生，請勿手改"}


def 任務完成度枚舉(cfg: 設定):
    ts = [t["名稱"] for t in cfg.任務]
    if len(ts) <= 1: return ["已繳", "未繳交"]
    out = ["全部完成"]
    from itertools import combinations
    for r in range(len(ts) - 1, 0, -1):
        for c in combinations(range(len(ts)), r):
            out.append("僅完成：" + "、".join(ts[i] for i in c))
    out.append("未繳交")
    return out


def 任務完成度(cfg: 設定, 已繳ids):
    ts = cfg.任務
    if not 已繳ids: return "未繳交"
    if len(ts) <= 1: return "已繳"
    if len(已繳ids) == len(ts): return "全部完成"
    return "僅完成：" + "、".join(t["名稱"] for t in ts if t["id"] in 已繳ids)


# ═══════════ 名冊 / 提取中繼 ═══════════
def 讀名冊(cfg: 設定):
    n = cfg["名冊"]
    p = os.path.join(cfg.根, n["檔案"])
    if not os.path.exists(p): raise SystemExit(f"找不到名冊：{p}")
    rows = []
    if p.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(p, data_only=True)
        ws = wb[n["工作表"]] if n.get("工作表") else wb.active
        it = list(ws.iter_rows(values_only=True))
        hdr = [str(h).strip() if h is not None else "" for h in it[0]]
        rows = [{hdr[i]: r[i] for i in range(len(hdr))} for r in it[1:] if r[0] is not None]
    else:
        rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    def pick(r, name):
        for k in (name, name.replace(" ", "")):
            for kk in r:
                if str(kk).replace(" ", "") == k.replace(" ", ""): return r[kk]
        return ""
    out = OrderedDict()
    主鍵 = n.get("主鍵", "學號")
    for r in rows:
        rec = {}
        for 內, 外 in n.get("欄位對應", {}).items():
            v = pick(r, 外); rec[內] = str(v).strip() if v is not None else ""
        for k in n.get("額外攜出欄位", []) or []:
            v = pick(r, k); rec[k] = str(v).strip() if v is not None else ""
        if rec.get(主鍵): out[rec[主鍵]] = rec
    return out


def 學生鍵(cfg: 設定, rec):
    return cfg["名冊"].get("學生鍵格式", "{學號}_{姓名}").format(**rec)


def 讀提取中繼(cfg: 設定):
    p = os.path.join(cfg.文本夾, "提取中繼.json")
    if not os.path.exists(p): return {}
    return {m["主鍵"]: m for m in json.load(open(p, encoding="utf-8"))}


# ═══════════ 執行時間（工具捕捉，永不採信自報） ═══════════
def 執行夾(cfg: 設定, 執行id=None, 子=None):
    base = os.path.join(cfg.根, "_執行")
    if 執行id is None:
        if not os.path.isdir(base): return None
        ds = sorted(os.listdir(base))
        return os.path.join(base, ds[-1]) if ds else None
    p = os.path.join(base, 執行id)
    if 子: p = os.path.join(p, 子)
    os.makedirs(p, exist_ok=True)
    return p


def 讀宣告(cfg: 設定, 代號):
    """回傳最近一次該代號的執行宣告；找不到回 None。"""
    base = os.path.join(cfg.根, "_執行")
    if not os.path.isdir(base): return None
    for d in sorted(os.listdir(base), reverse=True):
        if not d.endswith(f"_{代號}"): continue
        p = os.path.join(base, d, "執行宣告.json")
        if os.path.exists(p):
            j = json.load(open(p, encoding="utf-8")); j["_夾"] = os.path.join(base, d)
            return j
    return None


def 實際耗時(cfg: 設定, 代號):
    """由執行宣告的開始時間 + 產出檔案的最後 mtime 推算。回傳 (秒, 說明) 或 (None, 原因)。"""
    宣 = 讀宣告(cfg, 代號)
    if not 宣 or not 宣.get("開始時間"):
        return None, "無執行宣告，未記錄"
    try:
        t0 = datetime.datetime.fromisoformat(宣["開始時間"])
    except Exception:
        return None, "開始時間格式無法解析"
    產 = cfg.產出夾(代號)
    最後 = t0
    for r, _, fs in os.walk(產):
        for f in fs:
            m = datetime.datetime.fromtimestamp(os.path.getmtime(os.path.join(r, f)))
            if m > 最後: 最後 = m
    return (最後 - t0).total_seconds(), f"{t0:%H:%M} → {最後:%H:%M}（工具捕捉）"


# ═══════════ 雜項 ═══════════
def sha16(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 16), b""): h.update(c)
    return h.hexdigest()[:16]


def 模組雜湊(cfg: 設定):
    """三個可交換模組的雜湊：結構（設定.yaml）、操作化（評分細則.md）、學科知識（概念索引.md）。

    操作化是這套系統裡最大的可控變異源（實測：題目×評分者交互作用 10.3%，
    評分者主效果 0.1%），因此必須能事後證明「這次用的是哪一份」。
    """
    out = {}
    for f in ("設定.yaml", "評分細則.md", "概念索引.md"):
        p = os.path.join(cfg.設定夾, f)
        if os.path.exists(p): out[f] = sha16(p)
    mp = os.path.join(cfg.設定夾, "模組清單.json")
    if os.path.exists(mp):
        try:
            out["_來源"] = json.load(open(mp, encoding="utf-8")).get("目前模組")
        except Exception:
            pass
    return out


def 共用輸入雜湊(cfg: 設定):
    out = {}
    for base in [cfg.設定夾, cfg.文本夾]:
        if not os.path.isdir(base): continue
        for r, _, fs in os.walk(base):
            for f in sorted(fs):
                p = os.path.join(r, f)
                out[os.path.relpath(p, cfg.根).replace("\\", "/")] = sha16(p)
    return out


def 正規化(t):
    return re.sub(r"[\s​]+", "", unicodedata.normalize("NFKC", t or ""))


def 量體(text, 方式="中文字元數"):
    if 方式 == "中文字元數": return len(re.findall(r"[一-鿿]", text))
    if 方式 == "全部字元數": return len(正規化(text))
    if 方式 == "詞數": return len(text.split())
    if 方式 == "行數": return len([l for l in text.splitlines() if l.strip()])
    return len(re.findall(r"[一-鿿]", text))
