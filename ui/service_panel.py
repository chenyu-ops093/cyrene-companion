"""「服务与 Key」面板：模型 / 联网搜索 / 天气 / 语音 / 其他。

只碰 `.env` 里的联网服务 Key，不碰人设、记忆、会话。
放在侧边栏最上面，和"她的记忆"分开。
"""

from __future__ import annotations

import streamlit as st

import config
import user_profile
from st_compat import wide
from ui import env_keys, weather_key


def _status(label: str, name: str, show: bool) -> str:
    value = env_keys.get(name)
    if value:
        st.caption(f"{label}：已配置（{env_keys.mask(value)}）")
        if show:
            st.code(value, language=None)
    else:
        st.caption(f"{label}：未配置")
    return value


def _flash(kind: str, text: str) -> None:
    st.session_state["_service_flash"] = (kind, text)


def _probe_model(client=None, model: str | None = None) -> tuple[bool, str]:
    """发一条极短的请求，验证 Key/Base/模型是否真的能连上。"""
    try:
        if client is None:
            import simple_agent.agent as _agent

            client = _agent.client
            model = model or _agent.MODEL
        if client is None:
            return False, "没有可用的模型 Key"
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "只回复两个字：在的"}],
            max_tokens=4,
        )
        text = (resp.choices[0].message.content or "").strip()
        return True, f"连上了（{text or '空回复'}）"
    except Exception as exc:
        return False, str(exc)[:160]


def _probe_search() -> tuple[bool, str]:
    try:
        from simple_agent.tools import search_web

        result = search_web("DeepSeek")
        if result.get("ok") and result.get("results"):
            via = str(result.get("via") or "")
            first = result["results"][0]
            title = first.get("title") or first.get("url") or "有结果"
            if via == "bing-360":
                return False, f"博查没通，退回了 Bing/360；Key 可能无效（{title}）"
            if via == "bocha-curl":
                return True, f"博查（curl 兜底）通了：{title}"
            return True, f"搜到了：{title}"
        return False, str(result.get("error") or "空结果")[:160]
    except Exception as exc:
        return False, str(exc)[:160]


def _model(show: bool) -> None:
    st.markdown("**对话模型**")
    _status("OpenAI / DeepSeek Key", "OPENAI_API_KEY", show)
    _status("MiniMax Key", "MINIMAX_API_KEY", show)
    st.caption(f"当前：{config.base_url()} · {config.model_name()}")
    st.caption("用 MiniMax 时，Base URL 要改成 https://api.minimaxi.com/v1，模型名用 MiniMax-M3。")
    st.caption("保存后会自动发一条极短的测试消息（几分钱）。")
    with st.form("svc_model_form", clear_on_submit=True):
        openai_key = st.text_input(
            "OpenAI / DeepSeek Key", type="password", placeholder="留空则不改", key="svc_model_openai"
        )
        minimax_key = st.text_input(
            "MiniMax Key", type="password", placeholder="留空则不改", key="svc_model_minimax"
        )
        base = st.text_input("Base URL", value=config.base_url(), key="svc_model_base")
        model = st.text_input("模型名", value=config.model_name(), key="svc_model_name")
        save = st.form_submit_button("保存模型设置", **wide())

    if save:
        try:
            if openai_key.strip():
                env_keys.set_env("OPENAI_API_KEY", openai_key.strip())
            if minimax_key.strip():
                env_keys.set_env("MINIMAX_API_KEY", minimax_key.strip())
            env_keys.set_env("OPENAI_BASE_URL", base.strip())
            env_keys.set_env("MODEL", model.strip())
            import simple_agent.agent as _agent

            _agent.MODEL = config.model_name()
            _agent.client = _agent._make_client()
            with st.spinner("正在测试模型..."):
                ok, msg = _probe_model()
            _flash("success" if ok else "error", f"模型：{msg}")
            st.rerun()
        except Exception as exc:
            st.error(f"保存失败：{exc}")

    if st.button("测试模型", key="svc_model_test", **wide()):
        with st.spinner("正在连模型..."):
            ok, msg = _probe_model()
        if ok:
            st.success(msg)
        else:
            st.warning(f"连不上：{msg}")


def _search(show: bool) -> None:
    st.markdown("**联网搜索（博查）**")
    _status("博查 Key", "BOCHA_API_KEY", show)
    st.caption("博查是联网搜索的主通道；没 Key 时联网搜索用不了，接口异常才会退回免 Key 搜索。")
    st.caption("填新 Key 保存后会自动试搜一次（消耗一次搜索额度）。")
    with st.form("svc_search_form", clear_on_submit=True):
        key = st.text_input("博查 API Key", type="password", placeholder="留空则不改", key="svc_search_key")
        save = st.form_submit_button("保存搜索 Key", **wide())
    if save:
        try:
            if not key.strip():
                st.info("没有填新 Key，这次不改。")
            else:
                env_keys.set_env("BOCHA_API_KEY", key.strip())
                with st.spinner("正在试搜..."):
                    ok, msg = _probe_search()
                _flash("success" if ok else "error", f"搜索：{msg}")
                st.rerun()
        except Exception as exc:
            st.error(f"保存失败：{exc}")

    if st.button("测试联网搜索", key="svc_search_test", **wide()):
        with st.spinner("正在搜..."):
            ok, msg = _probe_search()
        if ok:
            st.success(msg)
        else:
            st.warning(f"没搜到：{msg}")


def _weather(show: bool) -> None:
    st.markdown("**天气（和风）**")
    flash = st.session_state.pop("_weather_flash", "")
    if flash:
        st.success(flash)
    status = weather_key.status()
    if status["configured"]:
        st.caption(f"Key：已配置（{status['masked']}） · Host：{status['host']}")
        if show:
            st.code(status["key"], language=None)
    else:
        st.caption(f"Key：未配置 · Host：{status['host']}")
    st.markdown(
        "Key 和「专属 API Host」是一对，换账号时两个都要换。"
        "[打开控制台](https://console.qweather.com/) → 设置 → API Host。"
    )
    with st.form("svc_weather_form", clear_on_submit=True):
        key = st.text_input("和风天气 API Key", type="password", placeholder="留空则不改", key="svc_weather_key")
        host = st.text_input("专属 API Host", value=status["host"], key="svc_weather_host")
        city = st.text_input("测试城市", value=user_profile.city(), key="svc_weather_city")
        save = st.form_submit_button("保存并测试", **wide())
    if save:
        try:
            if key.strip():
                weather_key.set_env(weather_key.KEY_NAME, key.strip())
            if host.strip():
                weather_key.set_env(weather_key.HOST_NAME, host.strip())
            city_name = city.strip() or user_profile.city()
            with st.spinner("正在查天气..."):
                from simple_agent.tools import get_weather

                result = get_weather(city_name)
            if result.get("ok"):
                bits = [
                    str(result.get("text") or "").strip(),
                    f"{result.get('temp')}℃" if str(result.get("temp") or "").strip() else "",
                    f"{result.get('windScale')} 级风" if str(result.get("windScale") or "").strip() else "",
                ]
                st.session_state["_weather_flash"] = f"{city_name}：{'、'.join(x for x in bits if x)}"
                st.rerun()
            else:
                st.warning(f"已保存，但天气没查成：{result.get('error') or '未知错误'}")
        except Exception as exc:
            st.error(f"保存失败：{exc}")
        status = weather_key.status()

    if status["configured"] and st.button("清除天气 Key", key="svc_weather_clear", **wide()):
        weather_key.clear_key()
        st.toast("天气 Key 已清除")
        st.rerun()


def _voice(show: bool) -> None:
    st.markdown("**语音（MiniMax，可选）**")
    st.caption("MiniMax Key 在「模型」页改；这里只改 Voice ID。")
    _status("MiniMax Key", "MINIMAX_API_KEY", show)
    _status("MiniMax Voice ID", "MINIMAX_VOICE_ID", show)
    with st.form("svc_voice_form", clear_on_submit=True):
        voice_id = st.text_input(
            "Voice ID", type="password", placeholder="留空则不改", key="svc_voice_id"
        )
        save = st.form_submit_button("保存 Voice ID", **wide())
    if save:
        try:
            if voice_id.strip():
                env_keys.set_env("MINIMAX_VOICE_ID", voice_id.strip())
            st.toast("Voice ID 已保存")
            st.rerun()
        except Exception as exc:
            st.error(f"保存失败：{exc}")


def _other(show: bool) -> None:
    st.markdown("**其他联网凭据（可选）**")
    _status("B 站 SESSDATA", "BILI_SESSDATA", show)
    _status("模型代理", "OPENAI_PROXY", show)
    st.caption("改代理后回「模型」页点一次保存（会重建连接），或重启。")
    with st.form("svc_other_form", clear_on_submit=True):
        bili = st.text_input("B 站 SESSDATA", type="password", placeholder="留空则不改", key="svc_bili")
        proxy = st.text_input("OPENAI_PROXY", placeholder="留空则不改，例如 http://127.0.0.1:7890", key="svc_proxy")
        save = st.form_submit_button("保存其他凭据", **wide())
    if save:
        try:
            if bili.strip():
                env_keys.set_env("BILI_SESSDATA", bili.strip())
            if proxy.strip():
                env_keys.set_env("OPENAI_PROXY", proxy.strip())
            st.toast("已保存")
            st.rerun()
        except Exception as exc:
            st.error(f"保存失败：{exc}")


def render() -> None:
    flash = st.session_state.pop("_service_flash", None)
    if flash:
        kind, text = flash
        (st.success if kind == "success" else st.error)(text)
    st.caption("这些是联网服务的钥匙，只写本机 `.env`；不参与人设、记忆、会话。")
    show = st.checkbox("显示已保存的 Key（本地）", key="svc_show_keys")
    if show:
        st.caption("注意：别截图、别发人。")
    tab_model, tab_net, tab_other = st.tabs(["模型", "联网", "语音 / 其他"])
    with tab_model:
        _model(show)
    with tab_net:
        _search(show)
        st.divider()
        _weather(show)
    with tab_other:
        _voice(show)
        st.divider()
        _other(show)
