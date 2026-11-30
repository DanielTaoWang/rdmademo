# RDMA KV Cache Demo

展場用的對比網站:同一個問題同時送給兩個推論端點,一個有接遠端 KV cache、一個沒有,讓觀眾親眼看到回話速度的差距。目的是說明「用 RDMA 接一台舊電腦,就能擴充 KV cache 容量」。

## Language

**欄(Lane)**:
畫面上並排的一個回話區,固定對應一個推論端點。本 demo 固定兩欄。
_Avoid_: 面板、視窗、server

**有快取欄**:
對應的推論端點接了遠端 KV cache 的那一欄。
_Avoid_: 快取端、cached server

**無快取欄**:
對應的推論端點不使用任何 KV cache 重用、每次都完整重算的那一欄。
_Avoid_: 基準端、baseline server

**推論端點(Endpoint)**:
一個 OpenAI 相容 API 的網址,背後的機器架構與快取設定不屬於本 demo 的範圍。
_Avoid_: server、機器、後端

**文件(Document)**:
預先準備的長篇內容,當作提問的共同前文;使用者先選文件再發問。
_Avoid_: 檔案、資料、context

**提問(Question)**:
使用者針對某一份文件提出的問題,會同時送到兩欄。
_Avoid_: prompt、訊息

**對話(Conversation)**:
以一份文件為開頭、接著多輪提問與回答的過程;換文件就是開新對話。
_Avoid_: session、聊天室、thread

**暖機(Warmup)**:
讓有快取欄事先把每份文件算過一次並存進遠端快取,使現場第一次提問就能命中。
_Avoid_: 預熱、預載、preload

**展示模式(Mode)**:
這一場比較的快取層是 RAM 還是 SSD。兩欄比的是同一種:遠端 RAM 對本機 RAM,或遠端 SSD 對本機 SSD。推論端點和網站要選同一種。
_Avoid_: 設定、profile

**TTFT**:
從送出提問到該欄收到第一個 token(思考過程的 token 也算)的時間,是快取能縮短的部分。

**思考過程(Reasoning)**:
模型在正式回答前輸出的推理內容;畫面上預設收合,但會保留。
_Avoid_: think、推理鏈
_Avoid_: 延遲、反應時間
