---
name: kronos-forecast
description: 用開源 K 線模型 Kronos 預測股價走勢的「分佈」(多條獨立路徑的分位數),並誠實標示未驗證。使用時機:使用者想用 AI 模型預測 K 線、看股價大概落在哪、評估 Kronos 之類的預測模型,或要把這類模型接進 App 之前先回測。⚠️ 實驗用:不產生買賣訊號、不給目標價。
license: MIT
---

# Kronos K 線預測(實驗用・未驗證)

模型:[shiyu-coder/Kronos](https://github.com/shiyu-coder/Kronos)(MIT)。權重在 Hugging Face,
**要連得到 huggingface.co 才能跑**(GitHub Actions 可以;有些雲端沙箱被擋)。

## 鐵律

1. **預測只是模型抽樣的分佈,不是目標價、不是勝率。** 沒做過樣本外回測之前,⛔ 不可拿它當買賣理由。
2. **一次只抽一條路徑 ⛔ 不叫分佈。** 一定抽很多條獨立路徑(預設 30)再取分位數;
   ⛔ 別用 `sample_count` 調多條 —— 上游會把它們平均成一條。
3. **不偷看**:只餵訊號日(含)以前的資料;除權息只往回調;預測日期用交易日。
4. **模型沒接住現價就不要用**:第一天的預測中位超過一天最大漲跌幅(台股 10%,`--max-day1`)時,
   輸出那一檔會標 `ok: false` —— ⛔ 不可把它的範圍拿給使用者看。
5. **說清楚版本**:輸出記錄上游程式版本、權重版本與發布日。要回測時,只能用**權重發布日之後**的資料
   (之前的資料模型可能看過,訓練截止日官方沒有寫清楚)。

## 用法

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install numpy pandas einops==0.8.1 huggingface_hub==0.33.1 safetensors tqdm

python3 scripts/kronos_forecast.py selftest                                  # 離線自我測試(不需要上面那些)
python3 scripts/kronos_forecast.py --data data --symbol 2330 --out out.json    # 單一檔
python3 scripts/kronos_forecast.py --data data --pairs pairs.json --shard 0/8 --out out0.json   # 批次分片
```

- 資料:`data/{代號}.json` = `[{"date":"2026/12/23","open":..,"high":..,"low":..,"close":..,"volume":..}]`(舊到新)。
  有 `data/^TWII.json` 會拿它當交易日曆;`--div` 可給除權息檔(`{"d":{代號:{"h":[[日期,金額,類別,前價,參考價]]}}}`)。
- 第一次跑會把上游程式抓到 `~/.cache/`(釘在固定 commit)、把權重抓下來。
- 上 GitHub Actions 跑的範本:`assets/kronos-forecast.yml`(手動執行,結果在該次執行的附件)。
- CPU 就能跑;時間看核心數與條數,**先用 `--limit 8` 量一次再排大批**。

## 回答使用者時

- 寫「30 條路徑裡,八成落在 A ~ B」,並一定寫「未驗證,僅供參考」。
- ⛔ 不寫「模型很有信心 / 高勝率 / 目標價」。區間窄不代表比較準。
- 使用者想接進 App 或拿來選股 → 先做樣本外回測(跟「買進持有」、「隨機挑同樣多檔」比),過了才接。

## 台股考過一次(2026-12,結果不好)

考卷:2026 年 8~11 月一份台股「高位階動能」名單 1,093 筆,Kronos-small(2025-09-09 版)、30 條、看 400 根、預測 20 天,條件跑之前寫死。

- 當濾網:只有 12 筆它看漲;只買那 12 筆平均 −6.53%,被它擋掉的 −2.73% → **沒用**。
- 八成範圍:實際只裝到 13%(要 75~85%)→ **太窄而且整個偏低**。
- 原因(事後看):整段 400 根一起標準化,現價離平均越遠越離譜(高出 3 個標準差的那組,第一天就預測 −33%,還有負股價)
  → 所以加了上面第 4 條的檢查。
- 限制:只考三個半月、一段大跌期、一種設定;其他市場或較短的 lookback 沒測過。

## 授權

本技能的程式是自己寫的(MIT)。執行時抓取的 Kronos 程式與權重屬上游,見 `NOTICE`。
