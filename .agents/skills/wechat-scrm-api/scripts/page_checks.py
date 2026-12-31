"""In-memory identity checks for one scoped read across all its pages."""


_KEYS = {
    "getAccounts": "account_id",
    "getDevices": "id",
    "getFriends": "friend_id",
    "getConversations": "conversation_id",
    "getMessage": "msg_id",
    "getMsgByDate": "msg_id",
    "friendSns": "snsId",
    "getGroupFriends": "wx_id",
}


def _key(value):
    if type(value) is int:
        return str(value)
    if isinstance(value, str) and value.strip():
        return value
    return None


class PageChecks:
    """Create per fetch. After scope filtering, any rejection makes the read partial."""

    def __init__(self, name, wx_id=None):
        self.name = name
        self.wx_id = _key(wx_id)
        self._seen = set()
        self._group_to_room = {}
        self._room_to_group = {}
        self.ambiguous_rooms = set()

    def accept(self, row):
        if self.name in ("getFriends", "getLabels") and self.wx_id is not None:
            account = row.get("account_wxid")
            if account not in (None, "") and _key(account) != self.wx_id:
                return False
        if self.name == "getGroups":
            return self._group(_key(row.get("group_id")), _key(row.get("room_id")))
        field = _KEYS.get(self.name)
        value = _key(row.get(field)) if field else None
        if value is None:
            return True
        if value in self._seen:
            return False
        self._seen.add(value)
        return True

    def _group(self, group, room):
        # Keep both directions even for rejected rows so later conflicts are visible.
        previous_room = self._group_to_room.get(group)
        previous_group = self._room_to_group.get(room)
        repeated = group in self._group_to_room or room in self._room_to_group
        if group is not None and room is not None:
            if previous_room is not None and previous_room != room:
                self.ambiguous_rooms.update((previous_room, room))
            if previous_group is not None and previous_group != group:
                self.ambiguous_rooms.add(room)
        if group is not None and previous_room is None:
            self._group_to_room[group] = room
        if room is not None and previous_group is None:
            self._room_to_group[room] = group
        return not repeated
