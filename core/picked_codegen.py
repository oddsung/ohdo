# SPDX-License-Identifier: AGPL-3.0-or-later
"""사용자가 화면에서 고른 요소 → 실행 코드 (AI 호출 없음).

녹화·동작 버튼·AI 안내가 같은 코드를 쓴다. 요소를 찾고 누르는 일은 주입 헬퍼
(``automation_shim`` 의 ``find_picked`` 등)가 맡고, 여기서는 그 호출문만 만든다.
"""

from __future__ import annotations

import re
from typing import Optional

BROWSER_EXES = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "whale.exe"})
IMAGE_ACTIONS = ("click", "double_click", "right_click", "type", "wait")
ACTIONS = ("click", "double_click", "right_click", "type", "drag")
_SECRET_RE = re.compile(r"\{\{\s*secret:\s*([^}]+?)\s*\}\}")


def is_browser(meta: dict) -> bool:
    return (meta.get("exe_name") or "").lower() in BROWSER_EXES


def label(meta: dict) -> str:
    """사람이 읽는 요소 이름 — 첫 줄만."""
    name = (meta.get("name") or meta.get("automation_id") or "").strip().split("\n")[0][:40]
    return name or {"Document": "문서 영역", "Edit": "입력칸"}.get(
        meta.get("control_type") or "", meta.get("control_type") or "요소"
    )


def find_picked_code(meta: dict, win: str = "win", element: str = "element") -> Optional[str]:
    """``win, element = find_picked(...)``. 다시 찾을 정보가 부족하면 None."""
    name = meta.get("name") or ""
    auto_id = meta.get("automation_id") or ""
    class_name = meta.get("class_name") or ""
    ctrl = meta.get("control_type") or ""
    # 이름·ID 가 없는 입력 영역(빈 메모장 등)은 종류+클래스로 찾는다 (창에 하나뿐일 때만).
    identified = name or auto_id or (class_name and ctrl in ("Document", "Edit"))
    if not (meta.get("root_class") and meta.get("exe_name") and identified):
        return None
    args = {
        "exe": meta.get("root_exe") or meta["exe_name"],  # 창의 주인 프로그램
        "window_class": meta["root_class"],
        "window_title": meta.get("parent_window_title") or meta.get("root_title") or "",
        "name": name,
        "control_type": ctrl,
        "auto_id": auto_id,
        "class_name": class_name,
    }
    body = "".join(f"    {k}={v!r},\n" for k, v in args.items() if v)
    return f"{win}, {element} = find_picked(\n{body})"


def web_locators(name: str, dom_id: str) -> list:
    """브라우저 접근성 정보(이름, HTML id) → 주입 헬퍼용 locators."""
    out: list = []
    if dom_id:
        out.append(("id", dom_id))
    if name and '"' not in name:
        out.append(
            ("xpath", f'//*[@aria-label="{name}" or @title="{name}" or @placeholder="{name}"]')
        )
        # 글자가 정확히 같은 요소 먼저 — '37' 로 '주문 수량: 37개' 가 든 바깥 상자를 잡지 않게
        out.append(
            ("xpath", f'//*[not(self::script)][not(self::style)][normalize-space(text())="{name}"]')
        )
        out.append(("text", name))
    return out


def _text_expr(text: str) -> str:
    """입력할 글 → 파이썬 식. ``{{secret:이름}}`` 은 실행할 때 보관함에서 읽는다."""
    parts, pos = [], 0
    for m in _SECRET_RE.finditer(text):
        if m.start() > pos:
            parts.append(repr(text[pos : m.start()]))
        parts.append(f"get_secret({m.group(1)!r})")
        pos = m.end()
    if pos < len(text) or not parts:
        parts.append(repr(text[pos:]))
    return " + ".join(parts)


def _web_one(meta: dict) -> str:
    """요소 하나를 바로 찾는 Selenium 식."""
    dom_id, name = meta.get("automation_id") or "", (meta.get("name") or "").strip()
    if dom_id:
        return f"driver.find_element(By.ID, {dom_id!r})"
    xp = f'//*[normalize-space(.)="{name}" or @aria-label="{name}"][not(descendant::*[normalize-space(.)="{name}"])]'
    return f"driver.find_element(By.XPATH, {xp!r})"


def _web_code(action: str, meta: dict, target: Optional[dict], text: str) -> Optional[str]:
    locators = web_locators((meta.get("name") or "").strip(), meta.get("automation_id") or "")
    if not locators:
        return None
    by = "from selenium.webdriver.common.by import By\n"
    chains = "from selenium.webdriver.common.action_chains import ActionChains\n"
    before = 'page_before = driver.find_element(By.TAG_NAME, "body").text\n'
    after = (
        "\npage_new_lines = page_changes(driver, page_before)\n"
        'print(f"새로 나타난 내용: {page_new_lines}")'
    )
    if action == "click":
        return f"{by}{before}find_and_click(driver, {locators!r}){after}"
    if action in ("double_click", "right_click"):
        fn = "double_click" if action == "double_click" else "context_click"
        return f"{by}{chains}{before}ActionChains(driver).{fn}({_web_one(meta)}).perform(){after}"
    if action == "type":
        if meta.get("control_type") == "ComboBox" and meta.get("automation_id"):
            return (
                f"{by}from selenium.webdriver.support.ui import Select\n"
                f"Select({_web_one(meta)}).select_by_visible_text({_text_expr(text)})"
            )
        return f"type_into(driver, {locators!r}, {_text_expr(text)})"
    if action == "drag" and target and web_locators(target.get("name") or "", target.get("automation_id") or ""):
        return (
            f"{by}{chains}{before}source = {_web_one(meta)}\ntarget = {_web_one(target)}\n"
            "ActionChains(driver).click_and_hold(source).move_by_offset(12, 0).pause(0.2)"
            f".move_to_element(target).pause(0.2).release().perform(){after}"
        )
    return None


def action_code(
    action: str, meta: dict, target: Optional[dict] = None, text: str = "", selenium: bool = False
) -> Optional[str]:
    """고른 요소에 동작 하나를 하는 스텝 코드. 만들 수 없으면 None (프롬프트로 요청)."""
    if is_browser(meta):
        return _web_code(action, meta, target, text) if selenium else None
    find = find_picked_code(meta)
    if not find:
        return None
    if action == "drag":
        to = find_picked_code(target or {}, "to_win", "to_element")
        return f"{find}\n{to}\ndrag_picked(win, element, to_win, to_element)" if to else None
    do = {
        "click": "click_picked(win, element)",
        "double_click": "click_picked(win, element, double=True)",
        "right_click": "click_picked(win, element, button='right')",
        "type": f"type_picked(win, element, {_text_expr(text)})",
    }.get(action)
    return f"{find}\n{do}" if do else None


def image_code(action: str, name: str, text: str = "") -> str:
    """캡처한 그림(파일 이름)에 동작 하나를 하는 스텝 코드."""
    return {
        "click": f"click_image({name!r})",
        "double_click": f"click_image({name!r}, double=True)",
        "right_click": f"click_image({name!r}, button='right')",
        "type": f"type_at_image({name!r}, {_text_expr(text)})",
        "wait": f"wait_image({name!r}, timeout=30)",
    }[action]


def image_request(action: str, text: str = "") -> str:
    return {
        "click": "캡처한 그림을 찾아 클릭",
        "double_click": "캡처한 그림을 찾아 더블클릭",
        "right_click": "캡처한 그림을 찾아 오른쪽 클릭",
        "type": f"캡처한 그림의 자리에 '{text}' 입력",
        "wait": "캡처한 그림이 나타날 때까지 기다리기",
    }[action]


def action_request(action: str, meta: dict, target: Optional[dict] = None, text: str = "") -> str:
    """스텝 카드에 보일 요청 문장."""
    name = label(meta)
    if action == "drag":
        return f"'{name}' 을(를) '{label(target or {})}' (으)로 드래그"
    if action == "type":
        return f"'{name}' 에 '{text}' 입력"
    return f"'{name}' " + {
        "click": "클릭", "double_click": "더블클릭", "right_click": "오른쪽 클릭"
    }[action]
