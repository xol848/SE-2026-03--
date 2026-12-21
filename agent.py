# -*- coding: utf-8 -*-
"""复诊事项协同办理智能体核心。

负责：
1. 理解老年用户口语化、不完整、分多次表达的复诊需求（规则引擎 + 关键词/正则）；
2. 主动一次一问地补齐缺失信息；
3. 将需求拆解为办理计划并调用四个模拟工具；
4. 关键操作前取得用户确认；
5. 处理无号、时间冲突、信息不完整、工具失败、中途变更、取消等异常；
6. 守住服务边界（不提供诊断/用药建议，遇紧急情况提示急救）。

会话状态存于实例中，Web 层按 session_id 隔离不同浏览器会话。
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from tools import (
    ALL_DEPARTMENTS,
    HOSPITALS,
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

# ---------------------------------------------------------------------------
# 意图与服务边界关键词
# ---------------------------------------------------------------------------

EMERGENCY_WORDS = ["胸痛", "胸口", "心口", "心梗", "胸闷", "呼吸困难", "喘不上气", "大出血",
                   "昏迷", "晕倒", "晕过去", "急救", "心脏骤停", "意识不清", "中风",
                   "严重外伤", "吐血", "剧烈疼痛"]

MEDICAL_WORDS = ["诊断", "是什么病", "什么病", "吃药", "药量", "剂量", "处方",
                 "吃什么药", "买药", "检查结果怎么看", "化验单", "该不该做手术",
                 "严不严重", "能治好吗", "偏方", "推荐药", "用药"]


def _is_emergency(text: str) -> bool:
    return any(w in text for w in EMERGENCY_WORDS)


def _is_medical(text: str) -> bool:
    return any(w in text for w in MEDICAL_WORDS)


# ---------------------------------------------------------------------------
# 槽位解析
# ---------------------------------------------------------------------------

WEEKDAY_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "七": 6}

# 医院别名 -> 标准名
HOSPITAL_ALIASES = {
    "市中心医院": "市中心医院", "中心医院": "市中心医院",
    "第一人民医院": "第一人民医院", "人民医院": "第一人民医院", "一院": "第一人民医院",
    "仁爱中医院": "仁爱中医院", "中医院": "仁爱中医院", "仁爱医院": "仁爱中医院",
}

DEPT_ALIASES = {
    "心内科": "心内科", "心脏科": "心内科", "心血管": "心内科",
    "骨科": "骨科", "内分泌科": "内分泌科", "内分泌": "内分泌科", "糖尿病科": "内分泌科",
    "眼科": "眼科", "呼吸科": "呼吸科", "神经内科": "神经内科", "神经科": "神经内科",
}


def parse_hospital(text: str):
    """从文本中识别医院，返回标准名或 None。"""
    for alias, std in HOSPITAL_ALIASES.items():
        if alias in text:
            return std
    return None


def parse_department(text: str):
    """从文本中识别科室，返回标准名或 None。"""
    for alias, std in DEPT_ALIASES.items():
        if alias in text:
            return std
    return None


def parse_date(text: str, today: date):
    """解析中文/数字日期，返回 date 或 None。"""
    text = text.replace("星期", "周").replace("礼拜", "周")

    # 绝对日期：2026年12月25日 / 2026-12-25 / 12月25日 / 12月25号 / 12-25
    m = re.search(r"(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})", text)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?", text)
    if m:
        mm, dd = int(m.group(1)), int(m.group(2))
        d = _safe_date(today.year, mm, dd)
        if d and d < today:
            d = _safe_date(today.year + 1, mm, dd)
        return d

    if "大后天" in text:
        return today + timedelta(days=3)
    if "后天" in text:
        return today + timedelta(days=2)
    if "明天" in text or "明日" in text:
        return today + timedelta(days=1)
    if "今天" in text or "今日" in text:
        return today

    # 周X / 这周X / 下周X / 下下周X
    m = re.search(r"(下下周|下周|这周|本周|周|星期)([一二三四五六日天七])", text)
    if m:
        prefix, wd = m.group(1), m.group(2)
        target = WEEKDAY_MAP.get(wd)
        if target is None:
            return None
        delta = (target - today.weekday()) % 7
        if prefix == "下下周":
            delta += 14
        elif prefix == "下周":
            delta += 7
        # “周X”“这周X”“本周X”：取本周最近一次（含今天）
        return today + timedelta(days=delta)
    return None


def _safe_date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_yes_no(text: str):
    """解析是/否，返回 True / False / None。"""
    if any(w in text for w in ["不用", "不需要", "不必", "不要", "否", "算了", "不用了"]):
        return False
    if any(w in text for w in ["需要", "要", "是的", "是", "好", "可以", "行", "接受", "陪同"]):
        return True
    return None


def parse_family_name(text: str):
    """解析家属称呼。"""
    for name in ["女儿", "儿子", "老伴", "老伴儿", "爱人", "孙子", "孙女", "女婿", "儿媳", "妹妹", "弟弟", "姐姐", "哥哥"]:
        if name in text:
            return name
    return None


# ---------------------------------------------------------------------------
# 智能体
# ---------------------------------------------------------------------------

REQUIRED_SLOTS = ["hospital", "department", "visit_date", "accept_other",
                  "family_accompany", "travel_reminder", "notify_family"]

QUESTION = {
    "hospital": "您好，我是您的复诊小助手。您要去哪家医院复诊呢？",
    "department": "您要看哪个科室呢？",
    "visit_date": "您希望哪天去复诊呢？（可以说“明天”“下周三”，或具体日期）",
    "accept_other": "如果那天没有号，可以接受换到其他日期吗？",
    "family_accompany": "这次复诊需要家属陪同吗？",
    "travel_reminder": "需要出发前的出行提醒吗？",
    "notify_family": "需要通知家属吗？",
    "family_name": "要通知哪一位家属呢？（例如：女儿、儿子、老伴）",
}

YES_NO_OPTIONS = [("是", "是"), ("否", "否")]

HOSPITAL_OPTIONS = [(h, h) for h in HOSPITALS.keys()]
DEPT_OPTIONS = [(d, d) for d in ALL_DEPARTMENTS]


class AgentReply:
    """智能体一次回复。"""

    def __init__(self, message: str, options=None, card=None, stage: str = ""):
        self.message = message
        self.options = options or []
        self.card = card
        self.stage = stage

    def to_dict(self) -> dict:
        return {"message": self.message, "options": self.options,
                "card": self.card, "stage": self.stage}


class FollowUpAgent:
    def __init__(self, today: date | None = None):
        self.today = today or date.today()
        self.reset()

    def reset(self):
        self.slots = {k: None for k in REQUIRED_SLOTS}
        self.slots["visit_time"] = None
        self.slots["family_name"] = None
        self.slots["transport"] = "地铁"
        self._pending = list(REQUIRED_SLOTS)  # 待补充信息队列
        self.plan = None
        self.stage = "greeting"

    # ------------------------------------------------------------------
    # 对外入口
    # ------------------------------------------------------------------

    def respond(self, user_text: str) -> AgentReply:
        text = (user_text or "").strip()
        if not text:
            return AgentReply(self._current_question(), self._current_options(), stage=self.stage)

        # 服务边界：紧急情况
        if _is_emergency(text):
            self.stage = "emergency"
            return AgentReply(
                "您描述的情况可能比较紧急，请立即拨打 120 急救电话，或让身边的人马上送您到最近的医院急诊。我这边先不继续办理普通复诊预约了。",
                stage="emergency")

        # 服务边界：医疗诊断/用药
        if _is_medical(text):
            return AgentReply(
                "抱歉，我只负责帮您办理复诊相关的事务。诊断、用药、检查结果解读这些需要由医生来完成，建议您当面咨询医生或拨打医院电话。",
                stage=self.stage)

        # 全局取消
        if text in ("取消", "不办了", "算了，不去了", "取消办理") or text == "取消":
            self.reset()
            return AgentReply("好的，已为您取消本次办理。您可以随时重新开始，例如说“我想去复诊”。",
                              stage="greeting")

        # 全局帮助
        if text in ("帮助", "人工", "人工客服", "转人工"):
            return AgentReply("您可以拨打 12320 卫生热线，或到医院导诊台咨询人工服务。需要我继续帮您办理复诊吗？",
                              options=[("继续办理", "继续办理"), ("取消", "取消")], stage=self.stage)

        # 中途修改：换医院 / 换日期 / 换时间
        if self.stage in ("pick_time", "confirm_plan", "done") and ("换医院" in text or "改医院" in text or "换个医院" in text):
            self.slots["hospital"] = None
            self.slots["visit_time"] = None
            self.stage = "ask_hospital"
            return AgentReply("好的，我们重新选一下医院。您要去哪家医院复诊呢？",
                              options=list(HOSPITAL_OPTIONS), stage=self.stage)

        if self.stage in ("pick_time", "confirm_plan", "done") and ("换日期" in text or "改日期" in text or "换个时间" in text or "改时间" in text or "换时间" in text):
            self.slots["visit_date"] = None
            self.slots["visit_time"] = None
            self.stage = "ask_date"
            return AgentReply("好的，我们重新选一下日期。您希望哪天去复诊呢？", stage=self.stage)

        # 按阶段处理
        if self.stage == "greeting" or self.stage.startswith("ask_"):
            return self._handle_collecting(text)
        if self.stage in ("pick_time", "pick_alt_date"):
            return self._handle_pick_time(text)
        if self.stage == "confirm_plan":
            return self._handle_confirm(text)
        if self.stage == "done":
            return self._handle_done(text)
        if self.stage == "emergency":
            return self._handle_done(text)

        # 兜底
        return AgentReply(self._current_question(), self._current_options(), stage=self.stage)

    # ------------------------------------------------------------------
    # 信息收集阶段
    # ------------------------------------------------------------------

    def _current_slot(self):
        # 若已收集完必填项，且需要通知家属但家属称呼未填，则追问家属称呼
        if not self._pending:
            if self.slots["notify_family"] and not self.slots["family_name"]:
                return "family_name"
            return None
        return self._pending[0]

    def _current_question(self) -> str:
        slot = self._current_slot()
        if slot is None:
            return ""
        return QUESTION[slot]

    def _current_options(self):
        slot = self._current_slot()
        if slot == "hospital":
            return list(HOSPITAL_OPTIONS)
        if slot == "department":
            return list(DEPT_OPTIONS)
        if slot in ("accept_other", "family_accompany", "travel_reminder", "notify_family"):
            return list(YES_NO_OPTIONS)
        return []

    def _handle_collecting(self, text: str) -> AgentReply:
        slot = self._current_slot()
        if slot is None:
            # 必填信息已齐，进入计划生成
            return self._build_plan()

        filled = self._fill_slot(slot, text)
        if not filled:
            # 信息仍不完整：说明原因并继续追问（不终止对话）
            hint = {"hospital": "请告诉我医院名称，例如“市中心医院”。",
                    "department": "请告诉我科室名称，例如“心内科”。",
                    "visit_date": "我没能识别这个日期，请再说一遍，例如“下周三”或“12月25日”。",
                    "accept_other": "请您用“是”或“否”回答。",
                    "family_accompany": "请您用“是”或“否”回答。",
                    "travel_reminder": "请您用“是”或“否”回答。",
                    "notify_family": "请您用“是”或“否”回答。",
                    "family_name": "请告诉我称呼，例如“女儿”或“老伴”。"}.get(slot, "")
            return AgentReply(f"{hint} {self._current_question()}", self._current_options(), stage=self.stage)

        # 填好后判断是否全部齐了
        if self._current_slot() is None:
            return self._build_plan()
        return AgentReply(self._current_question(), self._current_options(), stage=self.stage)

    def _fill_slot(self, slot: str, text: str) -> bool:
        if slot == "hospital":
            h = parse_hospital(text)
            if h:
                self.slots["hospital"] = h
                self._pending.pop(0)
                self.stage = "ask_department"
                return True
            return False
        if slot == "department":
            d = parse_department(text)
            if d:
                self.slots["department"] = d
                self._pending.pop(0)
                self.stage = "ask_date"
                return True
            return False
        if slot == "visit_date":
            d = parse_date(text, self.today)
            if d:
                self.slots["visit_date"] = d
                self._pending.pop(0)
                self.stage = "ask_accept_other"
                return True
            return False
        if slot in ("accept_other", "family_accompany", "travel_reminder", "notify_family"):
            v = parse_yes_no(text)
            if v is None:
                return False
            self.slots[slot] = v
            self._pending.pop(0)
            self.stage = "ask_" + self._current_slot() if self._current_slot() else "planning"
            return True
        if slot == "family_name":
            n = parse_family_name(text)
            if n:
                self.slots["family_name"] = n
                self.stage = "planning"
                return True
            return False
        return False

    # ------------------------------------------------------------------
    # 计划生成
    # ------------------------------------------------------------------

    def _build_plan(self) -> AgentReply:
        h, dept = self.slots["hospital"], self.slots["department"]
        d = self.slots["visit_date"]

        try:
            slots = query_available_slots(h, dept, d)
        except ToolError as e:
            # 工具调用失败：说明原因并提供方案，不终止对话
            self.stage = "ask_date"
            return AgentReply(f"查询预约时出了点问题（{e}）。我们换个日期试试：您希望哪天去复诊呢？",
                              stage=self.stage)

        if not slots:
            # 异常：指定日期无号 -> 建议可选日期
            alts = suggest_alternative_dates(h, dept, d)
            self.stage = "pick_alt_date"
            lines = [f"{d.month}月{d.day}日（{_weekday_cn(d)}）暂时没有可预约的号源。"]
            if alts:
                lines.append("以下日期还有号，您可以选一个：")
            opts = []
            for a in alts:
                label = f"{a['date'][5:].replace('-', '月')}日（{a['weekday']}）"
                opts.append((a["date"], label))
            return AgentReply("\n".join(lines), options=opts, stage=self.stage)

        # 有号 -> 进入选时段
        self._available_slots = slots
        self.stage = "pick_time"
        labels = [f"{t}" for t in slots]
        return AgentReply(
            f"{d.month}月{d.day}日（{_weekday_cn(d)}）在「{h}·{dept}」有以下时段可预约，请点击选择：",
            options=list(zip(slots, labels)), stage="pick_time")

    # ------------------------------------------------------------------
    # 选时段
    # ------------------------------------------------------------------

    def _handle_pick_time(self, text: str) -> AgentReply:
        # “无号”异常后的备选日期选择
        if self.stage == "pick_alt_date":
            alt = self._match_alt_date(text) or parse_date(text, self.today)
            if alt:
                self.slots["visit_date"] = alt
                self.stage = "pick_time"
                return self._build_plan()
            return AgentReply("请点击上面提供的可选日期之一，或直接说一个日期（如“明天”）。",
                              stage="pick_alt_date")

        # 判断是否选了一个有效时段
        time = _parse_time_slot(text)
        if time and time in getattr(self, "_available_slots", []):
            self.slots["visit_time"] = time
            # 异常：日程冲突
            if has_time_conflict(self.slots["visit_date"], time):
                conflict = query_user_schedule(self.slots["visit_date"])
                title = conflict[0]["title"] if conflict else "已有安排"
                others = [s for s in self._available_slots if s != time]
                return AgentReply(
                    f"{time} 您已经有「{title}」的日程，和复诊时间冲突了。请换一个时段：",
                    options=list(zip(others, others)), stage="pick_time")
            return self._confirm_plan_reply()
        return AgentReply("请点击上面列出的时段之一（例如“08:30”）。",
                          options=list(zip(self._available_slots, self._available_slots)), stage="pick_time")

    def _match_alt_date(self, text: str):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None

    def _confirm_plan_reply(self) -> AgentReply:
        self.stage = "confirm_plan"
        self.plan = self._make_plan()
        lines = [
            "下面是您的复诊办理计划，请确认：",
            f"· 医院科室：{self.plan['hospital']} · {self.plan['department']}",
            f"· 复诊时间：{self.plan['date_cn']} {self.plan['visit_time']}",
            f"· 建议出发：{self.plan['travel']['departure_time']}（{self.plan['transport']}）",
            f"· 是否通知家属：{'是（通知' + self.plan['family_name'] + '）' if self.plan['notify_family'] else '否'}",
        ]
        lines.append("确认后我将为您：提交预约、创建提醒" + ("、通知家属" if self.plan["notify_family"] else "") + "。")
        return AgentReply("\n".join(lines),
                          options=[("确认办理", "确认办理"), ("修改计划", "修改计划")],
                          stage="confirm_plan")

    def _make_plan(self) -> dict:
        d = self.slots["visit_date"]
        t = self.slots["visit_time"]
        travel = plan_travel(t, self.slots["transport"])
        return {
            "hospital": self.slots["hospital"],
            "department": self.slots["department"],
            "date": d.isoformat(),
            "date_cn": f"{d.month}月{d.day}日（{_weekday_cn(d)}）",
            "visit_time": t,
            "transport": self.slots["transport"],
            "travel": travel,
            "materials": build_material_list(self.slots["department"]),
            "accept_other": self.slots["accept_other"],
            "family_accompany": self.slots["family_accompany"],
            "travel_reminder": self.slots["travel_reminder"],
            "notify_family": self.slots["notify_family"],
            "family_name": self.slots["family_name"],
        }

    # ------------------------------------------------------------------
    # 确认执行
    # ------------------------------------------------------------------

    def _handle_confirm(self, text: str) -> AgentReply:
        if text in ("确认办理", "确认", "好的，办理", "办理"):
            return self._execute()
        if text in ("修改计划", "修改", "重新安排"):
            self.reset()
            return AgentReply("好的，我们重新开始。您要去哪家医院复诊呢？",
                              options=list(HOSPITAL_OPTIONS), stage="ask_hospital")
        return AgentReply("请点击“确认办理”或“修改计划”。",
                          options=[("确认办理", "确认办理"), ("修改计划", "修改计划")],
                          stage="confirm_plan")

    def _execute(self) -> AgentReply:
        p = self.plan
        # 依次调用工具（真实生成参数并接收结果）
        reminders = []
        if p["travel_reminder"]:
            reminders.append(create_reminder("出发提醒", self.slots["visit_date"],
                                             p["travel"]["departure_time"], note="准备出发去复诊"))
        reminders.append(create_reminder("复诊提醒", self.slots["visit_date"], p["visit_time"],
                                         note=f"{p['hospital']}·{p['department']}"))

        family = None
        if p["notify_family"]:
            family = notify_family(p["family_name"],
                                   f"您家属已预约 {p['date_cn']} {p['visit_time']} 到「{p['hospital']}·{p['department']}」复诊，"
                                   f"{'需要您陪同。' if p['family_accompany'] else ''}")

        self.stage = "done"
        card = {
            "预约时间": f"{p['date_cn']} {p['visit_time']}",
            "医院科室": f"{p['hospital']} · {p['department']}",
            "所需材料": "、".join(p["materials"]),
            "建议出发时间": p["travel"]["departure_time"],
            "家属通知状态": family["status"] if family else "未通知",
            "提醒": [r["title"] + " " + r["time"] for r in reminders],
        }
        msg = "已为您办理完成！下面是本次复诊的事项卡片："
        return AgentReply(msg, options=[("重新办理", "重新办理")], card=card, stage="done")

    def _handle_done(self, text: str) -> AgentReply:
        if text in ("重新办理", "再来一次", "再办一个"):
            self.reset()
            return AgentReply("好的，我们重新开始。您要去哪家医院复诊呢？",
                              options=list(HOSPITAL_OPTIONS), stage="ask_hospital")
        return AgentReply("您可以点击“重新办理”开始新的复诊安排。",
                          options=[("重新办理", "重新办理")], stage="done")


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _weekday_cn(d: date) -> str:
    return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]


def _parse_time_slot(text: str):
    """从文本中提取 HH:MM 时段。"""
    m = re.search(r"(\d{1,2}):(\d{2})", text)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return f"{hh:02d}:{mm:02d}"
    return None
