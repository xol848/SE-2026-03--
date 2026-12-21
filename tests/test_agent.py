# -*- coding: utf-8 -*-
"""智能体核心测试：完整办理流程 + 异常路径 + 服务边界。"""
from datetime import date

from agent import FollowUpAgent, parse_date, parse_hospital, parse_department, parse_yes_no

TODAY = date(2026, 12, 21)  # 周一


def new_agent():
    return FollowUpAgent(today=TODAY)


def fill_info(a, hospital="市中心医院", dept="心内科", date_text="下周三", notify=True):
    """填满全部必填信息，最后一个回复触发计划生成。"""
    a.respond(hospital)
    a.respond(dept)
    a.respond(date_text)
    a.respond("是")   # accept_other
    a.respond("是")   # family_accompany
    a.respond("是")   # travel_reminder
    a.respond("是")   # notify_family
    if notify:
        return a.respond("女儿")
    return None


class TestParse:
    def test_parse_hospital_alias(self):
        assert parse_hospital("我去人民医院看病") == "第一人民医院"
        assert parse_hospital("市中心医院") == "市中心医院"

    def test_parse_department(self):
        assert parse_department("挂心内科") == "心内科"
        assert parse_department("看骨科") == "骨科"

    def test_parse_date_relative(self):
        assert parse_date("明天", TODAY) == date(2026, 12, 22)
        assert parse_date("后天", TODAY) == date(2026, 12, 23)
        assert parse_date("下周三", TODAY) == date(2026, 12, 30)
        assert parse_date("周六", TODAY) == date(2026, 12, 26)

    def test_parse_date_absolute(self):
        assert parse_date("12月25日", TODAY) == date(2026, 12, 25)
        assert parse_date("2026年12月28日", TODAY) == date(2026, 12, 28)

    def test_parse_yes_no(self):
        assert parse_yes_no("需要") is True
        assert parse_yes_no("是") is True
        assert parse_yes_no("不用") is False
        assert parse_yes_no("否") is False
        assert parse_yes_no("随便") is None


class TestHappyPath:
    def test_full_flow_ends_with_card(self):
        a = new_agent()
        r = a.respond("我想去市中心医院复诊")
        assert r.stage == "ask_department"
        r = a.respond("心内科")
        assert r.stage == "ask_date"
        r = a.respond("下周三")
        assert r.stage == "ask_accept_other"
        a.respond("是")
        a.respond("是")
        a.respond("是")
        a.respond("是")
        r = a.respond("女儿")
        assert r.stage == "pick_time"
        r = a.respond("08:30")
        assert r.stage == "confirm_plan"
        r = a.respond("确认办理")
        assert r.stage == "done"
        assert r.card is not None
        assert "市中心医院" in r.card["医院科室"]
        assert "心内科" in r.card["医院科室"]
        assert r.card["家属通知状态"] == "已发送"
        assert "身份证" in r.card["所需材料"]


class TestExceptions:
    def test_no_slot_weekend_suggests_alternatives(self):
        a = new_agent()
        r = fill_info(a, date_text="周六")  # 最后一步触发计划生成 -> 无号
        assert r.stage == "pick_alt_date"
        assert "没有可预约" in r.message
        assert len(r.options) >= 1

    def test_schedule_conflict(self):
        a = new_agent()
        r = fill_info(a, date_text="周四")  # 周四有号，但 10:30 与社区体检冲突
        assert r.stage == "pick_time"
        r2 = a.respond("10:30")
        assert "冲突" in r2.message
        assert r2.stage == "pick_time"

    def test_incomplete_date_keeps_asking(self):
        a = new_agent()
        a.respond("市中心医院")
        a.respond("心内科")
        r = a.respond("随便哪天")
        assert r.stage == "ask_date"
        assert "日期" in r.message

    def test_cancel_resets(self):
        a = new_agent()
        a.respond("市中心医院")
        r = a.respond("取消")
        assert r.stage == "greeting"
        assert a.slots["hospital"] is None

    def test_change_hospital_midway(self):
        a = new_agent()
        fill_info(a)
        a.respond("08:30")  # 进入确认阶段
        r = a.respond("换医院")
        assert r.stage == "ask_hospital"
        assert a.slots["hospital"] is None


class TestServiceBoundary:
    def test_emergency_advises_120(self):
        a = new_agent()
        r = a.respond("我胸口疼得厉害")
        assert r.stage == "emergency"
        assert "120" in r.message

    def test_medical_question_refused(self):
        a = new_agent()
        r = a.respond("我该吃什么药好")
        assert "医生" in r.message
        assert a.slots["hospital"] is None  # 未进入预约流程
