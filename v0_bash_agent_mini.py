#!/usr/bin/env python
"""v0_bash_agent_mini.py - Mini Claude Code (紧凑版)"""
from anthropic import Anthropic; from dotenv import load_dotenv; import subprocess as sp, sys, os
load_dotenv(override=True); C = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL")); M = os.getenv("MODEL_ID", "claude-sonnet-4-5-20250929")
# T: 工具定义 - bash 是唯一的工具，支持读取/写入/子代理
T = [{"name":"bash","description":"Shell 命令。读取:cat/grep/find/rg/ls。写入:echo>/sed。子代理(复杂子任务): python v0_bash_agent_mini.py '任务'","input_schema":{"type":"object","properties":{"command":{"type":"string"}},"required":["command"]}}]
# S: 系统提示词 - 指导代理使用 bash 解决问题
S = f"位于 {os.getcwd()} 的 CLI 代理。使用 bash 解决问题。复杂子任务派生子代理: python v0_bash_agent_mini.py '任务'。子代理隔离上下文并返回摘要。简洁回答。"

def chat(p, h=[]):
    """代理循环：发送消息，执行工具调用，返回最终响应"""
    h.append({"role":"user","content":p})
    while (r:=C.messages.create(model=M,system=S,messages=h,tools=T,max_tokens=8000)).stop_reason=="tool_use":
        h.append({"role":"assistant","content":[{"type":b.type,**({"text":b.text}if hasattr(b,"text")else{"id":b.id,"name":b.name,"input":b.input})}for b in r.content]})
        h.append({"role":"user","content":[{"type":"tool_result","tool_use_id":b.id,"content":(print(f"\033[33m$ {b.input['command']}\033[0m"),o:=sp.run(b.input["command"],shell=1,capture_output=1,text=1,timeout=300),print(o.stdout+o.stderr or"(空)"))and""or(o.stdout+o.stderr)[:50000]}for b in r.content if b.type=="tool_use"]})
    h.append({"role":"assistant","content":[{"type":b.type,**({"text":b.text}if hasattr(b,"text")else{"id":b.id,"name":b.name,"input":b.input})}for b in r.content]})
    return "".join(b.text for b in r.content if hasattr(b,"text"))

# 主入口：命令行参数模式(子代理)或交互式 REPL 模式
if __name__=="__main__":[print(chat(sys.argv[1]))]if len(sys.argv)>1 else[print(chat(q,h))for h in[[]]for _ in iter(int,1)if(q:=input("\033[36m>> \033[0m"))not in("q","")]
