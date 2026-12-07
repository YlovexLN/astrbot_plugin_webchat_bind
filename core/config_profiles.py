"""AstrBot 配置文件（profile）切换。

做法与内核 dashboard 的「会话配置」一致：按事件 umo 往 UmopConfigRouter
写一条路由，pipeline 在下一条消息开始时会按 umo 取到对应配置快照。

QQ 私聊同步的会话使用真实 QQ 的 umo，因此这里所有函数都**显式接收 umo**，
由调用方（main.effective_umo / http_api）决定是 Web 会话还是 QQ 会话。

约束：
- 只调用内核公开对象（context.astrbot_config_mgr / 它的 ucr），不 monkey patch。
- 不复制、不缓存配置文件内容；缺对象（老版本）时 supported() 为 False，上层隐藏入口。
- 异常统一转成 ProfileError，消息可以直接展示给用户。
"""

from __future__ import annotations

from typing import Any

DEFAULT_ID = "default"
DEFAULT_NAME = "默认配置"


class ProfileError(Exception):
    """可直接展示给用户的配置切换错误。"""


def web_umo(platform: str, uid: str, conv: str) -> str:
    """纯 Web 会话的 umo；与 core/events.py 注入事件时一致。"""
    return f"{platform}:FriendMessage:{platform}!{uid}!{conv}"


def _manager(plugin: Any) -> Any:
    context = getattr(plugin, "context", None)
    return getattr(context, "astrbot_config_mgr", None)


def _router(plugin: Any) -> Any:
    return getattr(_manager(plugin), "ucr", None)


def supported(plugin: Any) -> bool:
    """当前内核是否提供配置文件切换所需的对象。"""
    manager = _manager(plugin)
    return (
        manager is not None
        and callable(getattr(manager, "get_conf_list", None))
        and _router(plugin) is not None
    )


def _normalize(items: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        name = str(item.get("name") or "").strip() or (DEFAULT_NAME if cid == DEFAULT_ID else cid)
        out.append({"id": cid, "name": name})
    if DEFAULT_ID not in seen:
        out.insert(0, {"id": DEFAULT_ID, "name": DEFAULT_NAME})
    return out


def list_profiles(plugin: Any) -> list[dict[str, str]]:
    """列出全部可选配置（含默认配置）。"""
    if not supported(plugin):
        raise ProfileError("当前 AstrBot 不支持配置文件切换")
    try:
        raw = _manager(plugin).get_conf_list() or []
    except Exception as exc:  # noqa: BLE001 - 内核内部异常不能打到接口上
        raise ProfileError("读取配置文件列表失败") from exc
    return _normalize(raw)


def resolve_profile(plugin: Any, umo: str) -> dict[str, str] | None:
    """返回这条会话实际生效的配置；不可用时返回 None。

    用 get_conf_info 而不是只读路由：它优先看显式会话绑定，再看路由，
    得到的是内核真正会用的配置（dashboard 里配了通配路由时也能显示对）。
    """
    if not supported(plugin) or not umo:
        return None
    try:
        info = _manager(plugin).get_conf_info(umo)
    except Exception:  # noqa: BLE001 - 显示失败不影响聊天
        return None
    if not isinstance(info, dict):
        return None
    cid = str(info.get("id") or DEFAULT_ID).strip() or DEFAULT_ID
    name = str(info.get("name") or "").strip() or (DEFAULT_NAME if cid == DEFAULT_ID else cid)
    return {"id": cid, "name": name}


async def apply_profile(plugin: Any, umo: str, conf_id: str) -> dict[str, str]:
    """把一条会话绑定到指定配置；选默认配置时删除路由。"""
    if not supported(plugin):
        raise ProfileError("当前 AstrBot 不支持配置文件切换")
    if not umo:
        raise ProfileError("缺少会话 umo")
    conf_id = str(conf_id or "").strip()
    if not conf_id:
        raise ProfileError("缺少配置文件 id")
    valid_ids = {item["id"] for item in list_profiles(plugin)}
    if conf_id not in valid_ids:
        raise ProfileError("配置文件不存在")

    router = _router(plugin)
    try:
        if conf_id == DEFAULT_ID:
            await router.delete_route(umo)
        else:
            await router.update_route(umo, conf_id)
    except ValueError as exc:
        raise ProfileError("会话 id 不合法") from exc
    except ProfileError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ProfileError("写入配置路由失败") from exc

    selected = resolve_profile(plugin, umo)
    return selected or {"id": DEFAULT_ID, "name": DEFAULT_NAME}
