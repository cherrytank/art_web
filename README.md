# 沈東榮油畫藝術家網站

依照 `網站模板風格架構ppt.pptx` 製作的純靜態響應式網站。網站不使用資料庫或後端；文章與作品由 JSON 管理，再由 Python 產生固定格式的 HTML，由 GitHub Actions 建置並發布至 Cloudflare Pages。

## 最簡單的操作方式：內容管理視窗

管理器的作品／展覽／藝評文章／出版品「編輯內容」可修改細部或附加圖片：一次複選新增、點選圖片所在行後移除或上下移動，最後按「儲存變更」。作品圖庫包含主圖與細部圖；文章、出版品附圖顯示於正文後。正文下方「插入圖片…」可在游標處插入多張圖片，格式是 `![圖說](圖片路徑)`；儲存時會匯入本機圖片並轉成網站檔名。

可新增的作品、展覽、文章、出版品均可在編輯畫面按「刪除此項目…」。刪除不建立備份，並同步移除展覽中的作品引用或展覽列表記錄，原始圖片保留。大事記可按「刪除年份…」，並按儲存才會生效，刪除年份也不建立備份；單件事件直接刪除該行。一般內容編輯仍保留原本的儲存備份流程。線上內容必須重新發布才會移除；已有 Git 提交的資料可從 Git 歷史還原。

「展覽 → 指定當期展覽」可以選「目前無檔期」；前台會顯示目前無檔期，當期展覽選單回到展覽資訊頁。作品排序固定為創作年份由新到舊，同年編號由大到小，無編號排在同年最後。

網站每次建置會產生整站版本標記與 `site-version.json`。頁面每分鐘及返回分頁時檢查版本，發現新版就保留網址參數與段落位置，使用新網址重新載入一次。圖片仍保留快取；離線或版本檢查失敗不會阻擋瀏覽。為避免部署過渡期反覆刷新，同頁半小時內最多自動更新一次，網址已帶 `__sitev` 時不再自動重載。

這個機制要在新 HTML 首次載入後才生效，不能立即清除訪客先前保留的舊 HTML。部署仍須等待 GitHub Actions 成功；它也不能取代選單功能本身的測試。

### 直接開啟 Windows EXE

雙擊 `release/SiteContentManager.exe` 即可使用，不必安裝 Python。請保留網站的 `content`、`templates`、`static` 等資料夾；EXE 是編輯器，不是整個網站的備份。EXE 放在專案根目錄或 `release` 資料夾內會自動找到資料；放在其他位置則會請你選擇網站資料夾。視窗標題會顯示正在編輯的路徑。

左側「出版品 → 編輯內容」可修改書名、年份、摘要、正文與封面；「＋新增出版品」預設就是出版品分類。修改書名且未另改標題換行時，會自動清除舊的手動換行標題，避免詳細頁仍顯示舊書名。網站上的出版品分類及既有網址不變。

一般儲存僅更新本機檔案；「預覽與維護 → 提交並發布到 GitHub」才會在確認後提交、推送。目前為未簽章的 Windows x64 程式，Windows 可能提示來源未知，請先確認檔案來源。`release/` 已排除 Git，避免將建置檔送到 GitHub。三台電腦都必須換成新版 EXE，單純拉取程式碼不會更新舊 EXE。

程式碼修改後需重新打包 EXE；只修改網站文案或圖片則不用。先關閉舊的內容管理器，在專案資料夾開啟 PowerShell 或命令提示字元，執行一個指令：

```powershell
python tools/build_exe.py
```

也可以直接在管理器「預覽與維護 → 打包 EXE → 執行」。程式會在背景打包，進度及錯誤可從右上方「查看 Log」查看，另有 `.codex-work/logs/build-exe.log`。電腦需有 Python 3.10 以上版本及 Tk，首次安裝打包套件需要網路。完成後固定覆蓋 `release/SiteContentManager.exe`，不建立版本資料夾。若舊 EXE 正在使用，請在打包完成後 10 分鐘內關閉管理器，系統會自動替換；結果記錄於 `.codex-work/logs/replace-exe.log`。新檔在替換前暫存於 `.codex-work/package-output/`。不會自動上傳或發布網站。

程式會自動建立專用 Python 環境、檢查 Tk 視窗元件、安裝打包套件，再產生 `release/SiteContentManager.exe`，不需要啟用虛擬環境或使用 BAT。首次安裝需要網路。若電腦使用 `py` 啟動 Python，指令開頭改成 `py` 即可。

如果終端機不在專案資料夾，也可以使用完整路徑（其他電腦請換成自己的位置）：

```powershell
python "F:\program\web\tools\build_exe.py"
```

打包過程會即時顯示進度，完整紀錄存於 `.codex-work/logs/build-exe.log`（每次打包覆寫）。失敗時請提供這份 Log；出現「打包完成」才表示新版 EXE 已產生。如果 Python 本身無法執行，尚未進入打包程式，請提供終端機的錯誤文字。若顯示找不到 `tools/build_exe.py`，請使用上面的完整路徑；若顯示 EXE 被占用，請先關閉舊管理器再打包。

### 使用 Python 開啟

第一次使用先安裝圖片處理套件：

```powershell
python -m pip install -r requirements.txt
```

之後直接用 Python 開啟管理介面：

```powershell
python tools/content_manager.py
```

管理介面改為左側頁面導覽：**首頁、關於、大事記、作品、展覽、油畫教學、文章／出版品、聯絡我們**，另有 **預覽與維護**。先選頁面，再從上方選「編輯內容」「頁面封面／圖片」或新增工作；不需要在多層頁籤間切換。常用功能如下：

底部固定顯示「儲存變更」與「預覽已儲存內容」，不必捲到底部。切換左側頁面或上方工作會保留草稿；同一編輯表單內切換項目，仍會先確認是否捨棄修改。關閉時若有草稿會提醒。草稿只保留在本次開啟的視窗，請儲存後再關閉。

- **新增作品**：填寫作品編號、名稱、年份、媒材與尺寸；主圖及多張局部圖都可用按鈕選擇，作品說明可稍後再補。
- **新增展覽**：填寫展覽名稱、展期與地點，選擇主視覺、海報、展場照片，並勾選網站既有作品。「指定當期展覽」是展覽頁上方的獨立工作，不必進入新增表單。
- **新增文章**：填寫標題、分類、摘要與正文；段落之間空一行即可。「標題顯示換行」欄位可用 Enter 指定詳細頁標題的換行位置，留白則自動換行。
- **各頁 → 編輯內容**：修改該頁簡介或選擇該頁既有作品、文章、展覽。可增刪、重排正文段落，展覽名稱／年份／地點也會同步更新列表。儲存時先備份至 `.codex-work/content-backups/`，再重建網站。
- **頁面封面／圖片**：只管理該頁封面、Logo 或簽名等頁面圖片。單筆作品／文章／展覽的主圖已整合到「編輯內容」表單，和文字一起儲存，不必到另一個清單重選內容。
- **網站維護**：重新最佳化全部圖片、產生網站、開啟本機預覽，或打開資料夾。

按下「儲存變更」後，程式會自動複製原圖、產生手機與桌面圖片、建立固定格式資料，並更新列表與詳細頁。完成訊息顯示在底部狀態列，不再每次跳出預覽詢問。使用者不需要接觸 HTML。

### 查看 Debug Log

管理器右上角「查看 Log」可隨時開啟，背景工作執行中也能使用。視窗每秒更新，提供重新整理、複製顯示內容、開啟紀錄檔與資料夾；往上捲動閱讀時不會強制跳回最底部。

紀錄包含台灣時間、操作開始／完成／失敗、進度、耗時、Git 操作與結束碼，以及介面或背景工作失敗的完整 traceback。主要位置為 `.codex-work/logs/manager.log`；專案無法寫入時改存 `%LOCALAPPDATA%/ShenSiteManager/logs/manager.log`。每份最大約 2 MB，保留 3 份舊檔。檢視器顯示最新約 200 KB，舊紀錄請開啟資料夾查看。

常見 URL 帳密、Authorization 與 GitHub 權杖會遮罩，但紀錄仍可能包含路徑、檔名或錯誤內容，分享前請檢查。Log 不會自動上傳或提交 Git。程式無法啟動時，仍可查看 `%LOCALAPPDATA%/ShenSiteManager/startup-error.log`。

### 背景工作與預覽

圖片匯入、建置及開啟預覽採背景工作，視窗下方會顯示進度。工作期間暫停儲存與切換功能，防止重複操作；完成或失敗後會恢復。首次處理新圖片仍可能需要幾分鐘，但視窗會持續回應。預覽會重新建置已儲存資料；若有未儲存的草稿，會先提醒預覽不包含草稿。

未變動圖片會使用 `.codex-work/image-cache/` 快取，只改文字不必再次壓縮全部圖片。建置先在暫存資料夾完成，成功後才替換 `dist/`；失敗時舊版預覽仍可使用，已儲存的內容也保留供修正。

預覽預設使用本機 8000 埠，若已被其他程式占用會自動選擇空閒埠，正確網址顯示於狀態列。不要固定開啟舊的 8000 網址；關閉管理器後，本機預覽服務也會停止。程式不會自動提交、推送或發布到 GitHub。

### 展覽的出版作品

「展覽 → 編輯內容」選擇展覽後，往下填寫「出版作品名稱」、封面與介紹。封面可按「選擇圖片」匯入，介紹沿用大小標、粗體和背景框格式。**名稱留白就隱藏整個出版作品區**，不需要刪除舊圖片。新增展覽可先儲存，再從此處補上出版品。展覽資訊已移到介紹下方；出版作品出現在展出作品後。

前台從作品列表、展覽中的展出作品或文章列表點入後，返回按鈕會回到原本項目並保留篩選。聯絡頁提供一般郵件、Gmail 與 Yahoo 草稿入口；寄件帳號由訪客登入的郵件服務決定，網站不會自動寄信。

### 事後修改與文字格式

「作品」或「文章／出版品」→「編輯內容」→ 選擇項目 → 修改內文 →「儲存並更新網站」。文字框可直接新增、刪除、剪貼段落；既有網址和圖片不變。剛新增的內容會出現在下拉選單，不必重開程式。

作品說明與文章正文共用以下格式（其他欄位仍是純文字）：

- 空一行：新的段落；Enter：同一段內換行。
- `## 段落大標`、`### 段落小標`：大小標題，符號後加一個空格。
- `! 開場文字`：較大的引言；`> 引用文字`：引用框。
- `**重點**`：粗體；`- 項目`：條列，每項一行。
- 背景框：獨立一行 `::: box` 開始，內容後再加獨立一行 `:::`。

可按內文下方的格式按鈕插入範例，也可選中文字後按「粗體」。點「格式教學」會開啟附有對照範例的 [文字編輯教學](docs/文字編輯教學.html)，亦可直接用瀏覽器開啟該 HTML。這是本地教學，不需要網路或後端。

修改後先本機預覽，再依既有 Git 流程提交、推送；管理介面不會自動發布。格式錯誤不會儲存，未修改的舊內文會保留原始結構。

## 本機預覽

需要 Python 3.10 以上，並先安裝 `requirements.txt` 內的套件。

```powershell
python tools/serve.py
```

瀏覽器開啟 `http://127.0.0.1:8000/`。停止預覽請按 `Ctrl+C`。

重新最佳化全部圖片並重建 HTML：

```powershell
python tools/build_site.py
```

輸出會放在 `dist/`。請勿直接修改 `dist/`，下次建置會重新產生。

## 新增作品

互動式輸入最簡單：

```powershell
python tools/add_content.py work
```

程式會詢問網址代稱、作品編號、名稱、年份、主圖、局部圖、媒材、尺寸與說明，完成後建立 `content/works/<slug>.json`，並自動重建作品列表與詳細頁。多張局部圖請用 `|` 分隔；也可重複使用 `--gallery` 參數。

依 part3 最新修改稿，作品列表與展覽中的展出作品均以**作品編號數值由小到大**排列，例如 `026001 → 026002 → 026003`；年份篩選不會改變此順序。未填數字編號的作品排在有數字編號的作品後面。

圖片可以輸入完整路徑，程式會複製到 `static/assets/images/`；也可以先自行將圖片放入該資料夾，再輸入檔名。支援 WebP、JPG、PNG 與 AVIF，原圖可以保留較高解析度，建置流程會自動產生適合網站傳輸的版本。

## 圖片最佳化流程

不論使用 GUI、`add_content.py`、`build_site.py` 或 GitHub Actions 建置，都會執行同一套流程：

- 為每張圖片產生最接近 `480`、`800`、`1200`、`1800` 像素的 WebP 版本，不會放大原圖，也不會把超過網站顯示需求的 4K 原圖送到瀏覽器。
- HTML 自動加入 `srcset`、`sizes`、`width`、`height` 與非同步解碼設定。
- 首屏主圖優先下載；列表、文章列與頁面下方圖片延遲下載。
- 社群分享圖使用約 1200px 的壓縮版本，不再直接傳送大型 PNG。
- 原圖保留在 `static/assets/images/`，部署內容只使用 `dist/assets/images/responsive/` 的壓縮版本，請勿手動編輯 `dist/`。

若只想從命令列執行完整圖片最佳化與建置，也可以使用：

```powershell
python tools/add_content.py build
```

## 新增文章

```powershell
python tools/add_content.py article
```

文章分類固定為：

- `art-criticism`：藝術評論
- `painting-notes`：創作筆記
- `artwork-story`：作品故事

多個正文段落可在互動輸入時用 `|` 分隔。也可用參數一次建立：

```powershell
python tools/add_content.py article `
  --slug spring-light `
  --title "春日的光" `
  --date 2026-09-01 `
  --category painting-notes `
  --image "D:\photos\spring-light.jpg" `
  --image-alt "春日山林油畫" `
  --summary "記錄春日光線進入畫面的過程。" `
  --paragraph "我從一層薄薄的暖灰開始。" `
  --paragraph "等待顏料乾燥後，再加入遠方的光。"
```

文章 JSON 的 `body` 與作品的 `description` 共用七種固定區塊：`paragraph`、`heading`、`subheading`、`lead`、`quote`、`box`、`list`，每個區塊為 `{"type": "heading", "text": "段落大標"}`。舊作品的純字串陣列仍可使用，不需要遷移。GUI 與命令列的正文輸入均使用相同格式；引言需明確使用 `! `，不再自動放大第一段。

標題換行使用選填陣列 `"title_lines": ["色彩被覆蓋之後", "真的消失了嗎？"]`。`title` 保留給列表及網頁標題；`title_lines` 只控制詳細頁，不需自行寫 `<br>`。小螢幕若文字過長，仍會自動換行避免溢出。

## 修改網站內容

- 年表．大事記：管理器「大事記 → 編輯內容」，各年份有獨立事件欄，每行一件。按下方「新增年份」加入年份；清空某年的事件即可隱藏該年。最後按「儲存並更新網站」，自動由新到舊排序、分段與換行，桌面雙欄、手機單欄，不需手動對齊或寫 HTML。資料位於 `content/chronology.json`，頁面為 `about/chronology/index.html`。
- 出版品：使用「文章／出版品 → 新增文章／出版品」，分類選「出版品」。日期只知道年份時可填 `2021`，不需編造月日。既有出版品可在同頁「編輯內容」修改書名、年份、摘要、正文和分類；封面在「封面與圖片」選該篇文章更換。
- Part5 年表採用提供的 Word「正式版」，未列出空白的 2022–2026 年；《天悠地久》使用 PPT 提供的書封與書名，未提供的出版細節未另行補寫。
- 個人基本資料：`content/site.json`
- 學經歷與創作理念：`content/about.json`
- 展覽紀錄：`content/exhibitions.json`
- 展覽詳細頁：`content/exhibition_details/*.json`
- 課程：`content/classes.json`
- 聯絡方式：`content/contact.json`
- 作品／展覽／藝評文章頁簡介：`content/page_copy.json`
- 各主要頁面的圖片與圖片說明：`content/page_images.json`；詳細頁圖片仍存放於各作品、文章、展覽的 JSON。

使用「頁面圖片」匯入的外部圖片會以內容雜湊命名，避免同名檔案覆蓋其他頁面正在使用的圖片。更換圖片不刪除舊圖，儲存前會備份設定；手機／桌面的 WebP 圖片、HTML 及可放大圖片連結均沿用原本建置流程產生。

所有主要內頁共用 `static/css/styles.css` 的 `--page-top`、`--page-gutter`、`--page-title-size`、`--page-subtitle-size`，分別控制標題的上方距離、左右距離、中文尺寸及英文尺寸。桌面大標上限為 52pt，英文副標上限為 20pt；手機自動縮小。不要分別修改每頁的標題間距。

典藏欄有值時，網站預覽、詳細頁和搜尋一律只顯示「已收藏」，不公開收藏者姓名。聯絡頁的四組 QR code 與連結集中在 `content/contact.json` 的 `social_links`。
- 文章：`content/articles/*.json`
- 作品：`content/works/*.json`
- 共用版型：`templates/*.html`
- 視覺樣式：`static/css/styles.css`
- 行動選單與篩選：`static/js/site.js`

目前已依 `3_作品works/2026作品集.pptx` 收錄 20 件 2026 作品；`山行` 與 `荷塘春色` 的局部圖會在詳細頁形成可觸控左右滑動的圖庫。未提供的英文題名與作品文案保持留白，可日後透過管理視窗補入。

## GitHub Actions 建置與 Cloudflare Pages 部署

### 三人協作與管理器發布

每人使用自己的專案 clone、Git 身分與登入權限，不需共用帳密。三台都需有 Git，且 `origin` 指向同一個有寫入權限的 GitHub 倉庫。目前工作流程只發布 `main`。

在「預覽與維護」依序操作：

1. **檢查 Git 發布設定**：確認專案路徑、main 分支、origin。
2. 開啟管理器時會在背景同步團隊最新內容並重載表單。離線時仍可編輯，連線後可用 **同步團隊最新內容** 再試。同步不會上傳。
3. 編輯、儲存並本機預覽。
4. **提交並發布到 GitHub**：確認目標、修改清單及待發布的提交，填寫更新說明。即使忘記同步，也可直接發布。管理器會先試合併，再將本機提交接到最新的團隊版本之後，建置成功才推送到 main。

```mermaid
flowchart LR
    A[同步團隊內容] --> B[編輯與儲存]
    B --> C[本機預覽]
    C --> D{發布前試合併}
    D -->|有衝突| X[列出檔案，保留修改並停止]
    D -->|成功| Y[本機建置並推送]
    Y --> E[GitHub Actions 還原圖片快取]
    E --> F[轉換缺少或已修改的圖片]
    F --> G[產生 HTML 並驗證網站]
    G --> H[儲存圖片快取]
    H --> I[發布 dist 到 Cloudflare Pages]
```

發布範圍包含網站來源目錄 `content`、`static`、`templates`、`tools`、`.github` 與專案依賴、README、忽略設定。這些目錄內請勿放入私人檔案。已存在的本機網站提交也會一起推送，請確認對話框內容。若已有暫存檔案、未完成的合併或待發布提交包含範圍外的檔案，管理器會停止。

### 忘記同步或多人同時發布

- **已經改完才發現忘了同步**　照常儲存並按發布。不同檔案或同一檔案中可安全合併的段落會自動整合。單按同步遇到雙方都改過的檔案時會先保留本機版本，等確認發布後才試合併。
- **出現衝突檔名**　請勿刪除、放棄修改或強制推送。把檔名與 Log 交給負責整合的人，比對本機內容和 `origin/main`。首次試合併遇到衝突，修改仍在本機檔案。若別人在發布途中搶先推送，修改可能已存成本機提交，可用 `git log --oneline origin/main..HEAD` 查看。請由熟悉 Git 的人協助整合並驗證 JSON，避免直接選「兩者都保留」。
- **同時按發布**　若建置期間有人先上傳，管理器會重新整合並建置，最多嘗試推送三次。網路中斷或建置失敗後，確認本機內容再按發布即可。全程不強制推送。
- 三台電腦各自換用管理器 v2026.12.29.1 或更新版本，並使用支援 `git merge-tree --write-tree` 的 Git。此功能只作用於管理器，直接用終端機推送時仍需自行檢查。

「推送成功」不代表部署完成，請另到 GitHub Actions 確認。這個按鈕使用各電腦原本的 Git 登入；如權限失敗，先在該電腦終端機確認 `git push origin main` 可以使用，再重試。按鈕錯誤會顯示訊息並寫入 `.codex-work/logs/manager.log`，可按「查看 Log」閱讀；EXE 啟動錯誤在 `%LOCALAPPDATA%/ShenSiteManager/startup-error.log`。

### 管理員首次設定

1. 進入 [Cloudflare](https://dash.cloudflare.com/) 的 Workers & Pages，確認既有 Pages 專案為 `art-web`、正式分支為 `main`。複製該專案所屬帳號的 Account ID，請勿使用網域的 Zone ID。
2. 到 [API Tokens](https://dash.cloudflare.com/profile/api-tokens) → Create Token → Custom token → Get started。名稱可填 `art-web-deploy`，權限選 **Account → Cloudflare Pages → Edit**，Account Resources 限定網站所在帳號。建立並複製 Token，請勿放進程式、聊天或 Git。
3. 到 [GitHub Actions Secrets](https://github.com/cherrytank/art_web/settings/secrets/actions) → New repository secret，分別新增 `CLOUDFLARE_ACCOUNT_ID` 與 `CLOUDFLARE_API_TOKEN`，填入前兩步的值。三位編輯者共用同一套部署流程，個人電腦無需保存 Token。
4. 開啟 [Deploy to Cloudflare Pages](https://github.com/cherrytank/art_web/actions/workflows/cloudflare-pages.yml)，按 **Run workflow**，選 `main` 並執行。若正在建置，等該次結束再決定是否重跑。缺少憑證時「檢查 Cloudflare 發布設定」會失敗，設定完成後可重跑。GitHub Pages 保持關閉。
5. 確認「發布到 Cloudflare Pages」成功，開啟 [正式站](https://shentungjung.com/) 確認內容。再到 Cloudflare → Workers & Pages → art-web → Settings → Build → Branch control，保持正式分支 `main`，關閉 **Enable automatic production branch deployments** 並儲存。若不需要分支預覽，可將 Preview branch 設為 None。保留原專案、網域及 DNS。切換前兩套流程可能同時執行。

### 圖片快取和故障排查

- 工作流程在 `.github/workflows/cloudflare-pages.yml`，發布目錄為 `dist/`，分享網址使用 `https://shentungjung.com`。日後推送 `main` 即自動執行。
- 「建置並驗證網站」會列出沿用與轉檔張數。第一次完整轉檔，之後依原圖內容及輸出設定判斷。只改文案時仍會下載原始碼、讀取圖片、重建與驗證 HTML，但快取完整時轉檔為 0 張。
- 快取保存在 GitHub Actions，和本機管理器分開。超過七天未使用、空間不足、依賴或圖片流程版本變動時可能需要完整轉檔。刪除原圖後，下一次建置不會再輸出該圖。
- 若權限錯誤，核對 Token 範圍、Account ID 及專案名稱。若需暫時恢復原部署方式，先停用新工作流程，再重新啟用 Cloudflare 正式分支自動建置。

## 驗證

```powershell
python tools/validate_site.py
```

此指令會重新最佳化圖片並重建網站，檢查所有內部連結、響應式圖片、圖片尺寸、頁面標題、主標題與圖片替代文字。

後台與導覽回歸測試（導覽測試使用 Node.js，不需要額外套件）：

```powershell
python -m unittest discover -s tools -p 'test_*.py'
node tools/test_navigation.cjs
```

## 動畫與無障礙

網站包含首頁分段進場、內頁捲動浮現、作品卡片、文章列、按鈕箭頭與手機選單動畫。手機版使用較短的動畫時間，減少等待感；若訪客在作業系統開啟「減少動態效果」，網站會自動停用動畫。
