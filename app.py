# -*- coding: utf-8 -*-
"""Flask Web 服务入口。

提供：
- GET  /          适老化聊天界面
- POST /api/chat  处理一条用户输入，返回智能体回复
- POST /api/reset 重置某个会话
"""
from __future__ import annotations

import uuid

from flask import Flask, jsonify, render_template, request

from agent import FollowUpAgent

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

# 会话隔离：session_id -> FollowUpAgent 实例（演示用内存存储）
SESSIONS: dict[str, FollowUpAgent] = {}


def _get_or_create_agent(session_id: str) -> tuple[str, FollowUpAgent]:
    if not session_id or session_id not in SESSIONS:
        session_id = session_id or uuid.uuid4().hex
        SESSIONS[session_id] = FollowUpAgent()
    return session_id, SESSIONS[session_id]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(force=True, silent=True) or {}
    session_id, agent = _get_or_create_agent(data.get("session_id", ""))
    message = data.get("message", "")
    reply = agent.respond(message)
    return jsonify({"session_id": session_id, **reply.to_dict()})


@app.route("/api/reset", methods=["POST"])
def reset():
    data = request.get_json(force=True, silent=True) or {}
    session_id, agent = _get_or_create_agent(data.get("session_id", ""))
    agent.reset()
    reply = agent.respond("")
    return jsonify({"session_id": session_id, **reply.to_dict()})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
