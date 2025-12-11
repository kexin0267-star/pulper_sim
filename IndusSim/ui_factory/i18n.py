"""
Simple i18n (internationalization) helper for the tank simulation UI.

Usage:
    from i18n import t, set_language

    set_language("zh_CN")
    title = t("Tank Simulation Dashboard")
    label = t("Tank ID")

Translation files:
    translations/zh_CN.json
    translations/en_US.json (optional)

Each JSON file is a dict:
    {
        "Tank Simulation Dashboard": "储浆罐仿真看板",
        "Tank ID": "储浆罐编号"
    }
"""

import json
import os
from functools import lru_cache
from typing import Any, Dict


# 默认语言，可以在程序启动时改掉
_DEFAULT_LANG = "zh_CN"
_CURRENT_LANG = _DEFAULT_LANG

def _find_project_root(start_path: str, target_folder: str = "translations"):
    """
    Walk upward from start_path until we find a folder named `translations`.
    """
    current = os.path.abspath(start_path)

    while True:
        target = os.path.join(current, target_folder)
        if os.path.isdir(target):
            return target

        parent = os.path.dirname(current)
        if parent == current:  # 到了文件系统根目录
            break
        current = parent

    return None

# 翻译文件所在目录（相对 i18n.py 所在路径）
_TRANSLATIONS_DIR = _find_project_root(os.path.dirname(__file__), "translations")
print(f'translations dir: {_TRANSLATIONS_DIR}')

@lru_cache(maxsize=16)
def _load_translation(lang: str) -> Dict[str, str]:
    """
    Load translation dictionary for the given language.
    Uses LRU cache so repeated calls are fast.

    If the file does not exist or cannot be parsed,
    returns an empty dict.
    """
    file_path = os.path.join(_TRANSLATIONS_DIR, f"{lang}.json")
    if not os.path.exists(file_path):
        # 文件不存在时返回空 dict，调用方会回退到原文
        return {}

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
            # 结构不对也返回空
            return {}
    except Exception:
        # 任何异常都返回空 dict，避免打断主流程
        return {}


def set_language(lang: str) -> None:
    """
    Set current language.
    Example:
        set_language("zh_CN")
        set_language("en_US")
    """
    global _CURRENT_LANG
    _CURRENT_LANG = lang


def get_language() -> str:
    """Return current language code."""
    return _CURRENT_LANG


def tr(key: str, **kwargs: Any) -> str:
    """
    Translate a string key to the current language.

    - If translation exists in current language file, return it.
    - Otherwise, return the original key.
    - Supports simple formatting:

        t("Total Put: {value}", value=123)

    """
    # 1) 当前语言
    lang = _CURRENT_LANG
    trans = _load_translation(lang)
    text = trans.get(key, key)

    # 2) 做 format 替换（如果有 kwargs）
    if kwargs:
        try:
            text = text.format(**kwargs)
        except Exception:
            # 如果格式化失败，返回原始 text，避免抛异常中断 UI
            pass
    return text


def available_languages() -> Dict[str, str]:
    """
    Scan translations directory and return available languages.

    Returns:
        { "zh_CN": "Chinese (Simplified)", "en_US": "English (US)", ... }

    Note: 这里只是简单根据文件名推断，
    你可以根据需要扩展这个映射表。
    """
    result: Dict[str, str] = {}
    if not os.path.isdir(_TRANSLATIONS_DIR):
        return result

    for fname in os.listdir(_TRANSLATIONS_DIR):
        if not fname.endswith(".json"):
            continue
        lang_code = fname[:-5]  # strip ".json"
        if lang_code == "zh_CN":
            result[lang_code] = "简体中文"
        elif lang_code == "en_US":
            result[lang_code] = "English (US)"
        else:
            result[lang_code] = lang_code
    return result
