"""Synthetic rows only. No transport, credentials or workspace required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/wechat-scrm-api/scripts"))
from page_checks import PageChecks


class PageChecksTests(unittest.TestCase):
    def test_same_and_later_pages_use_the_declared_key(self):
        for endpoint, key in (
            ("getAccounts", "account_id"), ("getDevices", "id"),
            ("getFriends", "friend_id"), ("getConversations", "conversation_id"),
            ("getMessage", "msg_id"), ("getMsgByDate", "msg_id"),
            ("friendSns", "snsId"), ("getGroupFriends", "wx_id"),
        ):
            with self.subTest(endpoint=endpoint):
                checks = PageChecks(endpoint)
                pages = [
                    [{key: "a"}, {key: "a", "nickname": "changed"}, {key: "b"}],
                    [{key: "c"}, {key: "b", "content": "changed"}],
                ]
                self.assertEqual([[checks.accept(row) for row in page] for page in pages],
                                 [[True, False, True], [True, False]])
                self.assertTrue(PageChecks(endpoint).accept({key: "a"}))

    def test_only_explicit_ids_are_comparable(self):
        for endpoint, row in (
            ("getLabels", {"label_name": "same"}),
            ("getFriends", {"nickname": "same", "wx_id": "same"}),
            ("getMessage", {"content": "same", "create_time": 42}),
            ("friendSns", {"sns_id": "same"}),
            ("getGroupFriends", {"wx_account": "same"}),
            ("getGroups", {"nickname": "same"}),
        ):
            with self.subTest(endpoint=endpoint):
                checks = PageChecks(endpoint)
                self.assertTrue(checks.accept(row))
                self.assertTrue(checks.accept(row))

    def test_numeric_and_text_ids_match_without_a_blank_fallback(self):
        checks = PageChecks("getDevices")
        for value in (None, "", " ", [], {}, False):
            self.assertTrue(checks.accept({"id": value}))
        self.assertTrue(checks.accept({"id": 0}))
        self.assertFalse(checks.accept({"id": "0"}))
        self.assertTrue(checks.accept({"id": "00"}))

    def test_optional_binding_and_explicit_mismatch(self):
        for endpoint in ("getFriends", "getLabels"):
            with self.subTest(endpoint=endpoint):
                checks = PageChecks(endpoint, "owner")
                self.assertTrue(checks.accept({}))
                self.assertTrue(checks.accept({"account_wxid": None}))
                self.assertTrue(checks.accept({"account_wxid": ""}))
                row = {"friend_id": "f", "account_wx": "owner", "account_wxid": "elsewhere"}
                self.assertFalse(checks.accept(row))
                self.assertFalse(checks.accept({"account_wxid": ["owner"]}))
                self.assertTrue(checks.accept({**row, "account_wxid": "owner", "wx_id": "friend"}))
                self.assertTrue(PageChecks(endpoint).accept(row))

    def test_identical_group_mapping_is_a_duplicate(self):
        checks = PageChecks("getGroups")
        self.assertTrue(checks.accept({"group_id": 1, "room_id": "a"}))
        self.assertFalse(checks.accept({"group_id": "1", "room_id": "a"}))
        self.assertEqual(checks.ambiguous_rooms, set())

    def test_conflicts_are_bidirectional_and_include_prior_rooms(self):
        checks = PageChecks("getGroups")
        self.assertTrue(checks.accept({"group_id": "g1", "room_id": "a"}))
        self.assertTrue(checks.accept({"group_id": "g2", "room_id": "b"}))
        self.assertFalse(checks.accept({"group_id": "g1", "room_id": "c"}))
        self.assertEqual(checks.ambiguous_rooms, {"a", "c"})
        self.assertFalse(checks.accept({"group_id": "g3", "room_id": "b"}))
        self.assertEqual(checks.ambiguous_rooms, {"a", "b", "c"})
        self.assertFalse(checks.accept({"group_id": "g3", "room_id": "d"}))
        self.assertEqual(checks.ambiguous_rooms, {"a", "b", "c", "d"})

    def test_missing_group_fields_do_not_merge_id_namespaces(self):
        checks = PageChecks("getGroups")
        self.assertTrue(checks.accept({"group_id": "same"}))
        self.assertTrue(checks.accept({"room_id": "same"}))
        self.assertFalse(checks.accept({"group_id": "same", "room_id": "a"}))
        self.assertFalse(checks.accept({"group_id": "same", "room_id": "b"}))
        self.assertEqual(checks.ambiguous_rooms, {"a", "b"})


if __name__ == "__main__":
    unittest.main()
