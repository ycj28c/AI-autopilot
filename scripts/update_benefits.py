#!/usr/bin/env python3
"""每日核查信用卡与券商奖励官网页面是否变化，更新 data.json 与 brokers-data.json。

分工与局限（重要）：
- 本脚本由 GitHub Actions 每日自动运行，只做「页面变化检测」：
  抓取每张卡 source_url 的可见文本、算 hash、与 data.json 里的
  page_hash 对比；无论有无变化都把 last_checked 更新为当天日期；
  页面 hash 变化时在 changelog 追加「待人工核实」条目。
- 脚本不能理解 benefits 的语义变化：官网改版式、换 banner 也会触发
  hash 变化；反之 benefits 真变了，脚本也只会报「页面有变化」。
  语义核实与 benefits 内容修订由 Muse 的定时任务负责：
  它定期检查 changelog 里的待核实项，对照官网确认后改 data.json。
- 抓取失败（超时/403/反爬等）时保留旧数据、changelog 记一条失败，
  脚本仍以 0 退出，不让 workflow 变红。
- 只用 Python 标准库。
"""

import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# (数据文件, 条目列表键, 变化时待核实的内容描述)
DATA_FILES = [
    (ROOT / "data.json", "cards", "benefits"),
    (ROOT / "brokers-data.json", "brokers", "奖励条款"),
]
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 30


def visible_text(raw_html: str) -> str:
    """粗提取可见文本：去掉 script/style/注释/标签，压缩空白。"""
    text = re.sub(r"<!--.*?-->", " ", raw_html, flags=re.S)
    text = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_hash(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read().decode(charset, errors="replace")
    return hashlib.sha256(visible_text(raw).encode("utf-8")).hexdigest()


def check_file(path: Path, items_key: str, label: str, today: str) -> None:
    if not path.exists():
        print(f"[skip] {path.name} 不存在")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    changelog = data.setdefault("changelog", [])
    for item in data.get(items_key, []):
        name, url = item.get("name", "?"), item.get("source_url", "")
        try:
            new_hash = fetch_hash(url)
        except Exception as exc:  # 超时/403/网络错误：保留旧数据，不让 workflow 红
            changelog.append(f"{today} {name} 官网抓取失败（{type(exc).__name__}: {exc}），保留旧数据")
            print(f"[fail] {name}: {exc}")
            continue
        old_hash = item.get("page_hash")
        if old_hash is None:
            changelog.append(f"{today} {name} 首次记录官网页面 hash，后续每日对比")
            print(f"[init] {name}")
        elif new_hash != old_hash:
            changelog.append(f"{today} {name} 官网页面有变化，待人工核实{label}是否调整")
            print(f"[changed] {name}")
        else:
            print(f"[same] {name}")
        item["page_hash"] = new_hash
    data["last_checked"] = today
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(f"{path.name} last_checked -> {today}")


def main() -> int:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for path, items_key, label in DATA_FILES:
        check_file(path, items_key, label, today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
