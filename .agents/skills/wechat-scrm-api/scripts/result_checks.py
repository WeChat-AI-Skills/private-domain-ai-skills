"""Read-side field validation. Never infer a business number from a container size."""
from __future__ import annotations


class UnexpectedResult(ValueError):
    """Only static, customer-safe error messages are raised here."""


_METRICS = {
    "messageStatistics": ("chat_friend_num", "chat_friend_reply_num"),
    "simpleStatistics": ("like_num", "comment_num", "un_talk_num", "talk_num"),
    "getSnsCommentLikeCount": ("dianzanNum", "pinglunNum"),
}


def _tag(node, keys, depth=0):
    if not isinstance(node, dict) or depth > 20:
        raise UnexpectedResult("标签树层级或节点类型异常。")
    result = {}
    for key in keys:
        if key not in node:
            continue
        value = node[key]
        if key == "children" and value is not None:
            if not isinstance(value, list):
                raise UnexpectedResult("标签子节点必须是列表。")
            value = [_tag(child, keys, depth + 1) for child in value]
        elif isinstance(value, (list, dict)):
            raise UnexpectedResult("标签字段类型异常。")
        result[key] = value
    if not result and depth:
        raise UnexpectedResult("标签节点无可识别字段。")
    return result


def _metrics(name, records, out):
    keys = _METRICS[name]
    missing = set()
    for row in records:
        required = keys
        if name == "simpleStatistics":
            normal = "new_friend_num" in row
            variant = "new_friend_mum" in row
            if normal or not variant:
                required = (*keys, "new_friend_num")
            if variant:
                required = (*required, "new_friend_mum")
                if normal and row["new_friend_num"] != row["new_friend_mum"]:
                    raise UnexpectedResult("新增好友的两个字段值冲突，停止使用这份统计。")
                out["field_status"] = "provisional"
                out["warnings"].append("返回了 new_friend_mum，保留原字段名。含义待确认，不自动用作正式新增人数。")
        for key in required:
            if key not in row:
                missing.add(key)
            elif type(row[key]) is not int or row[key] < 0:
                raise UnexpectedResult("统计字段必须是非负整数，不能把缺失或异常值当作零。")
    if missing:
        out["missing_fields"] = sorted(missing)
        out["field_status"] = "incomplete"
        out["warnings"].append("统计字段不完整，不得将缺失项记为零。")


def project(name, records, fields, out):
    """Keep known response fields only, with field coverage distinct from page coverage."""
    if name == "getNewFriendCount":
        out["field_status"] = "unmapped"
        out["warnings"].append("企业新增统计的字段及人员映射待核实，仅保留容器类型和大小。空结果不能证明新增为零。")
        return []
    if not records:
        out["field_status"] = "empty"
        out["warnings"].append("本次筛选未取得可用记录，不能据此认定业务未发生。")
        return []
    out["field_status"] = "returned"
    if name == "checkFriend" and (len(records) != 1 or type(records[0].get("is_friend")) is not bool):
        raise UnexpectedResult("好友关系须返回唯一且明确的布尔值。")
    if name in _METRICS:
        if name != "getSnsCommentLikeCount" and len(records) != 1:
            raise UnexpectedResult("单工作号的汇总返回多行，需核实统计范围。")
        _metrics(name, records, out)
    result = []
    for row in records:
        if name == "getProductTag":
            item = _tag(row, fields)
        else:
            item = {k: row[k] for k in fields if k in row}
        if not item:
            if name == "simpleStatistics" and "new_friend_mum" in row:
                raise UnexpectedResult("本次未返回所选字段，检测到 new_friend_mum，可按原名选择该字段并核对口径。")
            raise UnexpectedResult("记录缺少全部所选字段，无法生成有效结果。请核对返回结构和字段选择。")
        result.append(item)
    return result
