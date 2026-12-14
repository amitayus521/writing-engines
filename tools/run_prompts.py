#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 test-prompts.json 的 assertions 自动核对引擎产出。

    python3 tools/run_prompts.py jinyong-writing
    python3 tools/run_prompts.py --all

支持 checker_max / min_chars / length_max / no_regex / any_regex / count_min /
count_max / manual。自动断言遇到缺失文件、无效正则或空样本会明确失败，避免
「没有跑到」被误报成「测试通过」。字符口径与 checker 一致：去 Markdown 标记及
空白，含标点。manual 只列出，仍需人工核对。
"""

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SUPPORTED_ASSERTIONS = {
    "checker_max", "min_chars", "length_max", "no_regex", "any_regex",
    "count_min", "count_max", "manual",
}


def _load_checker():
    path = ROOT / "tools" / "ai-flavor-checker.py"
    spec = importlib.util.spec_from_file_location("aifc", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 checker：{path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


aifc = _load_checker()
CFG = aifc.load_profiles()


def validate_manifest(data: Any) -> list[str]:
    """检查 manifest 的必要结构与断言语法，返回可读错误列表。"""
    if isinstance(data, list):
        data = {"prompts": data}
    if not isinstance(data, dict):
        return ["根节点必须是对象或 prompt 列表"]
    prompts = data.get("prompts")
    if not isinstance(prompts, list) or not prompts:
        return ["prompts 必须是非空列表"]

    errors: list[str] = []
    seen: set[str] = set()
    for index, prompt in enumerate(prompts, 1):
        prefix = f"prompts[{index}]"
        if not isinstance(prompt, dict):
            errors.append(f"{prefix} 必须是对象")
            continue
        prompt_id = prompt.get("id")
        if not isinstance(prompt_id, str) or not prompt_id.strip():
            errors.append(f"{prefix}.id 必须是非空字符串")
        elif prompt_id in seen:
            errors.append(f"{prefix}.id 重复：{prompt_id}")
        else:
            seen.add(prompt_id)

        assertions = prompt.get("assertions")
        if not isinstance(assertions, list) or not assertions:
            errors.append(f"{prefix}.assertions 必须是非空列表")
            continue
        for ai, assertion in enumerate(assertions, 1):
            aprefix = f"{prefix}.assertions[{ai}]"
            if not isinstance(assertion, dict):
                errors.append(f"{aprefix} 必须是对象")
                continue
            kind = assertion.get("type")
            if not isinstance(kind, str) or kind not in SUPPORTED_ASSERTIONS:
                errors.append(f"{aprefix}.type 不支持：{kind!r}")
                continue
            if kind == "manual":
                continue
            if kind in {"no_regex", "any_regex"}:
                pattern = assertion.get("value")
                if not isinstance(pattern, str):
                    errors.append(f"{aprefix}.value 必须是正则字符串")
                    continue
                try:
                    re.compile(pattern)
                except re.error as exc:
                    errors.append(f"{aprefix}.value 正则无效：{exc}")
            elif kind in {"min_chars", "length_max", "checker_max"}:
                value = assertion.get("value")
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    errors.append(f"{aprefix}.value 必须是数字")
            elif kind in {"count_min", "count_max"}:
                raw_value = assertion.get("value")
                pattern = assertion.get("pattern", raw_value if isinstance(raw_value, str) else None)
                if pattern is not None:
                    if not isinstance(pattern, str):
                        errors.append(f"{aprefix}.pattern 必须是正则字符串")
                    else:
                        try:
                            re.compile(pattern)
                        except re.error as exc:
                            errors.append(f"{aprefix}.pattern 正则无效：{exc}")
                if pattern is not None:
                    threshold_keys = ("min", "n") if kind == "count_min" else ("max", "n")
                    limit = next((assertion[key] for key in threshold_keys if key in assertion), None)
                    if limit is None and isinstance(assertion.get("value"), int) and not isinstance(assertion.get("value"), bool):
                        limit = assertion["value"]
                    if not isinstance(limit, int) or isinstance(limit, bool):
                        errors.append(f"{aprefix} 使用 pattern 时必须提供整数计数阈值")
    return errors


def check(assertion: dict[str, Any], text: str, result: dict[str, Any] | None):
    """返回 (True/False/None, 解释)；None 表示等待人工判读。"""
    kind = assertion["type"]
    value = assertion.get("value")
    measured = result["measured"] if result else {"chars": 0}

    if kind == "checker_max":
        if result is None:
            return False, "空文本无法评分"
        return result["total"] <= value, f"{result['total']} ≤ {value}"
    if kind == "min_chars":
        return measured["chars"] >= value, f"{measured['chars']} ≥ {value}"
    if kind == "length_max":
        return measured["chars"] <= value, f"{measured['chars']} ≤ {value}"
    if kind in {"no_regex", "any_regex"}:
        matches = re.findall(value, text)
        if kind == "no_regex":
            if not matches:
                return True, "无命中"
            rendered = ["".join(item) if isinstance(item, tuple) else item for item in matches]
            return False, "命中 " + "、".join(sorted(set(rendered))[:5])
        return bool(matches), "有命中" if matches else "无命中"
    if kind in {"count_min", "count_max"}:
        pattern = assertion.get("pattern", value if isinstance(value, str) else None)
        if not pattern:
            note = assertion.get("target", assertion.get("note", ""))
            return None, f"无 pattern，人工核对：{note}"
        threshold_keys = ("min", "n") if kind == "count_min" else ("max", "n")
        limit = next((assertion[key] for key in threshold_keys if key in assertion), None)
        if limit is None and isinstance(value, int) and not isinstance(value, bool):
            limit = value
        if limit is None:
            return None, assertion.get("note", "缺少计数阈值，人工核对")
        count = len(re.findall(pattern, text))
        passed = count >= limit if kind == "count_min" else count <= limit
        return passed, f"{count} vs {limit}"
    return None, assertion.get("note", "")


def run_engine(engine: str, root: Path = ROOT, stream=None) -> tuple[int, int]:
    """跑一个引擎，返回 (失败断言数, 配置/样本错误数)。"""
    stream = stream or sys.stdout
    engine_dir = root / engine
    manifest_path = engine_dir / "test-prompts.json"
    if not manifest_path.is_file():
        print(f"[ERROR] {engine}: 缺少 test-prompts.json", file=stream)
        return 0, 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {engine}: 无法读取 manifest：{exc}", file=stream)
        return 0, 1

    errors = validate_manifest(manifest)
    if errors:
        for error in errors:
            print(f"[ERROR] {engine}: {error}", file=stream)
        return 0, len(errors)
    prompts = manifest if isinstance(manifest, list) else manifest["prompts"]
    profile = CFG["profiles"].get(engine, CFG["profiles"]["generic"])
    failures = config_errors = 0

    for prompt in prompts:
        prompt_id = prompt["id"]
        examples = sorted((engine_dir / "examples").glob(f"{prompt_id}*.md"))
        if len(examples) != 1:
            reason = "无产出文件" if not examples else "匹配到多个产出文件：" + ", ".join(p.name for p in examples)
            print(f"[ERROR] {engine}/{prompt_id}: {reason}", file=stream)
            config_errors += 1
            continue
        path = examples[0]
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"[ERROR] {engine}/{prompt_id}: 无法读取 {path.name}：{exc}", file=stream)
            config_errors += 1
            continue

        result = aifc.score_text(text, profile)
        print(f"== {engine}/{prompt_id}  {path.name}", file=stream)
        for assertion in prompt.get("assertions", []):
            passed, message = check(assertion, text, result)
            mark = {True: "PASS", False: "FAIL", None: "MANUAL"}[passed]
            failures += passed is False
            print(f"   [{mark}] {assertion['type']}: {message}", file=stream)
    return failures, config_errors


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    if args == ["--all"]:
        engines = [p.parent.name for p in sorted(ROOT.glob("*-writing/test-prompts.json"))]
        if not engines:
            print("[ERROR] 没找到任何 *-writing/test-prompts.json")
            return 1
    elif "--all" in args:
        print("[ERROR] --all 不能与引擎名混用")
        return 2
    else:
        engines = list(dict.fromkeys(args))

    fails = config_errors = 0
    for engine in engines:
        failed, errors = run_engine(engine)
        fails += failed
        config_errors += errors
    print(f"\n失败断言 {fails} 条｜配置/样本错误 {config_errors} 条")
    return 1 if fails or config_errors else 0


if __name__ == "__main__":
    sys.exit(main())
