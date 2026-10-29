# 03: 思考過程與生成參數

**What to build:** 模型的思考過程在畫面上預設收合,觀眾可以展開來看;正式回答以 Markdown 排版。生成參數依設定檔送出:temperature 固定 0,思考強度等欄位原樣轉傳給端點,不送 `max_tokens`(上限會截斷回答)。

思考內容以端點回傳的獨立欄位為準(vLLM reasoning parser 的 `reasoning_content` / `reasoning`)。Qwen 系列實際接受的思考強度欄位尚未確認,所以做成可設定的轉傳,不寫死。

詳見 `.scratch/demo-site/spec.md`。

**Blocked by:** 01, 02

**Status:** ready-for-agent

- [ ] 模擬端點可設定先輸出一段思考過程,再輸出回答
- [ ] 後端把思考過程片段與回答片段分成不同事件
- [ ] 先輸出思考過程時,TTFT 以思考的第一個 token 計算(pytest)
- [ ] 送往端點的請求帶有 temperature 0 與設定檔中的額外欄位,且沒有 `max_tokens`(pytest)
- [ ] 前端以可展開的收合區塊顯示思考過程,預設收合
- [ ] 回答中的條列、粗體、程式碼以 Markdown 正確排版
