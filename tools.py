# -*- coding: utf-8 -*-
"""模拟工具层：预约查询、日程管理、出行规划、家属通知。

本项目的四个模拟工具均为本地实现，不连接真实医院、地图、短信平台，
用于演示智能体“生成参数 -> 调用工具 -> 接收执行结果”的完整闭环。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

# ---------------------------------------------------------------------------
# 模拟数据
# ---------------------------------------------------------------------------

# 医院 -> 可就诊科室
HOSPITALS: dict[str, list[str]] = {
    "市中心医院": ["心内科", "骨科", "内分泌科", "眼科", "呼吸科", "神经内科"],
    "第一人民医院": ["心内科", "骨科", "内分泌科", "眼科", "呼吸科", "神经内科"],
    "仁爱中医院": ["心内科", "骨科", "内分泌科", "眼科", "呼吸科", "针灸科"],
}

ALL_DEPARTMENTS = ["心内科", "骨科", "内分泌科", "眼科", "呼吸科", "神经内科"]

# 号源规则（按星期几区分，用于制造“无号”和“部分时段”异常场景）
# 周一(0)/周三(2)/周五(4)：全天有号；周二(1)/周四(3)：仅上午有号；周末(5,6)：无号
WEEKDAY_FULL = {0, 2, 4}
WEEKDAY_MORNING = {1, 3}

FULL_SLOTS = ["08:30", "09:30", "10:30", "14:00", "15:00", "16:00"]
MORNING_SLOTS = ["08:30", "09:30", "10:30"]

# 基础材料 + 各科室专属材料
BASE_MATERIALS = ["身份证", "医保卡/就诊卡", "既往病历本"]
DEPT_MATERIALS: dict[str, list[str]] = {
    "心内科": ["近期心电图报告", "血压/心率记录", "正在服用的药物清单"],
    "骨科": ["X光/CT/磁共振片及报告", "出院小结（如有）"],
    "内分泌科": ["近期血糖/糖化血红蛋白记录", "正在使用的降糖药/胰岛素"],
    "眼科": ["近期视力/眼压检查单", "在用眼药水"],
    "呼吸科": ["近期胸片/肺功能报告", "在用的吸入剂"],
    "神经内科": ["头颅CT/磁共振片及报告", "在服药物清单"],
}

# 出行方式 -> (预计耗时分钟, 提前缓冲分钟)
TRANSPORT = {
    "地铁": (45, 15),
    "公交": (60, 20),
    "打车": (30, 15),
}

# 用户已有的模拟日程（按星期几固定的规律性安排，用于制造“日程冲突”异常）
# 周四 10:30 社区体检；周二 09:30 老年大学书法课
FIXED_SCHEDULE = {
    3: {"time": "10:30", "title": "社区体检"},
    1: {"time": "09:30", "title": "老年大学书法课"},
}


class ToolError(Exception):
    """模拟工具调用失败。用于演示“工具调用失败”异常处理。"""


def _weekday_cn(d: date) -> str:
    return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]


# ---------------------------------------------------------------------------
# 工具1：预约查询工具
# ---------------------------------------------------------------------------

def query_available_slots(hospital: str, department: str, on_date: date) -> list[str]:
    """查询指定医院、科室、日期是否存在可预约时段。返回空列表表示无号。"""
    if hospital not in HOSPITALS:
        raise ToolError(f"未查询到医院「{hospital}」")
    if department not in HOSPITALS[hospital]:
        raise ToolError(f"「{hospital}」暂无科室「{department}」")
    wd = on_date.weekday()
    if wd in WEEKDAY_FULL:
        return list(FULL_SLOTS)
    if wd in WEEKDAY_MORNING:
        return list(MORNING_SLOTS)
    return []


def suggest_alternative_dates(hospital: str, department: str, from_date: date, days: int = 3) -> list[dict]:
    """在 from_date 之后寻找有号的日期，用于“无号”时提供可选方案。"""
    result = []
    d = from_date + timedelta(days=1)
    while len(result) < days and (d - from_date).days <= 7:
        try:
            slots = query_available_slots(hospital, department, d)
        except ToolError:
            slots = []
        if slots:
            result.append({"date": d.isoformat(), "weekday": _weekday_cn(d), "slots": slots})
        d += timedelta(days=1)
    return result


# ---------------------------------------------------------------------------
# 工具2：日程管理工具（查询已有日程 + 创建提醒）
# ---------------------------------------------------------------------------

def query_user_schedule(on_date: date) -> list[dict]:
    """查询用户某天已有的日程。返回 [{"time","title","date"}]。"""
    events = []
    fixed = FIXED_SCHEDULE.get(on_date.weekday())
    if fixed:
        events.append({"time": fixed["time"], "title": fixed["title"], "date": on_date.isoformat()})
    return events


def has_time_conflict(on_date: date, time_slot: str) -> bool:
    """判断某天某时段是否与用户已有日程冲突（精确到时段）。"""
    return any(e["time"] == time_slot for e in query_user_schedule(on_date))


def create_reminder(title: str, on_date: date, time_slot: str, note: str = "") -> dict:
    """创建复诊/出发提醒，返回提醒对象。"""
    reminder_id = f"RM-{on_date.strftime('%Y%m%d')}-{time_slot.replace(':', '')}"
    return {
        "id": reminder_id,
        "title": title,
        "date": on_date.isoformat(),
        "time": time_slot,
        "note": note,
    }


# ---------------------------------------------------------------------------
# 工具3：出行规划工具
# ---------------------------------------------------------------------------

def plan_travel(appointment_time: str, transport: str = "地铁") -> dict:
    """根据预约时间和交通方式，计算建议出发时间。"""
    if transport not in TRANSPORT:
        raise ToolError(f"暂不支持交通方式「{transport}」")
    duration, buffer = TRANSPORT[transport]
    apt = datetime.strptime(appointment_time, "%H:%M")
    depart = apt - timedelta(minutes=duration + buffer)
    return {
        "transport": transport,
        "appointment_time": appointment_time,
        "departure_time": depart.strftime("%H:%M"),
        "travel_minutes": duration,
        "buffer_minutes": buffer,
        "suggestion": f"建议 {depart.strftime('%H:%M')} 出发，{transport}约{duration}分钟，提前{buffer}分钟到院取号。",
    }


# ---------------------------------------------------------------------------
# 工具4：家属通知工具
# ---------------------------------------------------------------------------

def notify_family(member: str, message: str) -> dict:
    """向模拟家属账号发送通知，返回发送状态。"""
    if not member:
        raise ToolError("家属称呼为空，无法发送通知")
    return {
        "status": "已发送",
        "member": member,
        "message": message,
        "sent_at": datetime.now().strftime("%H:%M"),
    }


# ---------------------------------------------------------------------------
# 工具5：材料清单生成
# ---------------------------------------------------------------------------

def build_material_list(department: str) -> list[str]:
    """根据科室生成复诊材料清单。"""
    return list(BASE_MATERIALS) + list(DEPT_MATERIALS.get(department, []))
