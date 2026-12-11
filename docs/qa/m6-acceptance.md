# M6 截圖驗收（m6-shots 9709c05，併上 main b2e7869 後測）

結論：**通過。有兩項低優先建議（O1、O2）。** 臨時 HOME、真的 server、合成圖片。

## 通過（`tests/accept_m6.py`）

- 路徑：`../`、編碼過的點和斜線、絕對路徑、`%00`、反斜線、query、大小寫變化，全部 404。
- symlink（檔案、task 目錄、`.assets` 目錄）、FIFO（檔案、task 目錄位置）、目錄冒充圖檔：404，不卡住。status 目錄本身是 symlink 照常可用。
- 清理：PNG 的 tEXt、iTXt、zTXt、eXIf、tIME、私有 chunk、檔尾附加與接第二張圖；JPEG 的 APP1 EXIF（含縮圖）、XMP、APP2／13／15、COM（含掃描段之間）、JFIF 與 JFXX 縮圖、檔尾附加，都沒送出。2 萬次隨機破壞沒有例外。`sips` 產生的 PNG、JPEG 清理後仍可開啟。
- 副檔名與內容不符時，`Content-Type` 依檔頭決定。
- `max_kb`：剛好上限可送、多 1 byte 回 404（1、500、10240）。13 種錯誤設定都回清楚的錯誤，沒有 traceback。
- images 沒開：圖片 404、頁面沒有 `<img>`、CSP 不含 `img-src`。開啟時才加 `img-src 'self'`。
- 沒列在 `shots` 的檔、第 4 張、沒有 `id` 的任務：404 或不顯示。
- token、限流（429）、五個安全標頭、只收 GET；server 輸出不含 token；靜態 `render` 沒有圖。
- 壞圖和壞的 `shots` 值不讓進度檔失效，其他卡和圖照常。
- 單元測試 61 個全過；`accept_m3`、`m4`、`m41` 0 失敗。

## 低優先（實測）

| # | 問題 | 建議 |
|---|---|---|
| O1 | PNG 的 `IEND` 若帶資料，會原樣送出。 | 一律輸出空的 `IEND`。 |
| O2 | JPEG 的 `0xF0`–`0xFD` 擴充區段沒有丟掉，可夾資料（SPEC 只列 APP1–15 和 COM，所以不算違規）。 | 改成只保留解碼需要的區段，或加丟 `0xF0`–`0xFD`；SPEC 一起改。 |

## 知道就好

- SPEC 保留 `iCCP`：色彩描述檔裡可帶文字（例如螢幕型號）。這次沒有驗它的內容。
- 檔頭正確但內容壞掉的圖，頁面仍會放 `<img>`，點開是破圖（請求回 404）。
