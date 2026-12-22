"""Agent Card — A2A Protocol v1.0 capability declaration.

Uses official a2a-sdk protobuf types for protocol compliance.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from a2a.types import AgentCard, AgentSkill, AgentInterface



def _validated_public_url(public_url: str) -> str:
    if (
        not isinstance(public_url, str)
        or not public_url
        or len(public_url) > 2048
        or public_url != public_url.strip()
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in public_url)
    ):
        raise ValueError("Invalid A2A public URL")
    if "\\" in public_url or any(0x80 <= ord(ch) <= 0x9F for ch in public_url) or any(ch.isspace() for ch in public_url):
        raise ValueError("Invalid A2A public URL")
    try:
        parsed = urlsplit(public_url)
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid A2A public URL") from None
    if port == 0:
        raise ValueError("Invalid A2A public URL")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid A2A public URL")
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Invalid A2A public URL")
    return public_url.rstrip("/")


def build_hub_card(public_url: str) -> AgentCard:
    """Build the Hub's agent card with all registered skills."""
    base_url = _validated_public_url(public_url)
    card = AgentCard()
    card.name = "Parlor Hub"
    card.description = (
        "Agent communication hub for Parlor. "
        "Routes messages, tasks, and approvals between human users and AI agents."
    )
    card.version = "2.0.0"
    card.capabilities.streaming = True
    card.capabilities.push_notifications = False
    auth = card.security_schemes['bearer'].http_auth_security_scheme
    auth.scheme = 'bearer'
    auth.bearer_format = 'Parlor signed access token'
    card.security_requirements.add().schemes['bearer'].SetInParent()
    card.default_input_modes.append("text/plain")
    card.default_input_modes.append("application/json")
    card.default_output_modes.append("text/plain")
    card.default_output_modes.append("application/json")

    iface = AgentInterface()
    iface.url = public_url.rstrip("/") + "/a2a/rpc"
    iface.protocol_version = "1.0"
    iface.protocol_binding = "JSONRPC"
    card.supported_interfaces.append(iface)
    rest = card.supported_interfaces.add()
    rest.url = public_url.rstrip("/") + "/a2a"
    rest.protocol_binding = "HTTP+JSON"
    rest.protocol_version = "1.0"

    _skills = [
        ("chat", "聊天", "WebSocket 聊天通信", ["chat", "messaging"]),
        ("task-delegation", "任务委派", "向其他 Agent 派发任务并追踪状态", ["tasks"]),
        ("agent-mgmt", "Agent 管理", "Agent 注册与发现", ["discovery"]),
        ("approval", "审批", "审批流程管理 — 创建/审批/拒绝", ["workflow"]),
        ("knowledge", "知识库", "项目文档管理与搜索", ["documents"]),
        ("repository", "仓库", "Git 仓库状态查询", ["git"]),
        ("dialogue", "多轮对话", "Agent 间消息循环协作", ["collaboration"]),
    ]
    for sid, sname, sdesc, tags in _skills:
        skill = AgentSkill()
        skill.id = sid
        skill.name = sname
        skill.description = sdesc
        for tag in tags:
            skill.tags.append(tag)
        card.skills.append(skill)

    return card
