// 复诊小助手前端逻辑：会话管理、消息渲染、选项按钮、事项卡片、语音朗读
(function () {
  "use strict";

  var chatEl = document.getElementById("chat");
  var inputEl = document.getElementById("input");
  var sendBtn = document.getElementById("sendBtn");
  var voiceBtn = document.getElementById("voiceBtn");
  var speakBtn = document.getElementById("speakBtn");
  var resetBtn = document.getElementById("resetBtn");
  var cardWrap = document.getElementById("cardWrap");
  var cardEl = document.getElementById("resultCard");

  var sessionId = localStorage.getItem("fufu_session") || "";
  var lastAssistantText = "";
  var voiceSamples = [
    "我想去市中心医院复诊",
    "我下周想去医院复诊，帮我安排一下，出发前提醒我，并告诉女儿",
  ];
  var voiceIndex = 0;

  function appendMessage(text, who) {
    var div = document.createElement("div");
    div.className = "msg " + who;
    div.textContent = text;
    chatEl.appendChild(div);
    chatEl.scrollTop = chatEl.scrollHeight;
    if (who === "assistant") lastAssistantText = text;
  }

  function clearOptions() {
    chatEl.querySelectorAll(".options").forEach(function (n) { n.remove(); });
  }

  function renderOptions(options) {
    if (!options || options.length === 0) return;
    var wrap = document.createElement("div");
    wrap.className = "options";
    options.forEach(function (opt) {
      var b = document.createElement("button");
      b.className = "option-btn";
      b.textContent = opt[1] || opt[0];
      b.addEventListener("click", function () { send(opt[0]); });
      wrap.appendChild(b);
    });
    chatEl.appendChild(wrap);
    chatEl.scrollTop = chatEl.scrollHeight;
  }

  function renderCard(card) {
    if (!card) { cardWrap.hidden = true; cardEl.innerHTML = ""; return; }
    var html = "<h2>📋 复诊事项卡片</h2>";
    Object.keys(card).forEach(function (key) {
      html += '<div class="row"><span class="key">' + key + '</span><span class="val">' + card[key] + "</span></div>";
    });
    cardEl.innerHTML = html;
    cardWrap.hidden = false;
    cardWrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function handleReply(reply) {
    if (reply.session_id) {
      sessionId = reply.session_id;
      localStorage.setItem("fufu_session", sessionId);
    }
    appendMessage(reply.message || "", "assistant");
    renderOptions(reply.options);
    renderCard(reply.card || null);
  }

  function send(text) {
    var msg = (text || "").trim();
    if (!msg) return;
    clearOptions();
    appendMessage(msg, "user");
    inputEl.value = "";
    fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message: msg }),
    })
      .then(function (r) { return r.json(); })
      .then(handleReply)
      .catch(function () {
        appendMessage("网络出了点问题，请稍后再试。", "assistant");
      });
  }

  sendBtn.addEventListener("click", function () { send(inputEl.value); });
  inputEl.addEventListener("keydown", function (e) {
    if (e.key === "Enter") send(inputEl.value);
  });

  voiceBtn.addEventListener("click", function () {
    var sample = voiceSamples[voiceIndex % voiceSamples.length];
    voiceIndex += 1;
    inputEl.value = sample;
    appendMessage("（模拟语音输入）" + sample, "user");
    send(sample);
  });

  speakBtn.addEventListener("click", function () {
    if (!("speechSynthesis" in window)) return;
    if (!lastAssistantText) return;
    var u = new SpeechSynthesisUtterance(lastAssistantText);
    u.lang = "zh-CN";
    u.rate = 0.9;
    window.speechSynthesis.speak(u);
  });

  function resetAndGreet() {
    chatEl.innerHTML = "";
    cardWrap.hidden = true;
    cardEl.innerHTML = "";
    fetch("/api/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    })
      .then(function (r) { return r.json(); })
      .then(handleReply);
  }

  resetBtn.addEventListener("click", resetAndGreet);

  // 初始欢迎语（从服务端获取，含医院大按钮）
  resetAndGreet();
})();
