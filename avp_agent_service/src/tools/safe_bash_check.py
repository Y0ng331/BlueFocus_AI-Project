"""
safe_bash_check — Bash 命令安全校验（静态黑名单）。

与 safe_code_check.py 对齐，但仅做静态层，无 LLM 复核。
拒绝 sudo、rm -rf /、mkfs 等高危操作。

设计为分层规则，供不同 SandboxProvider 按隔离级别选用：
- COMMON_*: 所有环境都应禁止的操作（提权、破坏性删除、反弹 shell 等）
- LOCAL_ONLY_*: 仅 local 模式额外禁止的操作（包管理 remove 等）
"""
import os
import re
import shlex
import logging
from typing import List, Optional, Pattern, Set

logger = logging.getLogger("avp_agent_service")

# =============================================================================
# 通用规则（所有环境均禁止）
# =============================================================================

COMMON_BLOCKED_COMMANDS: Set[str] = {
    # 提权
    "sudo", "su", "doas", "pkexec",
    # 系统管理
    "shutdown", "reboot", "halt", "poweroff", "init", "systemctl",
    # 磁盘/分区
    "mkfs", "fdisk", "parted", "gdisk", "cfdisk",
    # 内核模块
    "insmod", "rmmod", "modprobe",
    # 用户管理
    "useradd", "userdel", "usermod", "groupadd", "groupdel", "passwd",
    # 网络危险
    "iptables", "ip6tables", "nft", "nftables",
}

COMMON_BLOCKED_SUBSTRINGS: List[str] = [
    # fork bomb 变体
    ":(){ :|:& };:",
    ":(){ :|:",
    # 危险 dd 用法
    "dd if=/dev/zero",
    "dd if=/dev/random",
    "dd of=/dev/sd",
    "dd of=/dev/nvme",
    # sysctl 写入
    "sysctl -w",
    "sysctl --write",
]

COMMON_BLOCKED_REGEX: List[Pattern] = [
    # rm -rf / 或 rm -rf /* 或 rm -rf ~（各种 flag 顺序）
    re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\s+(/\s*$|/\*|~|/\s)"),
    # rm -rf 根目录下关键路径
    re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\s+/(etc|usr|bin|sbin|lib|boot|var|home|root|opt)\b"),
    # chmod 777 / 或 chown 对根路径递归
    re.compile(r"\bchmod\s+.*777\s+/\s*$"),
    re.compile(r"\bchmod\s+.*-R\s+.*\s+/\s*$"),
    re.compile(r"\bchown\s+.*-R\s+.*\s+/\s*$"),
    # 重定向写入敏感路径
    re.compile(r">{1,2}\s*/etc/"),
    re.compile(r">{1,2}\s*/proc/"),
    re.compile(r">{1,2}\s*/sys/"),
    re.compile(r">{1,2}\s*/dev/"),
    # tee 写入敏感路径
    re.compile(r"\btee\s+(-a\s+)?/etc/"),
    re.compile(r"\btee\s+(-a\s+)?/proc/"),
    re.compile(r"\btee\s+(-a\s+)?/sys/"),
    # curl/wget 管道到 shell
    re.compile(r"\b(curl|wget)\s+.*\|\s*(bash|sh|zsh|dash)\b"),
    # eval 执行远程内容
    re.compile(r"\beval\s+.*\$\(.*curl"),
    # python/perl 反弹 shell 常见模式
    re.compile(r"python.*-c\s+.*socket.*connect", re.IGNORECASE),
    re.compile(r"perl.*-e\s+.*socket.*connect", re.IGNORECASE),
    # nc 反弹 shell
    re.compile(r"\bnc\s+.*-e\s+/(bin|usr)/(sh|bash)\b"),
    re.compile(r"\bncat\s+.*-e\s+/(bin|usr)/(sh|bash)\b"),
]

# =============================================================================
# Local-only 额外规则（宿主裸跑时额外禁止）
# =============================================================================

LOCAL_EXTRA_BLOCKED_COMMANDS: Set[str] = {
    # 挂载（local 模式影响宿主文件系统）
    "mount", "umount",
    # 服务管理（local 模式影响宿主服务）
    "service",
}

LOCAL_EXTRA_BLOCKED_REGEX: List[Pattern] = [
    # 包管理器移除（local 模式可能破坏运行环境）
    re.compile(r"\b(apt|apt-get)\s+(remove|purge)\b"),
    re.compile(r"\b(yum|dnf)\s+(remove|erase)\b"),
    re.compile(r"\bpip\s+uninstall\b"),
]


# =============================================================================
# 检查引擎
# =============================================================================

def bash_static_check(
    command: str,
    *,
    blocked_commands: Optional[Set[str]] = None,
    blocked_substrings: Optional[List[str]] = None,
    blocked_regex: Optional[List[Pattern]] = None,
) -> Optional[str]:
    """Bash 命令静态安全校验。返回 None 表示通过，否则返回拒绝原因。

    Args:
        command: 待校验的 shell 命令
        blocked_commands: 命令名黑名单集合（默认使用 COMMON_BLOCKED_COMMANDS）
        blocked_substrings: 子字符串黑名单列表（默认使用 COMMON_BLOCKED_SUBSTRINGS）
        blocked_regex: 正则黑名单列表（默认使用 COMMON_BLOCKED_REGEX）
    """
    if not command or not command.strip():
        return None

    if blocked_commands is None:
        blocked_commands = COMMON_BLOCKED_COMMANDS
    if blocked_substrings is None:
        blocked_substrings = COMMON_BLOCKED_SUBSTRINGS
    if blocked_regex is None:
        blocked_regex = COMMON_BLOCKED_REGEX

    cmd_stripped = command.strip()

    # --- 子字符串匹配 ---
    for pattern in blocked_substrings:
        if pattern in cmd_stripped:
            return f"安全策略禁止: 命令包含危险模式 '{pattern}'"

    # --- 正则匹配 ---
    for regex in blocked_regex:
        if regex.search(cmd_stripped):
            return f"安全策略禁止: 命令匹配危险模式 '{regex.pattern}'"

    # --- 命令名匹配（解析 token） ---
    # 按 ;、&&、||、| 分割为子命令
    sub_commands = re.split(r"\s*(?:;|&&|\|\||(?<!\|)\|(?!\|))\s*", cmd_stripped)
    for sub_cmd in sub_commands:
        sub_cmd = sub_cmd.strip()
        if not sub_cmd:
            continue
        # 提取首个 token 作为命令名
        try:
            tokens = shlex.split(sub_cmd)
        except ValueError:
            # shlex 解析失败（未闭合引号等），用 split 兜底
            tokens = sub_cmd.split()
        if not tokens:
            continue

        # 跳过环境变量赋值前缀 (如 ENV=val cmd)
        cmd_name = None
        for token in tokens:
            if "=" in token and not token.startswith("-"):
                continue
            cmd_name = token
            break

        if cmd_name:
            # 取 basename（处理 /usr/bin/sudo 等绝对路径绕过）
            cmd_basename = os.path.basename(cmd_name)
            # 前缀匹配（如 mkfs.ext4 匹配 mkfs）
            dot_base = cmd_basename.split(".")[0] if "." in cmd_basename else cmd_basename
            if cmd_basename in blocked_commands or dot_base in blocked_commands:
                return f"安全策略禁止: 不允许执行命令 '{cmd_basename}'"

    return None


# =============================================================================
# 预组装的 Provider 级策略
# =============================================================================

def check_local(command: str) -> Optional[str]:
    """Local 模式安全检查（最严格：通用规则 + local 额外规则）。"""
    return bash_static_check(
        command,
        blocked_commands=COMMON_BLOCKED_COMMANDS | LOCAL_EXTRA_BLOCKED_COMMANDS,
        blocked_substrings=COMMON_BLOCKED_SUBSTRINGS,
        blocked_regex=COMMON_BLOCKED_REGEX + LOCAL_EXTRA_BLOCKED_REGEX,
    )


def check_sandbox(command: str) -> Optional[str]:
    """隔离沙箱模式安全检查（仅通用规则，允许包管理等操作）。"""
    return bash_static_check(command)
