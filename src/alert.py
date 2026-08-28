"""邮件告警：数据源抓取失败 / 任意单源失败 / 流程失败时通知指定邮箱。"""
import smtplib
import ssl
import traceback
from email.mime.text import MIMEText

import config


def send_alert(subject: str, body: str) -> None:
    """发送告警邮件至 ALERT_TO。失败仅打印，不向上抛（避免掩盖主流程）。"""
    smtp_pass = getattr(config, "ALERT_SMTP_PASS", "")
    if not smtp_pass:
        print("[ALERT] 未配置 SMTP 授权码，跳过邮件发送。")
        return
    smtp_host = getattr(config, "ALERT_SMTP_HOST", "smtp.163.com")
    smtp_port = int(getattr(config, "ALERT_SMTP_PORT", 465) or 465)
    smtp_user = getattr(config, "ALERT_SMTP_USER", "")
    smtp_to = getattr(config, "ALERT_TO", "")
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = smtp_user
        msg["To"] = smtp_to

        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ctx) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        print(f"[ALERT] 已发送告警邮件 -> {smtp_to}: {subject}")
    except Exception as e:  # noqa: BLE001
        print(f"[ALERT] 邮件发送失败: {e}")
        traceback.print_exc()


def send_source_alert(source: str, err: str, date8: str = "") -> None:
    """单源抓取失败告警。"""
    subject = f"[龙虎榜] 数据源抓取失败：{source} ({date8})"
    body = (
        f"数据源：{source}\n"
        f"运行日期：{date8}\n"
        f"失败时间：{__import__('datetime').datetime.now()}\n"
        f"错误摘要：{err}\n\n"
        f"说明：该源缺失不影响其他源，但请在源站结构/接口/cookie 变动时检查修复。"
    )
    send_alert(subject, body)


def send_fatal_alert(err: str, date8: str = "") -> None:
    """流程致命失败告警。"""
    subject = f"[龙虎榜] 流程失败 ({date8})"
    body = (
        f"运行日期：{date8}\n"
        f"失败时间：{__import__('datetime').datetime.now()}\n"
        f"错误摘要：{err}\n"
    )
    send_alert(subject, body)
