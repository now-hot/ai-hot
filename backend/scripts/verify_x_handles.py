"""Verify monitored X account handles against api.fxtwitter.com and save a calibration report.

Usage:
    cd backend
    uv run python scripts/verify_x_handles.py --out ../docs/X_HANDLE_AUDIT.md
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import settings
from app.seed_express_accounts import INITIAL_MONITORED_ACCOUNTS

USER_AGENT = "AIHOT-X-Handle-Audit/1.0 (+https://aihot.toolscc.xyz)"


async def check_one(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    acct: dict,
    base_url: str,
) -> dict:
    handle = (acct.get("x_handle") or "").strip().lstrip("@")
    if not handle:
        return {"handle": acct["handle"], "x_handle": "", "status": "no_x_handle", "code": 0, "posts": 0}

    url = f"{base_url.rstrip('/')}/2/profile/{handle.lower()}/statuses"
    async with sem:
        try:
            resp = await client.get(url)
            code = resp.status_code
            payload = resp.json() if code == 200 else {}
            results = payload.get("results") or [] if isinstance(payload, dict) else []
            api_code = payload.get("code") if isinstance(payload, dict) else None
            effective = code if code != 200 else (api_code or 200)
            ok = effective == 200 and isinstance(results, list)
            canonical_screen_name = ""
            for p in results:
                if isinstance(p, dict) and not p.get("reposted_by"):
                    sn = (p.get("author") or {}).get("screen_name") or ""
                    if sn.lower() == handle.lower():
                        canonical_screen_name = sn
                        break
            await asyncio.sleep(0.25)
            return {
                "handle": acct["handle"],
                "display_name": acct["display_name"],
                "priority": acct["priority"],
                "x_handle": handle,
                "canonical_screen_name": canonical_screen_name,
                "status": "ok" if ok else f"http_{effective}",
                "code": effective,
                "posts": len(results),
            }
        except Exception as exc:
            return {
                "handle": acct["handle"],
                "display_name": acct["display_name"],
                "priority": acct["priority"],
                "x_handle": handle,
                "status": f"error:{type(exc).__name__}",
                "code": -1,
                "posts": 0,
            }


async def run_audit(concurrency: int, proxy: str | None, base_url: str) -> list[dict]:
    sem = asyncio.Semaphore(max(1, concurrency))
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0),
        follow_redirects=True,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        proxy=proxy or settings.crawler_proxy or None,
    ) as client:
        tasks = [check_one(client, sem, acct, base_url) for acct in INITIAL_MONITORED_ACCOUNTS]
        return await asyncio.gather(*tasks)


def render_markdown(rows: list[dict]) -> str:
    total = len(rows)
    ok_rows = [r for r in rows if r["status"] == "ok"]
    empty_rows = [r for r in ok_rows if r["posts"] == 0]
    bad_rows = [r for r in rows if r["status"] != "ok"]
    rate = (len(ok_rows) / total * 100.0) if total else 0.0
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# AI 速递 X 监测名单校验报告",
        "",
        f"- 核验时间：{now_str}",
        f"- 种子总数：{total}",
        f"- 可达有效：{len(ok_rows)}（**{rate:.1f}%**）",
        f"- 返回空时间线：{len(empty_rows)}",
        f"- 异常 / 失效：{len(bad_rows)}",
        "",
    ]
    if bad_rows:
        lines.extend([
            "## 异常 / 失效清单",
            "",
            "| Handle | X Handle | 名称 | Priority | 状态 |",
            "|---|---|---|---|---|",
        ])
        for r in sorted(bad_rows, key=lambda x: (-int(x.get("priority", 0)), x["handle"])):
            lines.append(
                f"| `{r['handle']}` | `{r['x_handle']}` | {r.get('display_name', '')} | {r.get('priority', '')} | `{r['status']}` |"
            )
        lines.append("")
    if empty_rows:
        lines.extend([
            "## 可达但时间线为空",
            "",
            "| Handle | X Handle | 名称 | Priority |",
            "|---|---|---|---|",
        ])
        for r in empty_rows:
            lines.append(
                f"| `{r['handle']}` | `{r['x_handle']}` | {r.get('display_name', '')} | {r.get('priority', '')} |"
            )
        lines.append("")
    lines.extend([
        "## 全部账号明细",
        "",
        "| Handle | X Handle | Priority | 状态 | 返回条数 |",
        "|---|---|---|---|---|",
    ])
    for r in sorted(rows, key=lambda x: (-int(x.get("priority", 0)), x["handle"])):
        lines.append(
            f"| `{r['handle']}` | `{r['x_handle']}` | {r.get('priority', '')} | `{r['status']}` | {r['posts']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify monitored X account handles via api.fxtwitter.com")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--proxy", type=str, default=None)
    parser.add_argument("--base-url", type=str, default=settings.x_fxtwitter_base_url or "https://api.fxtwitter.com")
    parser.add_argument("--out", type=str, default="")
    parser.add_argument("--json-out", type=str, default="")
    args = parser.parse_args()

    rows = asyncio.run(run_audit(args.concurrency, args.proxy, args.base_url))
    ok = sum(1 for r in rows if r["status"] == "ok")
    bad = [r for r in rows if r["status"] != "ok"]
    print(f"Audited {len(rows)} handles: {ok} ok ({ok / max(1, len(rows)) * 100:.1f}%), {len(bad)} failed")
    for r in bad:
        print(f"  FAIL: {r['handle']} (x_handle={r['x_handle']}, priority={r.get('priority')}): {r['status']}")

    if args.out:
        out_path = Path(args.out)
        out_path.write_text(render_markdown(rows), encoding="utf-8")
        print(f"Wrote markdown report to {out_path}")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
