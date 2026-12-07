---
paths:
  - "community/**"
---

# 社群技能（community/）

（從 CLAUDE.md 搬來：只有讀或改到上面這些檔案時才載入，其他工作不用每次都帶著。）

- `community/skills/`：使用者在 Repo X-Ray 挑中的社群技能（oil-ui、hairline-create、live-panel、huashu-art-motion、manimgx、archify、ui-ux-pro-max、ui-audit、frontend-design、playground、doc-maintenance、karpathy-guidelines、answer-me-with-html、constraint-driven-development、source-driven-development、performance-optimization、critique-defense-copilot、humanizer、zh-tw-humanizer、tw-writing、voice-profile-extraction、lit-review、academic-writing-discipline、design-taste-frontend、redesign-existing-projects、ponytail、wireframe、qa-acceptance、statistical-analysis、statsmodels、polars、markitdown、chinese-novelist、short-drama 系列 11 個、dramake、clone-website、sanitize-metadata、compress-video、slice-video、codebase-design、prototype、teach，MIT；frontend-design、playground 是 Anthropic 的 Apache-2.0）；來源、版本與修改
  記在 `community/README.md`（oil-ui 已移除自動更新與推銷；huashu-art-motion 的字型不進 repo，用 fetch_fonts.py 下載驗證；評估過沒收的也列在裡面，避免重複評估）。組合 `visual`（介面設計）、`graphics`（插圖、圖解與動畫，2026-12-07 從 visual 拆出；舊 App 由 bootstrap 的 PACK_SPLITS 自動帶上）、`workflow`、`writing`、`research`、`story`、`trading`。
  改組合前先量技能清單字數（`install --packs … --dry-run` 最後一行）：常見的 core＋pwa＋actions＋visual 約 7,100 字，官方建議 8,000 字內；
  playground 因此不進組合（加了變 7,373 字）。
- `short-drama-produce` 會呼叫付費 API（OpenAI、火山引擎、MiniMax），模型名稱寫死在上游程式；改它要重審 security-reviewed.json。
- archify 已升到 v3.2（含一頁說明 explainer）；skl 版關掉檢查更新、產出頁面加 noindex，所以上游測試會有已知失敗。
- 交易類 5 個（backtest-expert、residual-edge-analyzer、edge-strategy-reviewer、trade-performance-coach、position-sizer，來自 tradermonty/claude-trading-skills）只進組合 `trading`，
  ⛔ 加進 `stock`：StockAI-DB 的研究規矩比它們嚴（事先登記、安慰劑、多重比較），自動裝進去會降低標準。
- `community/tests/`：statistical-analysis、statsmodels、polars、markitdown 的離線測試（版本固定在 requirements.txt），
  以及 skl 自寫的隱私影音技能測試 `test_privacy_media.py`（工作流用 apt 裝 ffmpeg、exiftool），
  交易類 5 個的上游測試原樣放在 `trading/`、由 `test_trading_skills.py` 重組成上游資料夾樣子再跑（同步上游時整個覆蓋），
  由 `Community skill tests` 工作流每月跑；放在技能資料夾外，免得 bootstrap 把測試複製到別的 repo。
