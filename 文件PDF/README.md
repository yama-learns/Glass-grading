# 文件 PDF

`.md` 是正本（GitHub 上可直接閱讀、也看得到差異）；本資料夾放的是轉好的 PDF 與 HTML，
方便列印或離線閱讀。內容與同名的 `.md` 完全一致。

| 檔案 | 對應正本 | 給誰看 |
|---|---|---|
| `README.pdf` | `../README.md` | **教師**：怎麼開始使用 |
| `教師指南.pdf` | `../評分框架/規範/教師指南.md` | **教師**：收到產出後怎麼判讀、怎麼查 AI |
| `稽核者手冊.pdf` | `../稽核/稽核者手冊.md` | **稽核者**：完整的失效模式庫與實測基準 |
| `設計筆記.pdf` | `../設計筆記.md` | 想了解「為什麼這樣設計」的人 |

## 重新產生

改了 `.md` 之後，跟 AI 說「**把文件重新轉成 PDF**」即可。

想自己跑的話：

```bash
python3 - <<'PY'
import sys; sys.path.insert(0, "評分框架/工具")
from lib.轉檔 import 產生文件
for src, 名 in [("README.md", "README"),
                ("評分框架/規範/教師指南.md", "教師指南"),
                ("稽核/稽核者手冊.md", "稽核者手冊"),
                ("設計筆記.md", "設計筆記")]:
    r = 產生文件(open(src, encoding="utf-8").read(), f"文件PDF/{名}", 名, 基準路徑=".")
    print(名, r.訊息.splitlines()[0])
PY
```

轉檔會依序嘗試 weasyprint → pandoc → wkhtmltopdf → 瀏覽器 headless，
全部失敗時只產出 HTML 並說明原因。
