# 畫面上顯示快取命中資訊

Status: needs-triage

## 構想

在有快取欄的回答下方顯示命中資訊,例如「從遠端讀回 1.1 GiB」,讓觀眾知道速度確實來自 RDMA 遠端快取。

## 目前不做的原因

demo 只知道兩個 OpenAI 相容網址,而 OpenAI API 的回應不包含快取命中資訊。

## 若要做,需要端點那邊提供

- vLLM 的 `/metrics`(Prometheus)已有 prefix cache 相關計數,但能不能看出 LMCache L2 的讀回量,還要查證。
- 或在推論端點那邊另外開一個 API,回報最近一次請求的命中來源與讀回量。
