# RDMA KV Cache Demo:展場使用說明

同一個問題同時送給兩台 AI 伺服器，網頁並排顯示兩邊的首字時間(TTFT):左邊的 KV 快取放在 RDMA 遠端，右邊放在本機。要讓觀眾看到的是：**遠端快取和本機一樣快。**

## 機器

| 機器 | 做什麼 |
| --- | --- |
| 114(10.204.16.114) | 網站(本資料夾 `~/Workspace/daniel/rdma-demo-offline`)+ 遠端那一欄的 AI 伺服器 |
| 72(10.204.16.72) | 本機那一欄的 AI 伺服器 |
| U160 | 放遠端快取的 cache server(RAM 和 SSD) |

三台都設好開機自動啟動，**開機順序不拘**,不用登入下指令。

## 每天開展

1. 三台開機。
2. 等約 5 分鐘(AI 伺服器載入模型約 2 分鐘，網站暖機約 3 分鐘)。
3. 開網頁 <http://10.204.16.114:8000>。文件選單不再顯示「準備中」就可以提問。

## 選模式:RAM 或 SSD

| 模式 | 網頁兩欄 | 114 | 72 | 網站 `.env` |
| --- | --- | --- | --- | --- |
| RAM | 快取存在遠端 RAM / 本機 RAM | `ram` | `ram-local` | `DEMO_MODE=ram` |
| SSD | 快取存在遠端 SSD / 本機 SSD | `ssd` | `ssd-local` | `DEMO_MODE=ssd` |

**三個地方要選同一種**,否則數字沒有意義。選一次就會記住，之後開機都是這個模式。換模式時照順序做:

```bash
# 1. 114 和 72:換 AI 伺服器的模式(會問 sudo 密碼，約 3 分鐘後好)
cd ~/Workspace/daniel/rdmademo/llm-server
sudo ./install.sh ram          # 114:ram 或 ssd;72:ram-local 或 ssd-local

# 2. 114:換網站的模式，並重新暖機
cd ~/Workspace/daniel/rdma-demo-offline
echo DEMO_MODE=ram > .env      # 或 DEMO_MODE=ssd
docker compose up -d --force-recreate
```

確認目前的模式：在 114、72 上看 `grep ^MODE ~/Workspace/daniel/rdmademo/llm-server/config.env`;網站看 `cat .env`,網頁兩欄的標題也會寫 RAM 或 SSD。

## 常用指令

在本資料夾裡執行:

| 要做什麼 | 指令 |
| --- | --- |
| 看網站狀態 | `docker compose ps`(一陣子後顯示 `healthy`) |
| 看暖機進度、錯誤 | `docker compose logs -f`(Ctrl+C 離開，不會停掉網站) |
| 重新暖機 / 改了設定之後 | `docker compose up -d --force-recreate` |
| 停止網站 | `docker compose down`(停了之後開機不會自己起來，要再 `docker compose up -d`) |
| 啟動網站 | `docker compose up -d` |

## 疑難排解

| 狀況 | 處理 |
| --- | --- |
| 某一欄顯示「連線不上」 | 那台 AI 伺服器還沒好或沒開機。等它起來，網站 10 秒內會自動接上，另一欄照常可以展示 |
| 首字時間突然變很慢(十幾秒以上) | 快取沒命中，通常是只重開了 AI 伺服器、網站沒重新暖機。執行 `docker compose up -d --force-recreate`,等「準備中」消失。也確認三個地方的模式一致 |
| 文件一直「準備中」 | 兩台 AI 伺服器都還沒好。`docker compose logs -f` 會看到 `warmup failed ... retrying`,等它自己重試成功 |
| 硬體監控那欄顯示「監控連不上」 | 那台的監控服務沒在跑：在那台執行 `sudo systemctl restart client-rust` |
| 其他電腦打不開網頁 | 確認同一個網段、114 的防火牆有放行 8000 |

## 換 IP 或改畫面

- **IP 改了:** 用文字編輯器打開 `config.ram.yaml` 和 `config.ssd.yaml`(兩份都要改),把 `10.204.16.114`、`10.204.16.72` 換成新的 IP,再 `docker compose up -d --force-recreate`。
- **欄位標題:** 同兩份設定檔裡的 `title`。
- **網頁樣式:** `css/app.css`,存檔後在瀏覽器按 Ctrl+F5 就生效，不用重啟。改之前先備份一份。

## 在新的電腦上第一次裝網站

電腦要先裝好 Docker。把本資料夾複製過去，在裡面執行:

```bash
docker load -i rdma-demo-image.tar     # 看到 Loaded image: rdma-demo:latest
echo DEMO_MODE=ram > .env              # 或 DEMO_MODE=ssd
docker compose up -d
```

網址改成 `http://<這台電腦的 IP>:8000`。
