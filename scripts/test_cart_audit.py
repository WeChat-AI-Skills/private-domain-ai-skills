"""L01–L04. The only source records in these acceptance cases are synthetic."""
import csv
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest

SCRIPT = (Path(__file__).resolve().parents[1] / ".agents/skills/audit-youzan-cart-nonbuyers"
          / "scripts/audit_youzan_cart_nonbuyers.py")
audit = runpy.run_path(str(SCRIPT))
START, END = "2026-12-14 00:00:00", "2026-12-15 00:00:00"


class CartAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.cart = [["yz_uid", "cart_at"], *[[k, START] for k in
                     ("01", "02", "02", "03", "04", "05", "06", "07", "08", "09")]]
        self.paid = [["yz_uid", "paid_at"], ["02", START], ["02", START], ["1", START]]
        self.source = {"--ui-count": "9", "--source-timezone": "Asia/Shanghai",
                       "--audience-row-count": "10", "--paid-row-count": "3",
                       "--confirmed-window": True}

    def run_case(self, *extra, status="blocked", existing=False):
        for filename, rows in (("cart.csv", self.cart), ("paid.csv", self.paid)):
            with (self.path / filename).open("w", encoding="utf-8", newline="") as handle:
                csv.writer(handle).writerows(rows)
        out = self.path / "private"
        args = ["--audience", str(self.path / "cart.csv"), "--paid-customers", str(self.path / "paid.csv"),
                "--window-start", START, "--window-end", END, "--key-type", "id",
                "--audience-key-column", "yz_uid", "--paid-key-column", "yz_uid",
                "--paid-time-column", "paid_at", "--write-private-output", "--output-dir", str(out)]
        for key, value in self.source.items():
            args.append(key)
            if value is not True:
                args.append(value)
        stdout = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(io.StringIO()):
            code = audit["main"](args + list(extra))
        result = json.JSONDecoder().raw_decode(stdout.getvalue())[0]
        self.assertEqual(result["status"], status, result)
        if status == "ok":
            self.assertEqual(code, 0)
            self.assertEqual(len(list(out.glob("*"))), 4)
        else:
            self.assertNotEqual(code, 0)
            self.assertIsNone(result["result"]["verified_nonbuyers"])
            if not existing:
                self.assertFalse(out.exists())
        return result

    def test_L01_unique_history_preserves_leading_zeros(self):
        info = self.run_case(status="ok")
        self.assertEqual(info["audience"]["raw_rows"], 10)
        self.assertEqual(info["audience"]["unique_identifiable_customers"], 9)
        self.assertEqual(info["paid_customers"]["duplicate_rows_removed"], 1)
        self.assertEqual(info["result"]["excluded_as_paid_customers"], 1)
        self.assertEqual(info["result"]["verified_nonbuyers"], 8)
        self.assertTrue(info["result"]["balance_check"])
        with next((self.path / "private").glob("*nonbuyers*.csv")).open(encoding="utf-8-sig") as handle:
            self.assertIn("01", [r["yz_uid"] for r in csv.DictReader(handle)])

    def test_L01_no_overwrite_or_partial_batch_on_existing_summary(self):
        self.run_case(status="ok")
        out = self.path / "private"
        old = {f: f.read_bytes() for f in out.iterdir()}
        for keep in old:
            with self.subTest(keep=keep.name):
                for f in out.iterdir():
                    f.unlink()
                keep.write_bytes(old[keep])
                result = self.run_case(existing=True)
                self.assertIn("private_output_conflict_use_new_directory", result["blockers"])
                self.assertEqual({f: f.read_bytes() for f in out.iterdir()}, {keep: old[keep]})
                # A concurrent creation after preflight must not allow truncation.
                with self.assertRaises(FileExistsError):
                    audit["create_private"](keep, "utf-8")
                self.assertEqual(keep.read_bytes(), old[keep])

    def test_L02_conflicting_column_aliases_and_width(self):
        for alias in ("yz_uid", " ＹＺ＿ＵＩＤ ", "yzUid", "客户ID", "支付时间", "paid_at"):
            with self.subTest(alias=alias):
                self.paid = [["yz_uid", "paid_at", alias]] + [["02", START, "other"]] * 3
                self.run_case()
        self.paid = [["yz_uid", "paid_at"]] + [["02", START, "shift"]] * 3
        self.run_case()

    def test_L02_incompatible_phone_or_nickname_identity(self):
        for col in ("客户手机号", "客户昵称", "支付时间"):
            with self.subTest(name=col):
                self.paid[0][0] = col
                self.run_case("--paid-key-column", col)

    def test_L02_same_id_namespace_required_even_when_totals_match(self):
        for col in ("全渠道客户ID", "客户ID", "收货人姓名", "订单号", "订单ID", "order_id", "recipient_name"):
            with self.subTest(column=col):
                self.paid[0][0] = col
                self.run_case("--paid-key-column", col)
                self.run_case("--paid-key-column", col, "--confirmed-custom-id")
        self.paid[0][0] = "全渠道客户ID"
        self.cart[0][0] = "全渠道客户ID"
        self.run_case("--paid-key-column", "全渠道客户ID", "--audience-key-column", "全渠道客户ID", status="ok")

    def test_L02_custom_must_be_confirmed_and_not_order_or_name(self):
        for col in ("收货人姓名", "订单号", "订单ID", "name_id", "trade_id", "order_id", "收件人ID"):
            with self.subTest(column=col):
                self.paid[0][0] = self.cart[0][0] = col
                self.run_case("--paid-key-column", col, "--audience-key-column", col, "--confirmed-custom-id")
        self.paid[0][0] = self.cart[0][0] = "crm_member_id"
        args = ("--paid-key-column", "crm_member_id", "--audience-key-column", "crm_member_id")
        self.run_case(*args)
        result = self.run_case(*args, "--confirmed-custom-id", status="ok")
        self.assertTrue(result["matching"]["custom_id_confirmed_by_caller"])

    def test_L02_missing_masked_and_source_null_keys(self):
        for key in ("", "NulL", "＊＊＊", "12***", "A-＊＊＊", "N/A", "MISSING-42"):
            with self.subTest(key=key):
                self.paid[1][0] = key
                self.run_case("--null-key", "MISSING-42")
                self.run_case("--null-key", "MISSING-42", "--allow-unverifiable", status="warning")
        self.assertEqual(audit["normalize_key"]("1" + "2"*10 + "＊", "phone"), "")
        self.assertEqual(audit["normalize_key"]("1" + "2"*10 + "foo", "phone"), "")

    def test_L03_bad_or_partial_time_and_end_exclusive(self):
        for t in ("2026-12-14 25:90:00", "2026-12-14", "2026-12-14 19:00:00x",
                  "2026-12-14T11:00:00+06:80", END, "2026-12-14T20:30:00Z", "2026-12-15 04:30:00"):
            with self.subTest(value=t):
                self.paid[1][1] = t
                self.run_case()
        self.paid[1][1] = "2026-12-13T16:00:00Z"
        self.paid[2][1] = "2026-12-14T23:59:59.999+08:00"
        self.run_case(status="ok")

    def test_L03_timezone_required_for_local_data(self):
        self.source.pop("--source-timezone")
        self.run_case()

    def test_L04_unproven_export_or_missing_pages(self):
        for k in ("--confirmed-window", "--paid-row-count", "--audience-row-count"):
            with self.subTest(missing=k):
                value = self.source.pop(k)
                self.run_case()
                self.source[k] = value
        for k in ("--paid-row-count", "--audience-row-count"):
            with self.subTest(mismatch=k):
                value = self.source[k]
                self.source[k] = "11"
                self.run_case()
                self.source[k] = value
        self.cart[1][1] = END
        self.run_case()

    def test_L04_header_only_requires_independent_zero_confirmation(self):
        self.paid = self.paid[:1]
        self.run_case()
        self.source.pop("--paid-row-count")
        self.run_case()
        self.source["--paid-row-count"] = "0"
        self.assertEqual(self.run_case(status="ok")["result"]["verified_nonbuyers"], 9)

    def test_L04_mismatched_ui_diagnostics_cannot_write(self):
        self.source["--ui-count"] = "10"
        self.run_case()
        self.run_case("--allow-ui-count-mismatch", status="warning")

    def test_L04_legacy_input_still_reports_facts_but_no_list(self):
        self.source = {"--ui-count": "9"}
        result = self.run_case()
        self.assertEqual(result["audience"]["raw_rows"], 10)


if __name__ == "__main__":
    unittest.main()
