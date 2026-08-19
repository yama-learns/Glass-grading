# -*- coding: utf-8 -*-
"""轉檔.py — Markdown → HTML → PDF，多後端自動偵測

設計原則
--------
1. **PDF 產不出來不是失敗。** md 與 html 才是正本。
2. **但絕不靜默失敗。** 失敗時回傳一段可以直接轉達給使用者的訊息，
   說明試過什麼、為什麼失敗、他可以怎麼做。
3. 後端依序嘗試，第一個成功就停：
   weasyprint → pandoc → wkhtmltopdf → 瀏覽器 headless → （放棄，留 HTML）

呼叫方式
--------
    from lib.轉檔 import 產生文件
    結果 = 產生文件(md文字, 輸出路徑不含副檔名, 標題="總覽報告", 基準路徑=產出夾)
    print(結果.訊息)          # 一定要印出來，讓 AI 能轉達
    結果.pdf                  # 成功時為路徑，失敗時為 None
    結果.html                 # 一定有
"""
from __future__ import annotations
import os, re, sys, base64, shutil, subprocess, tempfile
from dataclasses import dataclass, field

# ── 樣式 ──────────────────────────────────────────────────────────
CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm;
  @bottom-center { content: counter(page) " / " counter(pages);
    font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif;
    font-size: 8pt; color: #999; } }
* { box-sizing: border-box; }
body { font-family: "Noto Serif CJK TC","Songti TC","PMingLiU",serif;
       font-size: 10pt; line-height: 1.75; color: #1c1c1c;
       max-width: 940px; margin: 0 auto; padding: 12px; }
h1 { font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif;
     font-size: 19pt; color: #8f3a18; border-bottom: 2.5px solid #c0562e;
     padding-bottom: 8px; margin: 0 0 20px; line-height: 1.4; }
h2 { font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif;
     font-size: 13pt; color: #8f3a18; margin: 26px 0 10px; padding-left: 9px;
     border-left: 4px solid #c0562e; page-break-after: avoid; }
h3 { font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif;
     font-size: 11pt; color: #333; margin: 18px 0 7px; page-break-after: avoid; }
p { margin: 7px 0; text-align: justify; }
strong { color: #8f3a18; }
table { width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 9pt;
        page-break-inside: avoid;
        font-family: "Noto Sans CJK TC","Microsoft JhengHei",sans-serif; }
th { background: #f3ece7; color: #6b2c11; font-weight: 600; padding: 6px 7px;
     border-bottom: 1.6px solid #c0562e; text-align: left; }
td { padding: 5px 7px; border-bottom: .6px solid #e4e4e4; }
tbody tr:nth-child(even) { background: #fafafa; }
img { max-width: 100%; display: block; margin: 14px auto; page-break-inside: avoid; }
ul, ol { margin: 7px 0 7px 20px; padding: 0; }
li { margin: 4px 0; }
code, pre { font-family: "Noto Sans Mono CJK TC",Consolas,monospace; font-size: 8.5pt; }
pre { background: #f6f4f2; border-left: 3px solid #d8cfc8; padding: 9px 12px;
      border-radius: 3px; page-break-inside: avoid; line-height: 1.5; }
code { background: #f2efec; padding: 1px 4px; border-radius: 2px; }
pre code { background: none; padding: 0; }
blockquote { border-left: 3px solid #d8cfc8; margin: 10px 0; padding: 2px 14px; color: #555; }
hr { border: none; border-top: .8px solid #ddd; margin: 22px 0; }
.todo { background: #fff8e1; border-left: 4px solid #e0a458; padding: 8px 12px;
        margin: 10px 0; color: #7a5a1a; }
"""


@dataclass
class 轉檔結果:
    html: str
    pdf: str | None = None
    後端: str | None = None
    嘗試: list = field(default_factory=list)
    訊息: str = ""

    @property
    def 成功(self): return self.pdf is not None


# ── Markdown → HTML ───────────────────────────────────────────────
def _內嵌圖片(md, 基準路徑):
    def rep(m):
        alt, p = m.group(1), m.group(2)
        if p.startswith(("http://", "https://", "data:")):
            return m.group(0)
        fp = p if os.path.isabs(p) else os.path.join(基準路徑 or ".", p)
        if not os.path.exists(fp):
            return m.group(0)
        ext = os.path.splitext(fp)[1].lstrip(".").lower() or "png"
        b = base64.b64encode(open(fp, "rb").read()).decode()
        return f"![{alt}](data:image/{ext};base64,{b})"
    return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", rep, md)


def _極簡markdown(md):
    """沒有 markdown 套件時的退路：只處理標題、表格、清單、粗體、程式碼。"""
    out, in_tbl, in_pre = [], False, False
    for line in md.split("\n"):
        if line.startswith("```"):
            out.append("</pre>" if in_pre else "<pre>"); in_pre = not in_pre; continue
        if in_pre:
            out.append(line.replace("&", "&amp;").replace("<", "&lt;")); continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells) and in_tbl:
                continue
            if not in_tbl:
                out.append("<table><tr>" + "".join(f"<th>{c}</th>" for c in cells) + "</tr>")
                in_tbl = True
            else:
                out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            continue
        if in_tbl:
            out.append("</table>"); in_tbl = False
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            n = len(m.group(1)); out.append(f"<h{n}>{m.group(2)}</h{n}>"); continue
        if re.match(r"^\s*[-*]\s+", line):
            out.append("<li>" + re.sub(r"^\s*[-*]\s+", "", line) + "</li>"); continue
        if not line.strip():
            out.append(""); continue
        out.append(f"<p>{line}</p>")
    if in_tbl: out.append("</table>")
    h = "\n".join(out)
    h = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", h)
    h = re.sub(r"`([^`]+)`", r"<code>\1</code>", h)
    return h


def md轉html(md, 標題="報告", 基準路徑=None):
    md = _內嵌圖片(md, 基準路徑)
    try:
        import markdown
        body = markdown.markdown(md, extensions=["tables", "fenced_code", "attr_list"])
    except ImportError:
        body = _極簡markdown(md)
    return (f"<!DOCTYPE html><html lang='zh-Hant'><head><meta charset='utf-8'>"
            f"<title>{標題}</title><style>{CSS}</style></head><body>{body}</body></html>")


# ── PDF 後端 ──────────────────────────────────────────────────────
def _後端_weasyprint(html, pdf, 基準路徑):
    from weasyprint import HTML
    HTML(string=html, base_url=基準路徑 or os.getcwd()).write_pdf(pdf)
    return True


def _which(*names):
    for n in names:
        p = shutil.which(n)
        if p: return p
    return None


def _後端_pandoc(html, pdf, 基準路徑):
    exe = _which("pandoc")
    if not exe: raise FileNotFoundError("pandoc 不在 PATH")
    engine = _which("wkhtmltopdf", "weasyprint", "tectonic", "xelatex")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(html); tmp = f.name
    cmd = [exe, tmp, "-o", pdf]
    if engine and "wkhtmltopdf" in engine: cmd += ["--pdf-engine=wkhtmltopdf"]
    elif engine and "xelatex" in engine: cmd += ["--pdf-engine=xelatex", "-V", "CJKmainfont=Noto Serif CJK TC"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    finally:
        os.unlink(tmp)
    return os.path.exists(pdf)


def _後端_wkhtmltopdf(html, pdf, 基準路徑):
    exe = _which("wkhtmltopdf")
    if not exe: raise FileNotFoundError("wkhtmltopdf 不在 PATH")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(html); tmp = f.name
    try:
        subprocess.run([exe, "--enable-local-file-access", "-q", tmp, pdf],
                       check=True, capture_output=True, timeout=300)
    finally:
        os.unlink(tmp)
    return os.path.exists(pdf)


def _後端_瀏覽器(html, pdf, 基準路徑):
    exe = _which("chrome", "google-chrome", "chromium", "chromium-browser",
                 "msedge", "microsoft-edge")
    if not exe and sys.platform == "darwin":
        for c in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]:
            if os.path.exists(c): exe = c; break
    if not exe and sys.platform.startswith("win"):
        for c in [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                  r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]:
            if os.path.exists(c): exe = c; break
    if not exe: raise FileNotFoundError("找不到 Chrome／Edge")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(html); tmp = f.name
    try:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        f"--print-to-pdf={pdf}", "--no-pdf-header-footer",
                        "file://" + os.path.abspath(tmp)],
                       check=True, capture_output=True, timeout=300)
    finally:
        os.unlink(tmp)
    return os.path.exists(pdf)


後端清單 = [
    ("weasyprint", _後端_weasyprint,
     "pip install weasyprint（Windows 另需 GTK runtime，見 README FAQ）"),
    ("pandoc", _後端_pandoc, "https://pandoc.org/installing.html"),
    ("wkhtmltopdf", _後端_wkhtmltopdf, "https://wkhtmltopdf.org/downloads.html"),
    ("瀏覽器 headless", _後端_瀏覽器, "安裝 Chrome 或 Edge 即可（多數電腦已有）"),
]


# ── 主要入口 ──────────────────────────────────────────────────────
def 產生文件(md, 輸出前綴, 標題="報告", 基準路徑=None, 只要html=False):
    """輸出前綴不含副檔名。一定產出 .html，盡力產出 .pdf。"""
    基準路徑 = 基準路徑 or os.path.dirname(os.path.abspath(輸出前綴))
    html = md轉html(md, 標題, 基準路徑)
    hp = 輸出前綴 + ".html"
    os.makedirs(os.path.dirname(os.path.abspath(hp)), exist_ok=True)
    open(hp, "w", encoding="utf-8").write(html)
    r = 轉檔結果(html=hp)
    if 只要html:
        r.訊息 = f"✓ 已產出 {os.path.basename(hp)}（未要求 PDF）"
        return r

    pdf = 輸出前綴 + ".pdf"
    for 名, fn, 安裝 in 後端清單:
        try:
            if fn(html, pdf, 基準路徑) and os.path.exists(pdf) and os.path.getsize(pdf) > 800:
                r.pdf, r.後端 = pdf, 名
                r.嘗試.append((名, "成功"))
                r.訊息 = f"✓ PDF 已產出（後端：{名}）→ {os.path.basename(pdf)}"
                return r
            r.嘗試.append((名, "產出的檔案異常"))
        except Exception as e:
            r.嘗試.append((名, f"{type(e).__name__}: {str(e)[:90]}"))

    試過 = "、".join(n for n, _ in r.嘗試)
    r.訊息 = (
        f"✗ PDF 轉檔失敗（已依序嘗試：{試過}）\n"
        f"  已產出 {os.path.basename(hp)}，內容與 md 完全一致。\n"
        f"  ⚑ 給 AI：這不是失敗，md 與 html 才是正本。但你**必須**把下面兩行轉達給使用者，不得略過。\n"
        f"  → 現在就能看：用瀏覽器開啟 {os.path.basename(hp)}，"
        f"按 Ctrl+P（Mac 為 ⌘P）→ 目的地選「另存為 PDF」。\n"
        f"  → 想修好自動轉檔：{後端清單[0][2]}\n"
        f"  詳細錯誤：\n" + "\n".join(f"      {n}：{msg}" for n, msg in r.嘗試)
    )
    return r


def 診斷():
    """回傳目前環境可用的後端清單。給 AI 在階段 ④ 呼叫，先知道能不能轉 PDF。"""
    可用 = []
    for 名, fn, 安裝 in 後端清單:
        try:
            if 名 == "weasyprint":
                import weasyprint  # noqa
                可用.append(名)
            elif 名 == "pandoc" and _which("pandoc"): 可用.append(名)
            elif 名 == "wkhtmltopdf" and _which("wkhtmltopdf"): 可用.append(名)
            elif 名 == "瀏覽器 headless":
                if _which("chrome", "google-chrome", "chromium", "chromium-browser",
                          "msedge", "microsoft-edge") or sys.platform in ("darwin", "win32"):
                    可用.append(名 + "（推測可用）")
        except Exception:
            pass
    return 可用


if __name__ == "__main__":
    print("可用的 PDF 後端：", 診斷() or "（無，將只產出 HTML）")
    r = 產生文件("# 測試\n\n這是 **測試**。\n\n| A | B |\n|---|---|\n| 1 | 2 |\n",
                 os.path.join(tempfile.gettempdir(), "轉檔測試"), "測試")
    print(r.訊息)
