# K5 南北合并核销链路测试
import pytest

from app.store import store
from app.services import SERVICES


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    # 每个用例使用独立数据库并恢复示例数据，避免交叉污染。
    monkeypatch.setenv("WORKBENCH_DB", str(tmp_path / "k5.sqlite3"))
    store.reset()


def budgets():
    rows, _ = SERVICES["budget"].list_entries(page=1, size=200)
    return {row["台账编号"]: row for row in rows}


def repair_rows():
    rows, _ = SERVICES["repair"].list_entries(page=1, size=200)
    return {row["方案编号"]: row for row in rows}


def merge_north_and_south():
    repair = SERVICES["repair"]
    north_plan = repair_rows()["K5-北"]
    result, msg = repair.run_action(
        north_plan["id"], "方案合并审批",
        context={"operator": "总工", "target_plan": "K5-合并",
                 "source_plans": ["K5-北", "K5-南"],
                 "sections": ["北段", "南段"]})
    assert result is not None, msg
    return result


def test_k5_happy_path_writeoff_and_adjustment():
    budget = SERVICES["budget"]
    south = budgets()["BUDG-K5-080"]
    # 甲只有北段授权，单独提交南款 80 元被拒。
    result, msg = budget.run_action(
        south["id"], "发起核销",
        context={"operator": "甲", "position": "财务", "amount": 80})
    assert result is None and "南段" in msg

    merge_north_and_south()
    # 南北合并到同一方案号后，甲单独提交南款仍被拒。
    result, msg = budget.run_action(
        south["id"], "发起核销", context={"operator": "甲", "amount": 80})
    assert result is None and "南段" in msg

    north = budgets()["BUDG-K5-120"]
    # 尚未支付时发起交班批次结算：乙已接受本次核销交接。
    entry, msg = budget.run_action(
        north["id"], "交班签收", context={"operator": "乙", "batch": "BATCH-K5-01"})
    assert entry is not None, msg
    assert entry["责任经办人"] == "乙"

    # 完成唯一一次 120 元核销，落结算台账，原授权仍可回查。
    entry, msg = budget.run_action(
        north["id"], "核销签发", context={"operator": "乙", "amount": 120})
    assert entry is not None, msg
    assert entry["核销状态"] == "已核销"
    assert entry["核销凭据"].startswith("核销-")
    assert entry["结算编号"]
    trace = budget.trace(budget.get_entry(north["id"]))
    assert trace["授权范围"]["授权单号"] == "AUTH-N-002"
    assert trace["支出归属"] == "北段"
    assert any(r["凭据类型"] == "施工段核销" for r in trace["结算台账"])

    # 分别以甲、乙身份发起 20 元调整：只有实际承接责任的乙能办。
    result, msg = budget.run_action(
        north["id"], "支出调整", context={"operator": "甲", "amount": 20})
    assert result is None and "乙" in msg
    entry, msg = budget.run_action(
        north["id"], "支出调整", context={"operator": "乙", "amount": 20})
    assert entry is not None, msg
    assert entry["调整凭据"].startswith("调整-")
    assert entry["核销凭据"].startswith("核销-")
    # 乙不可用旧待办重复调整。
    result, msg = budget.run_action(
        north["id"], "支出调整", context={"operator": "乙", "amount": 20})
    assert result is None and "办结" in msg

    # 再次打开关联养护方案：120 元签字和 20 元调整都属于真实北段。
    merged = repair_rows()["K5-北"]
    trace = SERVICES["repair"].trace(SERVICES["repair"].get_entry(merged["id"]))
    assert any(
        r["凭据类型"] == "施工段核销" and r["施工段"] == "北段"
        and r["签字人"] == "乙" for r in trace["结算台账"])
    assert any(
        r["凭据类型"] == "支出调整" and r["施工段"] == "北段" and r["发生金额"] == 20
        for r in trace["结算台账"])

    # 乙仍按独立授权接办南段费用。
    entry, msg = budget.run_action(
        south["id"], "核销签发", context={"operator": "乙", "amount": 80})
    assert entry is not None, msg
    assert entry["施工段"] == "南段"


def test_merge_never_transfers_south_permission():
    merge_north_and_south()
    budget = SERVICES["budget"]
    south = budgets()["BUDG-K5-080"]
    # 仅凭新方案编号，甲不能用北段授权单办南段。
    result, msg = budget.run_action(
        south["id"], "核销签发",
        context={"operator": "甲", "amount": 80, "authorization": "AUTH-N-001"})
    assert result is None and ("范围" in msg or "不一致" in msg)
    # 北段核销生效后仍能回查原授权及支出范围。
    north = budgets()["BUDG-K5-120"]
    entry, msg = budget.run_action(
        north["id"], "核销签发", context={"operator": "甲", "amount": 120})
    assert entry is not None, msg
    trace = budget.trace(budget.get_entry(north["id"]))
    assert trace["授权范围"]["施工段"] == "北段"
    assert trace["核销凭据"]


def test_unauthorized_amount_not_marked_written():
    budget = SERVICES["budget"]
    north = budgets()["BUDG-K5-120"]
    result, msg = budget.run_action(
        north["id"], "发起核销", context={"operator": "甲", "amount": 999})
    assert result is None and "超过授权余额" in msg
    assert north["核销状态"] != "已核销"
    # 部分核销不允许：金额必须等于台账发生金额。
    result, msg = budget.run_action(
        north["id"], "发起核销", context={"operator": "甲", "amount": 60})
    assert result is None and "不能只核销一部分" in msg
    # 南段 80 元只有乙有授权，甲连提交都不能成功。
    south = budgets()["BUDG-K5-080"]
    result, msg = budget.run_action(
        south["id"], "发起核销", context={"operator": "甲", "amount": 40})
    assert result is None and ("南段" in msg or "不能只核销一部分" in msg)
    # 乙也不能用北段授权单核销南段。
    result, msg = budget.run_action(
        south["id"], "发起核销",
        context={"operator": "乙", "amount": 80, "authorization": "AUTH-N-002"})
    assert result is None and ("范围" in msg or "不一致" in msg)


def test_signer_queue_requires_handover():
    budget = SERVICES["budget"]
    north = budgets()["BUDG-K5-120"]
    # 120 元在甲队列等待签发，乙不能直接顶替，也不能重复把同一笔再排进自己队列。
    result, msg = budget.run_action(
        north["id"], "核销签发", context={"operator": "乙", "amount": 120})
    assert result is None and "交班签收" in msg
    result, msg = budget.run_action(
        north["id"], "发起核销", context={"operator": "乙", "amount": 120})
    assert result is None and "交班签收" in msg
    # 交班签收后，乙用自己的独立授权（AUTH-N-002）签发。
    entry, msg = budget.run_action(
        north["id"], "交班签收", context={"operator": "乙", "batch": "BATCH-K5-01"})
    assert entry is not None, msg
    entry, msg = budget.run_action(
        north["id"], "核销签发", context={"operator": "乙", "amount": 120})
    assert entry is not None, msg
    assert entry["授权单号"] == "AUTH-N-002"
