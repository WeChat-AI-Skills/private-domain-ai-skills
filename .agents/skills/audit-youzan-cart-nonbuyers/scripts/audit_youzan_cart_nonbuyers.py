#!/usr/bin/env python3
"""Audit a Youzan cart audience against a same-window purchased-customer export.

The script is deliberately fail-closed. It prints aggregate-only JSON by
default and writes PII-bearing CSV files only with --write-private-output.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
PHONE_RE = re.compile(r"1[0-9]{10}")
TIMESTAMP_RE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?"
)
try:
    BUSINESS_ZONE = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    # Some hosts ship no IANA data. Only use today's fixed offset for modern records.
    BUSINESS_ZONE = None
NULL_KEYS = frozenset({"null", "none", "n/a", "na", "nan", "-", "--", "未知", "无", "空"})
# Alternative representations of one matching field must be resolved upstream.
ID_COLUMNS = {"yzuid", "youzanuid", "customerid", "客户id", "有赞客户id", "有赞用户id", "全渠道客户id"}
PHONE_COLUMNS = {"客户手机号", "手机号", "手机号码", "mobile", "phone", "phonenumber"}
PAID_TIMES = {"paidat", "paidtime", "paytime", "paymenttime", "支付时间", "付款时间"}
CART_TIMES = {"cartat", "addcarttime", "加购时间", "最后加购时间", "lastaddcarttime"}
COLUMN_GROUPS = (ID_COLUMNS, PHONE_COLUMNS, PAID_TIMES, CART_TIMES)
# Even explicit confirmation cannot turn a non-customer attribute into an ID.
CUSTOM_ID = re.compile(r"[a-z0-9一-龥]*(?:customer|client|member|user|客户|会员|用户)(?:uid|id|key|编号|编码)")
WRONG_SCOPE = re.compile(
    r"姓名|昵称|名称|收货|收件|订单|单号|交易|支付|物流|电话|手机|地址|name|nick|recipient|order|trade|payment|phone|mobile|address"
)

class AmbiguousInput(ValueError):
    """The input is unsafe to interpret, even for a partial audit."""


def column_code(column: str) -> str:
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", column).casefold())


def check_matching_columns(key_type: str, audience_column: str, paid_column: str, custom: bool) -> None:
    left, right = column_code(audience_column), column_code(paid_column)
    if key_type == "phone":
        if custom or left not in PHONE_COLUMNS or right not in PHONE_COLUMNS:
            raise AmbiguousInput("incompatible_phone_columns")
        return
    if key_type != "id" or left != right:
        raise AmbiguousInput("different_customer_id_namespaces")
    if left in ID_COLUMNS:
        return
    if not custom or WRONG_SCOPE.search(left) or not CUSTOM_ID.fullmatch(left):
        raise AmbiguousInput("unverified_or_invalid_customer_id")


def check_header(columns: list[str]) -> None:
    codes = {column_code(name) for name in columns}
    if "" in codes or len(codes) != len(columns):
        raise AmbiguousInput("empty_or_duplicate_csv_header")
    if any(len(group & codes) > 1 for group in COLUMN_GROUPS):
        raise AmbiguousInput("ambiguous_csv_column_aliases")


@dataclass
class Table:
    rows: list[dict[str, str]]
    fieldnames: list[str]
    source_name: str


@dataclass
class AuditResult:
    summary: dict[str, Any]
    verified_nonbuyers: list[dict[str, str]]
    excluded_paid: list[dict[str, str]]
    unverifiable_audience: list[dict[str, str]]
    blocked: bool


def decode_csv(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV encoding is not UTF-8/GB18030")


def read_table(path: Path) -> Table:
    if not path.exists():
        raise FileNotFoundError(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith(".csv") and not name.endswith("/")]
            if len(names) != 1:
                raise ValueError(f"{path.name}: expected exactly one CSV in ZIP, got {len(names)}")
            source_name = names[0]
            text = decode_csv(archive.read(source_name))
    elif path.suffix.lower() == ".csv":
        source_name = path.name
        text = decode_csv(path.read_bytes())
    else:
        raise ValueError(f"{path.name}: only .csv and .zip inputs are supported")

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    fieldnames = [name.strip() for name in next(reader, [])]
    if not fieldnames:
        raise AmbiguousInput("missing_csv_header")
    check_header(fieldnames)
    rows = []
    for raw in reader:
        if not raw:
            continue
        if len(raw) != len(fieldnames):
            raise AmbiguousInput("csv_row_width_mismatch")
        rows.append(dict(zip(fieldnames, (item.strip() for item in raw))))
    return Table(rows=rows, fieldnames=fieldnames, source_name=source_name)


def normalize_key(value: str, key_type: str, null_keys: frozenset[str] = NULL_KEYS) -> str:
    value = (value or "").strip()
    # Normalize only for mask/sentinel detection. Never coerce the actual ID.
    checked = unicodedata.normalize("NFKC", value).casefold()
    if checked in null_keys or any(c in checked for c in "*•●×﹡∗") or "�" in value:
        return ""
    if key_type == "phone":
        digits = re.sub(r"[ -]", "", value)
        return digits if PHONE_RE.fullmatch(digits) else ""
    if key_type == "id":
        return value if value.isprintable() else ""
    raise ValueError(f"unsupported key type: {key_type}")


def parse_time(value: str, source_timezone: str | None = None) -> datetime | None:
    """Return Shanghai wall time. An explicit offset overrides the source default."""
    value = (value or "").strip()
    if not TIMESTAMP_RE.fullmatch(value):
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if BUSINESS_ZONE is None and instant.year < 1992:
            return None
        shanghai = BUSINESS_ZONE or timezone(timedelta(hours=8))
        if instant.tzinfo is None:
            if source_timezone not in ("UTC", "Asia/Shanghai"):
                return None
            zone = timezone.utc if source_timezone == "UTC" else shanghai
            instant = instant.replace(tzinfo=zone)
        return instant.astimezone(shanghai).replace(tzinfo=None)
    except (ValueError, OverflowError):
        return None


def unique_by_key(
    rows: Iterable[dict[str, str]], column: str, key_type: str, null_keys: frozenset[str] = NULL_KEYS
) -> tuple[dict[str, dict[str, str]], list[dict[str, str]], int]:
    keyed: dict[str, dict[str, str]] = {}
    missing: list[dict[str, str]] = []
    duplicates = 0
    for row in rows:
        key = normalize_key(row.get(column, ""), key_type, null_keys)
        if not key:
            missing.append(row)
        elif key in keyed:
            duplicates += 1
        else:
            keyed[key] = row
    return keyed, missing, duplicates


def audit_tables(
    audience: Table,
    paid: Table,
    *,
    window_start: datetime,
    window_end: datetime,
    ui_count: int,
    key_type: str,
    audience_key_column: str,
    paid_key_column: str,
    paid_time_column: str,
    audience_time_column: str | None = None,
    source_timezone: str | None = None,
    audience_row_count: int | None = None,
    paid_row_count: int | None = None,
    confirmed_window: bool = False,
    confirmed_custom_id: bool = False,
    null_keys: Iterable[str] = (),
    allow_ui_count_mismatch: bool = False,
    allow_unverifiable: bool = False,
) -> AuditResult:
    if BUSINESS_ZONE is None and window_start.year < 1992:
        raise AmbiguousInput("shanghai_timezone_database_required")
    if window_end <= window_start:
        raise ValueError("window end must be later than start")
    for label, table, column in (
        ("audience", audience, audience_key_column),
        ("paid customers", paid, paid_key_column),
    ):
        check_header(table.fieldnames)
        if column not in table.fieldnames:
            raise AmbiguousInput(f"{label}: missing key column")
    check_matching_columns(key_type, audience_key_column, paid_key_column, confirmed_custom_id)
    if (paid_time_column not in paid.fieldnames or paid_time_column == paid_key_column
            or column_code(paid_time_column) in CART_TIMES | ID_COLUMNS | PHONE_COLUMNS):
        raise AmbiguousInput("missing_or_ambiguous_paid_time_column")
    cart_columns = [c for c in audience.fieldnames if column_code(c) in CART_TIMES]
    if audience_time_column is None and cart_columns:
        audience_time_column = cart_columns[0]
    if audience_time_column is not None and (
        audience_time_column not in audience.fieldnames or audience_time_column == audience_key_column
        or column_code(audience_time_column) in PAID_TIMES | ID_COLUMNS | PHONE_COLUMNS
        or (cart_columns and audience_time_column != cart_columns[0])
    ):
        raise AmbiguousInput("missing_or_ambiguous_cart_time_column")

    sentinels = NULL_KEYS.union(unicodedata.normalize("NFKC", k.strip()).casefold() for k in null_keys)
    audience_by_key, audience_missing, audience_duplicates = unique_by_key(
        audience.rows, audience_key_column, key_type, sentinels
    )
    paid_by_key, paid_missing, paid_duplicates = unique_by_key(
        paid.rows, paid_key_column, key_type, sentinels
    )

    def time_issues(table: Table, column: str) -> tuple[int, int]:
        invalid = outside = 0
        for row in table.rows:
            parsed = parse_time(row.get(column, ""), source_timezone)
            if parsed is None:
                invalid += 1
            elif not (window_start <= parsed < window_end):
                outside += 1
        return invalid, outside

    invalid_paid_time, outside_paid_window = time_issues(paid, paid_time_column)
    invalid_cart_time, outside_cart_window = (
        time_issues(audience, audience_time_column) if audience_time_column else (0, 0)
    )

    unique_audience_total = None if audience_missing else len(audience_by_key)
    count_matches = None if audience_missing else unique_audience_total == ui_count
    paid_keys = set(paid_by_key)
    excluded_keys = set(audience_by_key) & paid_keys
    nonbuyer_keys = set(audience_by_key) - paid_keys
    verified_nonbuyers = [audience_by_key[key] for key in sorted(nonbuyer_keys)]
    excluded_paid = [audience_by_key[key] for key in sorted(excluded_keys)]

    blockers: list[str] = []
    warnings: list[str] = []
    if not confirmed_window:
        blockers.append("export_filters_or_page_coverage_unconfirmed")
    for name, expected, table in (("audience", audience_row_count, audience), ("paid", paid_row_count, paid)):
        if expected is None or expected != len(table.rows):
            blockers.append(f"{name}_source_row_count_missing_or_mismatched")
    if invalid_cart_time:
        blockers.append("audience_export_contains_invalid_or_missing_time")
    if outside_cart_window:
        blockers.append("audience_export_contains_rows_outside_window")
    if count_matches is False:
        target = warnings if allow_ui_count_mismatch else blockers
        target.append("ui_count_does_not_match_unique_export_customers")
    if audience_missing:
        target = warnings if allow_unverifiable else blockers
        target.append("audience_contains_unverifiable_customer_keys")
    if paid_missing:
        target = warnings if allow_unverifiable else blockers
        target.append("paid_export_contains_unverifiable_customer_keys")
    if invalid_paid_time:
        blockers.append("paid_export_contains_invalid_or_missing_time")
    if outside_paid_window:
        blockers.append("paid_export_contains_rows_outside_window")

    status = "blocked" if blockers else ("warning" if warnings else "ok")
    verified = status == "ok"
    summary: dict[str, Any] = {
        "status": status,
        "blockers": blockers,
        "warnings": warnings,
        "window": {
            "timezone": "Asia/Shanghai",
            "source_timezone_for_local_times": source_timezone,
            "export_filters_and_pages_confirmed_by_caller": confirmed_window,
            "start_inclusive": window_start.strftime(TIME_FORMAT),
            "end_exclusive": window_end.strftime(TIME_FORMAT),
        },
        "matching": {
            "key_type": key_type,
            "audience_key_column": audience_key_column,
            "paid_key_column": paid_key_column,
            "name_or_nickname_matching_used": False,
            "custom_id_confirmed_by_caller": confirmed_custom_id,
        },
        "audience": {
            "raw_rows": len(audience.rows),
            "source_raw_rows": audience_row_count,
            "time_column": audience_time_column,
            "invalid_or_missing_time_rows": invalid_cart_time if audience_time_column else None,
            "outside_window_rows": outside_cart_window if audience_time_column else None,
            "ui_count": ui_count,
            "unique_identifiable_customers": len(audience_by_key),
            "unverifiable_rows": len(audience_missing),
            "duplicate_rows_removed": audience_duplicates,
            "unique_total_for_ui_check": unique_audience_total,
            "ui_count_matches": count_matches,
        },
        "paid_customers": {
            "raw_rows": len(paid.rows),
            "source_raw_rows": paid_row_count,
            "unique_identifiable_customers": len(paid_by_key),
            "unverifiable_rows": len(paid_missing),
            "duplicate_rows_removed": paid_duplicates,
            "invalid_or_missing_time_rows": invalid_paid_time,
            "outside_window_rows": outside_paid_window,
        },
        "result": {
            "excluded_as_paid_customers": len(excluded_paid) if verified else None,
            "verified_nonbuyers": len(verified_nonbuyers) if verified else None,
            "unverifiable_audience_rows": len(audience_missing),
            "balance_check": (len(excluded_paid) + len(verified_nonbuyers) == len(audience_by_key)) if verified else None,
            "contact_authorized": False,
        },
    }
    return AuditResult(
        summary=summary,
        verified_nonbuyers=verified_nonbuyers if verified else [],
        excluded_paid=excluded_paid if verified else [],
        unverifiable_audience=audience_missing,
        blocked=bool(blockers),
    )


def create_private(path: Path, encoding: str):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "w", encoding=encoding, newline="")


def write_private_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str], status: str) -> None:
    extra = "_audit_status"
    output_fields = [name for name in fieldnames if name] + ([extra] if extra not in fieldnames else [])
    with create_private(path, "utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=output_fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output[extra] = status
            writer.writerow(output)


def write_outputs(output_dir: Path, result: AuditResult, audience: Table, window_end: datetime) -> list[str]:
    if result.summary["status"] != "ok":
        raise ValueError("private outputs require an audit without blockers or warnings")
    label = (window_end - timedelta(seconds=1)).date().isoformat()
    paths = [
        (output_dir / f"youzan-cart-nonbuyers-{label}-private.csv", result.verified_nonbuyers, "verified_nonbuyer"),
        (output_dir / f"youzan-cart-excluded-paid-{label}-private.csv", result.excluded_paid, "excluded_paid"),
        (output_dir / f"youzan-cart-unverifiable-{label}-private.csv", result.unverifiable_audience, "unverifiable"),
    ]
    summary_path = output_dir / f"youzan-cart-audit-{label}-summary.json"
    destinations = [path for path, _, _ in paths] + [summary_path]
    if output_dir.is_symlink() or any(os.path.lexists(path) for path in destinations):
        raise FileExistsError("private output conflict: choose a fresh private directory")
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(output_dir, 0o700)
    written = []
    for path, rows, status in paths:
        write_private_csv(path, rows, audience.fieldnames, status)
        written.append(str(path))
    with create_private(summary_path, "utf-8") as handle:
        json.dump(result.summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    written.append(str(summary_path))
    return written


def write_zip_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str]) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("data.csv", "\ufeff" + buffer.getvalue())


def self_test() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        audience_path = root / "audience.zip"
        paid_path = root / "paid.zip"
        phone_a = "138" + "0" * 7 + "1"
        phone_b = "138" + "0" * 7 + "2"
        write_zip_csv(
            audience_path,
            [
                {"客户手机号": phone_a, "客户昵称": "a"},
                {"客户手机号": phone_b, "客户昵称": "b"},
                {"客户手机号": phone_b, "客户昵称": "b-duplicate"},
            ],
            ["客户手机号", "客户昵称"],
        )
        write_zip_csv(
            paid_path,
            [{"客户手机号": phone_a, "上次消费时间": "2026-07-17 08:00:00"}],
            ["客户手机号", "上次消费时间"],
        )
        audience_table = read_table(audience_path)
        result = audit_tables(
            audience_table,
            read_table(paid_path),
            window_start=datetime(2026, 7, 17),
            window_end=datetime(2026, 7, 18),
            ui_count=2,
            source_timezone="Asia/Shanghai",
            confirmed_window=True,
            audience_row_count=3,
            paid_row_count=1,
            key_type="phone",
            audience_key_column="客户手机号",
            paid_key_column="客户手机号",
            paid_time_column="上次消费时间",
        )
        assert not result.blocked, result.summary
        assert result.summary["audience"]["duplicate_rows_removed"] == 1
        assert result.summary["result"]["excluded_as_paid_customers"] == 1
        assert result.summary["result"]["verified_nonbuyers"] == 1
        assert result.summary["result"]["balance_check"] is True
        written = write_outputs(root / "private", result, audience_table, datetime(2026, 7, 18))
        assert len(written) == 4
        assert all(Path(path).exists() for path in written)
        assert all((Path(path).stat().st_mode & 0o777) == 0o600 for path in written)
        assert ((root / "private").stat().st_mode & 0o777) == 0o700
    print("self-test: ok")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit a Youzan cart audience against same-window purchased customers.")
    parser.add_argument("--audience", type=Path, help="Cart audience CSV or ZIP containing one CSV")
    parser.add_argument("--paid-customers", type=Path, help="Purchased-customer CSV or ZIP containing one CSV")
    parser.add_argument("--window-start", help="Inclusive start, format YYYY-MM-DD HH:MM:SS")
    parser.add_argument("--window-end", help="Exclusive end, format YYYY-MM-DD HH:MM:SS")
    parser.add_argument("--ui-count", type=int, help="Customer count shown in Youzan for the cart window")
    parser.add_argument("--key-type", choices=("phone", "id"), default="phone")
    parser.add_argument("--audience-key-column", default="客户手机号")
    parser.add_argument("--paid-key-column", default="客户手机号")
    parser.add_argument("--paid-time-column", default="上次消费时间")
    parser.add_argument("--audience-time-column", help="Cart event timestamp column, if present")
    parser.add_argument("--source-timezone", choices=("UTC", "Asia/Shanghai"), help="Verified source for timestamps without offset")
    parser.add_argument("--confirmed-custom-id", action="store_true", help="Same custom customer ID column and verified namespace on both sides")
    parser.add_argument("--confirmed-window", action="store_true", help="Both exports match the exact filters and cover all pages")
    parser.add_argument("--audience-row-count", type=int, help="Independent source cart row total, before deduplication")
    parser.add_argument("--paid-row-count", type=int, help="Independent source paid row total, before deduplication")
    parser.add_argument("--null-key", action="append", default=[], help="Additional missing-ID sentinel, repeat as needed")
    parser.add_argument("--allow-ui-count-mismatch", action="store_true", help="Diagnostic override; never use for final delivery")
    parser.add_argument("--allow-unverifiable", action="store_true", help="Diagnostic override; unmatched rows remain unverified")
    parser.add_argument("--write-private-output", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--self-test", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    required = {
        "--audience": args.audience,
        "--paid-customers": args.paid_customers,
        "--window-start": args.window_start,
        "--window-end": args.window_end,
        "--ui-count": args.ui_count,
    }
    missing = [name for name, value in required.items() if value is None]
    if missing:
        raise ValueError("missing required arguments: " + ", ".join(missing))
    if args.ui_count < 0:
        raise ValueError("ui count must be non-negative")
    if args.write_private_output and args.output_dir is None:
        raise ValueError("--output-dir is required with --write-private-output")

    try:
        audience = read_table(args.audience)
        paid = read_table(args.paid_customers)
        result = audit_tables(
            audience,
            paid,
            window_start=datetime.strptime(args.window_start, TIME_FORMAT),
            window_end=datetime.strptime(args.window_end, TIME_FORMAT),
            ui_count=args.ui_count,
            key_type=args.key_type,
            audience_key_column=args.audience_key_column,
            paid_key_column=args.paid_key_column,
            paid_time_column=args.paid_time_column,
            audience_time_column=args.audience_time_column,
            source_timezone=args.source_timezone,
            audience_row_count=args.audience_row_count,
            paid_row_count=args.paid_row_count,
            confirmed_window=args.confirmed_window,
            confirmed_custom_id=args.confirmed_custom_id,
            null_keys=args.null_key,
            allow_ui_count_mismatch=args.allow_ui_count_mismatch,
            allow_unverifiable=args.allow_unverifiable,
        )
    except AmbiguousInput as exc:
        print(json.dumps({"status": "blocked", "blockers": [str(exc)], "warnings": [],
                          "result": {"verified_nonbuyers": None, "excluded_as_paid_customers": None,
                                     "balance_check": None, "contact_authorized": False}}))
        return 2
    if args.write_private_output and result.summary["status"] == "ok":
        try:
            written = write_outputs(args.output_dir, result, audience, datetime.strptime(args.window_end, TIME_FORMAT))
        except FileExistsError:
            print(json.dumps({"status": "blocked", "blockers": ["private_output_conflict_use_new_directory"],
                              "result": {"verified_nonbuyers": None, "contact_authorized": False}}))
            return 2
    print(json.dumps(result.summary, ensure_ascii=False, indent=2))
    if args.write_private_output:
        if result.summary["status"] != "ok":
            print("private outputs require an audit without blockers or warnings", file=sys.stderr)
            return 2
        print(json.dumps({"private_outputs_written": len(written)}, ensure_ascii=False))
    return 2 if result.blocked else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, csv.Error, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
