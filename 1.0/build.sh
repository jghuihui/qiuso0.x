#!/usr/bin/env bash
# ===========================================================================
# QIU++ 编译器构建脚本
#   bash build.sh           Windows（MinGW）：qiuc.exe + qiuide.exe + PE 原生后端
#   bash build.sh linux     Linux（QIUOS）：qiuc（仅 C 后端，gcc -> ELF）
# ===========================================================================
set -e
cd "$(dirname "$0")"

MODE="${1:-windows}"

if [ "$MODE" = "linux" ]; then
 # ---- Linux 版：仅 C 后端，禁用 Windows PE 原生后端与 Winsock IDE ----
 GCC="${QIU_GCC:-}"
 if [ -z "$GCC" ]; then
 if command -v gcc >/dev/null 2>&1; then GCC="gcc"
 elif [ -x /usr/bin/gcc ]; then GCC="/usr/bin/gcc"
 else
 echo " [x] 找不到 gcc，请设置 QIU_GCC 指向 gcc"; exit 1
 fi
 fi

 echo ""
 echo " QIU++ 编译器构建（Linux · C backend only）"
 echo " gcc: $GCC"
 echo ""
 mkdir -p build

 echo " [1/3] 构建 runtime 嵌入工具..."
 "$GCC" -std=gnu11 -O1 -o build/embed tools/embed.c

 echo " [2/3] 重新生成 Linux 运行时嵌入源码..."
 ./build/embed runtime/qiu_runtime.h src/runtime_embed_linux.c

 echo " [3/3] 编译 qiuc（Linux ELF，仅 C 后端）..."
 "$GCC" -std=gnu11 -O2 -w -DQIU_LINUX_BUILD -o build/qiuc \
 src/main.c src/lexer.c src/parser.c src/codegen.c src/opt.c \
 src/runtime_embed_linux.c

 echo ""
 echo " 完成 -> build/qiuc（Linux C backend only）"
 echo ""
 echo " 试一下:"
 echo " ./build/qiuc version"
 echo " ./build/qiuc run examples/hello.qiu"
 echo " ./build/qiuc build examples/fib.qiu"
 echo ""
 exit 0
fi

# ---- Windows 版（保持原行为）----
if [ -x "/d/MinGW/mingw64/bin/gcc.exe" ]; then
 GCC="/d/MinGW/mingw64/bin/gcc.exe"
elif [ -n "$QIU_GCC" ] && [ -x "$QIU_GCC" ]; then
 GCC="$QIU_GCC"
elif command -v gcc >/dev/null 2>&1; then
 GCC="gcc"
else
 echo " [x] 找不到 gcc，请设置 QIU_GCC 环境变量指向 gcc 可执行文件"
 exit 1
fi

echo ""
echo " QIU++ 编译器构建（Windows）"
echo " gcc: $GCC"
echo ""

mkdir -p build

echo " [1/4] 构建 runtime 嵌入工具..."
"$GCC" -std=gnu11 -O1 -o build/embed.exe tools/embed.c

echo " [2/4] 嵌入运行时库..."
./build/embed.exe runtime/qiu_runtime.h src/runtime_embed.c

echo " [3/4] 编译 qiuc.exe..."
"$GCC" -std=gnu11 -O2 -w -o build/qiuc.exe \
 src/main.c src/lexer.c src/parser.c src/codegen.c src/opt.c \
 src/native.c src/asm.c src/pe.c \
 src/runtime_embed.c

echo " [4/4] 编译 IDE (qiuide.exe)..."
"$GCC" -std=gnu11 -O2 -w -o build/qiuide.exe ide/server.c -lws2_32

echo ""
echo " 完成 -> build/qiuc.exe build/qiuide.exe"
echo ""
echo " 试一下:"
echo "./build/qiuc.exe run examples/hello.qiu"
echo "./build/qiuc.exe build examples/fib.qiu"
echo "./build/qiuide.exe # 打开 IDE"
echo ""
