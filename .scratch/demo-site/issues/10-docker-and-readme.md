# 10: Docker 打包與 README

**What to build:** 展場部署人員用一行 `docker compose up` 就能啟動網站。FastAPI 直接提供前端打包後的靜態檔,一個程序一個 port。README 說明啟動方式、設定檔各欄位,以及「端點需求」。

「端點需求」先寫目前已知的前提:無快取欄若開著 vLLM 預設的 automatic prefix caching,多輪對話或重複提問會直接命中 GPU prefix cache,兩欄就看不出差距;有快取欄若 GPU prefix cache 夠大,展示的會是 GPU 速度而不是遠端快取速度。具體參數尚未定案,連到 `.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md`。

詳見 `.scratch/demo-site/spec.md`。

**Blocked by:** 09

**Status:** ready-for-agent

- [ ] FastAPI 提供前端打包後的靜態檔,單一 port 即可使用整站
- [ ] `docker compose up` 可啟動網站,設定檔與文件資料夾可從外部掛載
- [ ] README 說明啟動方式與設定檔欄位
- [ ] README 有「端點需求」章節,寫明上述前提並連到 endpoint-config 待討論單
