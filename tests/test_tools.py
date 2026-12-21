# -*- coding: utf-8 -*-
"""模拟工具层测试：正常与异常用例。"""
from datetime import date

import pytest

from tools import (
    ToolError,
    build_material_list,
    create_reminder,
    has_time_conflict,
    notify_family,
    plan_travel,
    query_available_slots,
    query_user_schedule,
    suggest_alternative_dates,
)

MONDAY = date(2026, 12, 21)   # 周一
THURSDAY = date(2026, 12, 24)  # 周四
SATURDAY = date(2026, 12, 26)  # 周六


class TestQueryAvailableSlots:
    def test_weekday_full_slots(self):
        slots = query_available_slots("市中心医院", "心内科", MONDAY)
        assert slots == ["08:30", "09:30", "10:30", "14:00", "15:00", "16:00"]

    def test_weekend_no_slots(self):
        assert query_available_slots("市中心医院", "心内科", SATURDAY) == []

    def test_thursday_morning_only(self):
        slots = query_available_slots("市中心医院", "心内科", THURSDAY)
        assert slots == ["08:30", "09:30", "10:30"]

    def test_unknown_hospital_raises(self):
        with pytest.raises(ToolError):
            query_available_slots("不存在医院", "心内科", MONDAY)

    def test_unknown_department_raises(self):
        with pytest.raises(ToolError):
            query_available_slots("市中心医院", "不存在科室", MONDAY)


class TestSchedule:
    def test_query_fixed_schedule(self):
        events = query_user_schedule(THURSDAY)
        assert events == [{"time": "10:30", "title": "社区体检", "date": "2026-12-24"}]

    def test_no_schedule_on_other_days(self):
        assert query_user_schedule(MONDAY) == []

    def test_conflict_detected(self):
        assert has_time_conflict(THURSDAY, "10:30") is True
        assert has_time_conflict(THURSDAY, "08:30") is False

    def test_create_reminder(self):
        r = create_reminder("复诊提醒", MONDAY, "08:30", note="复诊")
        assert r["id"] == "RM-20261221-0830"
        assert r["title"] == "复诊提醒"


class TestTravel:
    def test_plan_travel_metro(self):
        r = plan_travel("10:30", "地铁")
        assert r["departure_time"] == "09:30"  # 45+15=60 分钟前
        assert r["transport"] == "地铁"

    def test_plan_travel_unknown_transport(self):
        with pytest.raises(ToolError):
            plan_travel("10:30", "火箭")


class TestFamilyNotification:
    def test_notify_success(self):
        r = notify_family("女儿", "已预约复诊")
        assert r["status"] == "已发送"
        assert r["member"] == "女儿"

    def test_notify_empty_member_raises(self):
        with pytest.raises(ToolError):
            notify_family("", "消息")


class TestMaterialList:
    def test_material_contains_base_and_dept(self):
        m = build_material_list("心内科")
        assert "身份证" in m
        assert "医保卡/就诊卡" in m
        assert any("心电图" in x for x in m)


class TestSuggestAlternative:
    def test_suggest_skips_weekend(self):
        alts = suggest_alternative_dates("市中心医院", "心内科", SATURDAY, days=3)
        # 周六之后：周日无号，周一/周二/周三有号
        assert [a["date"] for a in alts] == ["2026-12-28", "2026-12-29", "2026-12-30"]
