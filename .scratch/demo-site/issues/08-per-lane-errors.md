# 08: 單欄錯誤隔離

**What to build:** 其中一欄的推論端點出錯、連不上,或對話超過模型 context 上限時,只有那一欄顯示清楚的錯誤訊息,另一欄照常完成回答,demo 不會整個掛掉。

詳見 `.scratch/demo-site/spec.md`。

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] 模擬端點可設定回傳錯誤
- [ ] 一欄端點回錯誤時,只有該欄收到錯誤事件,另一欄正常完成(pytest)
- [ ] 一欄端點無法連線時,行為同上(pytest)
- [ ] 前端在出錯的那一欄顯示錯誤訊息;超過 context 上限時提示開新對話
