# QIU Safe · 系统级危险命令拦截兜底
# 在交互式 bash 中启用 extdebug + DEBUG trap，即使命令不经过图形终端/后端，
# 也能拦截“递归删除根目录/系统关键目录”，防止 sudo rm -rf /* 摧毁系统。
# 仅对交互式 shell 生效，不干扰脚本、服务与系统启动流程。

if [ -n "$BASH_VERSION" ] && [[ $- == *i* ]]; then
    _qiu_safe_guard() {
        local cmd="$BASH_COMMAND"

        # 只关心真正的 rm 命令（排除路径里含 rm 的情况）
        [[ "$cmd" =~ (^|[[:space:];|&])rm[[:space:]] ]] || return 0

        # 必须带递归标志：-r / -R / -rf / --recursive 等
        if [[ "$cmd" =~ -[a-zA-Z]*[rR][a-zA-Z]*([[:space:]]|$) ]] || \
           [[ "$cmd" =~ --recursive ]]; then
            :
        else
            return 0
        fi

        # 目标是 /、/* 或系统关键目录
        local danger=0
        if [[ "$cmd" =~ (^|[[:space:];|&])/([[:space:];|&]|$) ]]; then
            danger=1
        elif [[ "$cmd" =~ (^|[[:space:];|&])/\*([[:space:];|&]|$) ]]; then
            danger=1
        elif [[ "$cmd" =~ (^|[[:space:];|&])/(etc|usr|bin|sbin|lib64|lib|var|boot|dev|proc|sys|opt|home|root)(/\*)?([[:space:];|&]|$) ]]; then
            danger=1
        fi

        if [ "$danger" -eq 1 ]; then
            printf '\033[1;31m[QIU Safe] 已拦截危险命令: %s\033[0m\n' "$cmd" >&2
            printf '\033[1;33m[QIU Safe] 此操作会摧毁系统，已被阻止。\033[0m\n' >&2
            return 1
        fi
        return 0
    }

    shopt -s extdebug
    trap '_qiu_safe_guard' DEBUG
fi
