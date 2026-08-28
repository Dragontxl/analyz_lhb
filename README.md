# analyz_lhb 部署说明

龙虎榜分析流水线：由 cron-job.org 于**北京时间周一至周五 16:30** 触发 GitHub `workflow_dispatch`，
先判定交易日，再轮询抓取同花顺龙虎榜（直到深市/沪市/科创板/京市四标题齐备），最后调用 LLM
（Gemini 优先 / Agnes 回退）生成 `<YYYYMMDD>_analyz_lhb.txt` 并上传至 Cloudflare R2 `ashare/lhb/`。

## 目录结构
```
.github/workflows/daily_lhb.yml   定时流水线
src/                              流水线模块（config/date_utils/trading_day/lhb_fetch/generate/r2_client/alert/agnes/main）
templates/example_lhb.txt         报告版式样例
lhb_table.py                      原抓取脚本（已增强：四标题轮询 + 带日期导出）
requirements.txt
```

## 本地运行
```bash
pip install -r requirements.txt
python src/main.py            # 走完整流水线（含交易日判定）
FORCE_RUN=true python src/main.py   # 跳过交易日判定，手动验证
python lhb_table.py           # 仅本地抓取+导出 xlsx/png（四标题轮询）
```

## Secrets（GitHub Repository Secrets）
| Secret | 用途 |
|---|---|
| `AGNES_API_KEY` / `AGNES_BASE_URL` / `AGNES_MODEL` | Agnes hub（回退模型） |
| `GEMINI_API_KEY` / `GEMINI_MODEL` / `GEMINI_BASE_URL` | 优先模型 |
| `R2_ACCOUNT_ID` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` / `R2_BUCKET_NAME` | R2 上传（桶名 `ashare`） |
| `ALERT_SMTP_HOST` / `ALERT_SMTP_PORT` / `ALERT_SMTP_USER` / `ALERT_SMTP_PASS` / `ALERT_TO` | 失败邮件告警 |

## 外部触发（cron-job.org）
- 新建任务：Schedule `0 16 * * 1-5`，时区选 Asia/Shanghai。
- URL：`POST https://api.github.com/repos/<owner>/<repo>/actions/workflows/daily_lhb.yml/dispatches`
- Headers：`Accept: application/vnd.github+json`、`Authorization: Bearer <PAT>`
- Body：`{"ref":"main","inputs":{"force_run":false}}`

## R2 产物布局
```
ashare/lhb/<YYYYMMDD>_analyz_lhb.txt          # 最终报告（主）
ashare/lhb/raw/<YYYYMMDD>/lhb_table.xlsx      # 当日数据表（三日趋势复用）
ashare/lhb/raw/<YYYYMMDD>/lhb_table.png
ashare/lhb/raw/<YYYYMMDD>/lhb_data.json
```
