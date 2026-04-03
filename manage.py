"""Management entrypoint for WSL and Linux development."""

from __future__ import annotations

import argparse

import json

from analysis_runtime import analyze_summary
from ai_runtime import run_real_analysis
from binance_runtime import fetch_klines
from db_runtime import initialize_database
from indicators_runtime import compute_indicator_snapshots
from multi_summary_runtime import build_multi_timeframe_summary
from followup_runtime import run_followup
from repository_runtime import (
    fetch_candles,
    count_candles,
    count_indicator_snapshots,
    create_analysis_report,
    create_analysis_run,
    create_followup_record,
    ensure_symbol,
    get_app_setting,
    get_timeframe,
    get_symbol_runtime_settings,
    insert_candles,
    list_symbol_runtime_settings,
    set_app_setting,
    upsert_symbol_timeframe_setting,
    upsert_indicator_snapshot,
    upsert_symbol_runtime_settings,
)
from report_runtime import fetch_latest_analysis_report, format_report_for_telegram
from settings_runtime import load_settings
from summary_runtime import fetch_latest_summary, format_summary_json
from telegram_followup_runtime import poll_followup_messages
from telegram_runtime import log_telegram_message, send_telegram_message
from trigger_runtime import evaluate_summary_triggers
from worker_execute_runtime import execute_data_refresh_once
from worker_execute_runtime import execute_worker_once
from worker_execute_runtime import summarize_data_refresh_result
from worker_execute_runtime import summarize_worker_result
from worker_loop_runtime import run_worker_loop
from data_worker_loop_runtime import run_data_worker_loop
from worker_runtime import build_worker_plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Crypto AI assistant management CLI")
    subparsers = parser.add_subparsers(dest="command", required=False)
    subparsers.add_parser("init-db", help="Initialize the SQLite database")
    subparsers.add_parser("show-config", help="Print current settings summary")
    subparsers.add_parser("run-worker", help="Run the placeholder worker summary")
    seed_parser = subparsers.add_parser("seed-symbol", help="Insert or enable a symbol")
    seed_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    backfill_parser = subparsers.add_parser("backfill", help="Fetch Binance klines into SQLite")
    backfill_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    backfill_parser.add_argument("--timeframe", required=True, help="Timeframe code, e.g. 5m")
    backfill_parser.add_argument("--limit", type=int, default=100, help="Number of klines to fetch")
    config_symbol_parser = subparsers.add_parser("configure-symbol", help="Configure symbol runtime settings")
    config_symbol_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    config_symbol_parser.add_argument("--collect-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--ai-analysis-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--notify-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--summary-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--event-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--summary-interval-minutes", type=int, default=60)
    config_symbol_parser.add_argument("--price-move-threshold", type=float, default=0.5)
    config_symbol_parser.add_argument("--volume-ratio-threshold", type=float, default=1.5)
    config_symbol_parser.add_argument("--rsi-trigger-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--macd-trigger-enabled", choices=["true", "false"], default="true")
    config_symbol_parser.add_argument("--boll-trigger-enabled", choices=["true", "false"], default="true")
    subparsers.add_parser("list-symbol-configs", help="List symbol runtime settings")
    indicator_parser = subparsers.add_parser("compute-indicators", help="Compute indicators from stored candles")
    indicator_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    indicator_parser.add_argument("--timeframe", required=True, help="Timeframe code, e.g. 5m")
    summary_parser = subparsers.add_parser("build-summary", help="Build the latest local AI summary")
    summary_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    summary_parser.add_argument("--timeframe", required=True, help="Timeframe code, e.g. 5m")
    trigger_parser = subparsers.add_parser("evaluate-triggers", help="Evaluate basic trigger rules")
    trigger_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    trigger_parser.add_argument("--timeframe", required=True, help="Timeframe code, e.g. 5m")
    analysis_parser = subparsers.add_parser("run-analysis", help="Run local AI-style analysis from summary")
    analysis_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    analysis_parser.add_argument("--timeframe", required=True, help="Timeframe code, e.g. 5m")
    multi_summary_parser = subparsers.add_parser("build-multi-summary", help="Build multi-timeframe summary")
    multi_summary_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    multi_summary_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    real_analysis_parser = subparsers.add_parser("run-real-analysis", help="Run real AI API analysis")
    real_analysis_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    real_analysis_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    latest_report_parser = subparsers.add_parser("show-latest-report", help="Show latest stored analysis report")
    latest_report_parser.add_argument("--symbol", help="Trading symbol, e.g. BTCUSDT")
    telegram_preview_parser = subparsers.add_parser("preview-telegram", help="Preview Telegram report text")
    telegram_preview_parser.add_argument("--symbol", help="Trading symbol, e.g. BTCUSDT")
    send_telegram_parser = subparsers.add_parser("send-telegram", help="Send latest report to Telegram")
    send_telegram_parser.add_argument("--symbol", help="Trading symbol, e.g. BTCUSDT")
    subparsers.add_parser("show-telegram-offset", help="Show stored Telegram follow-up offset")
    reset_offset_parser = subparsers.add_parser("set-telegram-offset", help="Set stored Telegram follow-up offset")
    reset_offset_parser.add_argument("--value", required=True, help="Offset value")
    poll_followup_parser = subparsers.add_parser("poll-telegram-followups", help="Poll Telegram replies and answer them")
    poll_followup_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    poll_followup_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    poll_followup_parser.add_argument("--offset", type=int, help="Optional Telegram update offset")
    worker_plan_parser = subparsers.add_parser("worker-plan", help="Show one-pass worker decisions for configured symbols")
    worker_plan_parser.add_argument("--summary-timeframe", default="5m", help="Timeframe used for trigger evaluation")
    analysis_worker_run_parser = subparsers.add_parser("analysis-worker-run-once", help="Run one pass of local-data analysis and notification")
    analysis_worker_run_parser.add_argument("--summary-timeframe", default="5m", help="Timeframe used for trigger evaluation")
    analysis_worker_run_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    analysis_worker_run_parser.add_argument("--compact", choices=["true", "false"], default="true")
    analysis_worker_run_compat_parser = subparsers.add_parser("worker-run-once", help="Compatibility alias for analysis-worker-run-once")
    analysis_worker_run_compat_parser.add_argument("--summary-timeframe", default="5m", help="Timeframe used for trigger evaluation")
    analysis_worker_run_compat_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    analysis_worker_run_compat_parser.add_argument("--compact", choices=["true", "false"], default="true")
    analysis_worker_loop_parser = subparsers.add_parser("analysis-worker-loop", help="Run the analysis worker continuously")
    analysis_worker_loop_parser.add_argument("--summary-timeframe", default="5m", help="Timeframe used for trigger evaluation")
    analysis_worker_loop_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    analysis_worker_loop_parser.add_argument("--interval-seconds", type=int, default=300)
    analysis_worker_loop_parser.add_argument("--followup-symbol", help="Symbol used for Telegram follow-up context")
    analysis_worker_loop_parser.add_argument("--max-cycles", type=int, help="Optional loop count limit for testing")
    analysis_worker_loop_compat_parser = subparsers.add_parser("worker-loop", help="Compatibility alias for analysis-worker-loop")
    analysis_worker_loop_compat_parser.add_argument("--summary-timeframe", default="5m", help="Timeframe used for trigger evaluation")
    analysis_worker_loop_compat_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    analysis_worker_loop_compat_parser.add_argument("--interval-seconds", type=int, default=300)
    analysis_worker_loop_compat_parser.add_argument("--followup-symbol", help="Symbol used for Telegram follow-up context")
    analysis_worker_loop_compat_parser.add_argument("--max-cycles", type=int, help="Optional loop count limit for testing")
    data_worker_run_parser = subparsers.add_parser("data-worker-run-once", help="Run one pass of data refresh only")
    data_worker_run_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    data_worker_loop_parser = subparsers.add_parser("data-worker-loop", help="Run the independent data worker continuously")
    data_worker_loop_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    data_worker_loop_parser.add_argument("--interval-seconds", type=int, default=180)
    data_worker_loop_parser.add_argument("--max-cycles", type=int, help="Optional loop count limit for testing")
    followup_parser = subparsers.add_parser("ask-followup", help="Ask a follow-up question using latest report context")
    followup_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    followup_parser.add_argument("--question", required=True, help="Follow-up question")
    followup_parser.add_argument(
        "--timeframes",
        default="5m,15m,1h,4h,8h,1d,1w,1M",
        help="Comma-separated timeframes",
    )
    backfill_many_parser = subparsers.add_parser("backfill-many", help="Backfill multiple timeframes")
    backfill_many_parser.add_argument("--symbol", required=True, help="Trading symbol, e.g. BTCUSDT")
    backfill_many_parser.add_argument(
        "--pairs",
        default="5m:120,15m:120,1h:120,4h:120,8h:120,1d:120,1w:120,1M:60",
        help="Comma-separated timeframe:limit pairs",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    command = args.command or "show-config"

    settings = load_settings()

    if command == "init-db":
        db_path = initialize_database(settings)
        print(f"database initialized: {db_path}")
        return

    if command == "run-worker":
        print("worker-placeholder")
        print(f"env={settings.app_env}")
        print(f"database={settings.sqlite_path}")
        print(f"timezone={settings.timezone}")
        return

    if command == "seed-symbol":
        symbol_id = ensure_symbol(settings, args.symbol)
        print(f"symbol ready: id={symbol_id}, symbol={args.symbol.upper()}")
        return

    if command == "configure-symbol":
        symbol_id = ensure_symbol(settings, args.symbol)
        upsert_symbol_runtime_settings(
            settings,
            symbol_id=symbol_id,
            collect_enabled=args.collect_enabled == "true",
            ai_analysis_enabled=args.ai_analysis_enabled == "true",
            notify_enabled=args.notify_enabled == "true",
            summary_enabled=args.summary_enabled == "true",
            event_enabled=args.event_enabled == "true",
            summary_interval_minutes=args.summary_interval_minutes,
            price_move_threshold=args.price_move_threshold,
            volume_ratio_threshold=args.volume_ratio_threshold,
            rsi_trigger_enabled=args.rsi_trigger_enabled == "true",
            macd_trigger_enabled=args.macd_trigger_enabled == "true",
            boll_trigger_enabled=args.boll_trigger_enabled == "true",
        )
        row = get_symbol_runtime_settings(settings, args.symbol)
        print(format_summary_json(dict(row) if row else {}))
        return

    if command == "list-symbol-configs":
        rows = [dict(row) for row in list_symbol_runtime_settings(settings)]
        print(format_summary_json({"rows": rows}))
        return

    if command == "backfill":
        timeframe = get_timeframe(settings, args.timeframe)
        if timeframe is None:
            raise SystemExit(f"unknown timeframe: {args.timeframe}")

        symbol_id = ensure_symbol(settings, args.symbol)
        upsert_symbol_timeframe_setting(
            settings,
            symbol_id=symbol_id,
            timeframe_id=int(timeframe["id"]),
            init_candle_count=args.limit,
        )
        candles = fetch_klines(
            settings,
            symbol=args.symbol,
            interval=args.timeframe,
            limit=args.limit,
        )
        inserted = insert_candles(
            settings,
            symbol_id=symbol_id,
            timeframe_id=int(timeframe["id"]),
            candles=candles,
        )
        total = count_candles(settings, symbol_id, int(timeframe["id"]))
        print(
            f"backfill complete: symbol={args.symbol.upper()} timeframe={args.timeframe} "
            f"fetched={len(candles)} written={inserted} total={total}"
        )
        return

    if command == "backfill-many":
        symbol_id = ensure_symbol(settings, args.symbol)
        results: list[dict[str, object]] = []
        for pair in [item.strip() for item in args.pairs.split(",") if item.strip()]:
            timeframe_code, raw_limit = pair.split(":", 1)
            timeframe = get_timeframe(settings, timeframe_code)
            if timeframe is None:
                continue
            limit = int(raw_limit)
            upsert_symbol_timeframe_setting(
                settings,
                symbol_id=symbol_id,
                timeframe_id=int(timeframe["id"]),
                init_candle_count=limit,
            )
            candles = fetch_klines(
                settings,
                symbol=args.symbol,
                interval=timeframe_code,
                limit=limit,
            )
            inserted = insert_candles(
                settings,
                symbol_id=symbol_id,
                timeframe_id=int(timeframe["id"]),
                candles=candles,
            )
            total = count_candles(settings, symbol_id, int(timeframe["id"]))
            results.append(
                {
                    "timeframe": timeframe_code,
                    "fetched": len(candles),
                    "written": inserted,
                    "total": total,
                }
            )
        print(format_summary_json({"symbol": args.symbol.upper(), "results": results}))
        return

    if command == "compute-indicators":
        timeframe = get_timeframe(settings, args.timeframe)
        if timeframe is None:
            raise SystemExit(f"unknown timeframe: {args.timeframe}")

        symbol_id = ensure_symbol(settings, args.symbol)
        candles = [dict(row) for row in fetch_candles(settings, symbol_id, int(timeframe["id"]))]
        if not candles:
            raise SystemExit("no candles found for the requested symbol/timeframe")

        computed = compute_indicator_snapshots(candles)
        for row in computed:
            candle_id = int(row.pop("candle_id"))
            upsert_indicator_snapshot(
                settings,
                symbol_id=symbol_id,
                timeframe_id=int(timeframe["id"]),
                candle_id=candle_id,
                payload=row,
            )
        total = count_indicator_snapshots(settings, symbol_id, int(timeframe["id"]))
        print(
            f"indicators computed: symbol={args.symbol.upper()} timeframe={args.timeframe} "
            f"rows={len(computed)} total={total}"
        )
        return

    if command == "build-summary":
        summary = fetch_latest_summary(settings, args.symbol, args.timeframe)
        print(format_summary_json(summary))
        return

    if command == "build-multi-summary":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        summary = build_multi_timeframe_summary(settings, args.symbol, timeframes)
        print(format_summary_json(summary))
        return

    if command == "evaluate-triggers":
        summary = fetch_latest_summary(settings, args.symbol, args.timeframe)
        print(format_summary_json(evaluate_summary_triggers(summary)))
        return

    if command == "run-analysis":
        timeframe = get_timeframe(settings, args.timeframe)
        if timeframe is None:
            raise SystemExit(f"unknown timeframe: {args.timeframe}")

        summary = fetch_latest_summary(settings, args.symbol, args.timeframe)
        trigger_info = evaluate_summary_triggers(summary)
        report = analyze_summary(summary)
        symbol_id = ensure_symbol(settings, args.symbol)
        run_id = create_analysis_run(
            settings,
            symbol_id=symbol_id,
            trigger_type="local_summary",
            trigger_reason=",".join(trigger_info["trigger_reasons"]),
            request_payload_json=json.dumps(summary, ensure_ascii=False),
            request_model="local-analysis-runtime",
        )
        report_id = create_analysis_report(
            settings,
            analysis_run_id=run_id,
            symbol_id=symbol_id,
            report=report,
        )
        output = {
            "analysis_run_id": run_id,
            "analysis_report_id": report_id,
            "trigger": trigger_info,
            "report": report,
        }
        print(format_summary_json(output))
        return

    if command == "run-real-analysis":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        multi_summary = build_multi_timeframe_summary(settings, args.symbol, timeframes)
        report = run_real_analysis(settings, multi_summary)
        symbol_id = ensure_symbol(settings, args.symbol)
        run_id = create_analysis_run(
            settings,
            symbol_id=symbol_id,
            trigger_type="real_ai_multi_summary",
            trigger_reason="manual_run",
            request_payload_json=json.dumps(multi_summary, ensure_ascii=False),
            request_model=settings.ai_model,
        )
        storage_report = {
            "global_bias": report.get("global_bias"),
            "timeframe_conflict": report.get("timeframe_conflict", False),
            "market_state": report.get("market_state"),
            "summary": report.get("summary"),
            "risk_overview": report.get("risk_overview"),
            "short_term_json": json.dumps(report.get("short_term_view", {}), ensure_ascii=False),
            "mid_term_json": json.dumps(report.get("mid_term_view", {}), ensure_ascii=False),
            "long_term_json": json.dumps(report.get("long_term_view", {}), ensure_ascii=False),
            "confidence": report.get("confidence"),
            "risk_level": report.get("risk_level"),
            "follow_up_focus": report.get("follow_up_focus"),
        }
        report_id = create_analysis_report(
            settings,
            analysis_run_id=run_id,
            symbol_id=symbol_id,
            report=storage_report,
        )
        print(
            format_summary_json(
                {
                    "analysis_run_id": run_id,
                    "analysis_report_id": report_id,
                    "report": report,
                }
            )
        )
        return

    if command == "show-latest-report":
        report = fetch_latest_analysis_report(settings, args.symbol)
        print(format_summary_json(report))
        return

    if command == "show-telegram-offset":
        value = get_app_setting(settings, "telegram_followup_offset")
        print(format_summary_json({"telegram_followup_offset": value}))
        return

    if command == "set-telegram-offset":
        set_app_setting(settings, "telegram_followup_offset", str(args.value), value_type="integer")
        print(format_summary_json({"telegram_followup_offset": str(args.value)}))
        return

    if command == "preview-telegram":
        report = fetch_latest_analysis_report(settings, args.symbol)
        print(format_report_for_telegram(report))
        return

    if command == "send-telegram":
        report = fetch_latest_analysis_report(settings, args.symbol)
        text = format_report_for_telegram(report)
        result = send_telegram_message(settings, text)
        message_log_id = log_telegram_message(
            settings,
            analysis_report_id=int(report["report_id"]),
            message_type="analysis_report",
            result=result,
        )
        print(
            format_summary_json(
                {
                    "message_log_id": message_log_id,
                    "telegram_result": result,
                }
            )
        )
        return

    if command == "ask-followup":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        latest_report = fetch_latest_analysis_report(settings, args.symbol)
        result = run_followup(
            settings,
            symbol=args.symbol,
            question=args.question,
            timeframes=timeframes,
        )
        followup_id = create_followup_record(
            settings,
            analysis_report_id=int(latest_report["report_id"]),
            question=args.question,
            response_text=str(result.get("answer")),
            response_json=json.dumps(result, ensure_ascii=False),
        )
        print(
            format_summary_json(
                {
                    "followup_id": followup_id,
                    "result": result,
                }
            )
        )
        return

    if command == "poll-telegram-followups":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        offset = args.offset
        if offset is None:
            stored_offset = get_app_setting(settings, "telegram_followup_offset")
            offset = int(stored_offset) if stored_offset else None
        result = poll_followup_messages(
            settings,
            symbol=args.symbol,
            timeframes=timeframes,
            offset=offset,
        )
        next_offset = result.get("next_offset")
        if next_offset is not None:
            set_app_setting(settings, "telegram_followup_offset", str(next_offset), value_type="integer")
        print(format_summary_json(result))
        return

    if command == "worker-plan":
        plan = build_worker_plan(settings, summary_timeframe=args.summary_timeframe)
        print(format_summary_json(plan))
        return

    if command in {"analysis-worker-run-once", "worker-run-once"}:
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        result = execute_worker_once(
            settings,
            summary_timeframe=args.summary_timeframe,
            timeframes=timeframes,
        )
        output = summarize_worker_result(result) if args.compact == "true" else result
        print(format_summary_json(output))
        return

    if command in {"analysis-worker-loop", "worker-loop"}:
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        result = run_worker_loop(
            settings,
            summary_timeframe=args.summary_timeframe,
            timeframes=timeframes,
            interval_seconds=args.interval_seconds,
            symbol_for_followups=args.followup_symbol,
            max_cycles=args.max_cycles,
        )
        print(format_summary_json(result))
        return

    if command == "data-worker-run-once":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        result = execute_data_refresh_once(settings, timeframes=timeframes)
        print(format_summary_json(summarize_data_refresh_result(result)))
        return

    if command == "data-worker-loop":
        timeframes = [item.strip() for item in args.timeframes.split(",") if item.strip()]
        result = run_data_worker_loop(
            settings,
            timeframes=timeframes,
            interval_seconds=args.interval_seconds,
            max_cycles=args.max_cycles,
        )
        print(format_summary_json(result))
        return

    print(f"environment={settings.app_env}")
    print(f"database={settings.sqlite_path}")
    print(f"timezone={settings.timezone}")


if __name__ == "__main__":
    main()




