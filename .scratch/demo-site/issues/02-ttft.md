# 02: TTFT 量測與顯示

**What to build:** 每則回答完成後,下方以小字顯示該欄的 TTFT(例如「首字 0.37 s」),讓業務被問「快多少」時有數字可以指。TTFT 在後端量測:從向該欄端點送出請求起,到收到第一個 token 為止(思考過程的 token 也算)。不顯示碼錶。

詳見 `.scratch/demo-site/spec.md`。

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] 後端為每欄量測 TTFT,並以 TTFT 事件送給前端
- [ ] 以已知首字延遲的模擬端點驗證 TTFT 數值合理(pytest)
- [ ] 回答完成後,該則回答下方顯示 TTFT 小字;等待期間只顯示 loading 動畫
