# QIU++

**QIU++** 是一门静态类型、编译型的现代小语言。它的编译器 `qiuc` 用 C 写成，把 `.qiu` 源码翻译成 C 代码，再调用 **gcc** 编译成**原生可执行文件**——没有虚拟机，没有解释器，跑起来就是机器码。

```
 QIU++ 源码 (.qiu)
        │
        ├─ 词法分析  lexer.c
        ├─ 语法分析  parser.c      → AST
        ├─ 类型推断  codegen.c     → 静态类型检查
        └─ C 代码生成 codegen.c    → .c
                 │
                 └─ gcc (本机 D:\MinGW\mingw64) → 原生 .exe
```

---

## 快速开始

### 1. 构建编译器

```bat
build.bat
```

脚本会自动使用 `D:\MinGW\mingw64\bin\gcc.exe`（**不需要加入环境变量**）。
如果 gcc 装在别的位置，用记事本打开 `build.bat`，改这一行：

```bat
set "GCC=D:\MinGW\mingw64\bin\gcc.exe"
```

也可以用 Git Bash：

```bash
./build.sh
```

产物是 `build/qiuc.exe`。

### 2. 第一个程序

新建 `hello.qiu`：

```qiu
print("你好，QIU++！");

let name = "世界";
print("你好," + name + "！");
```

编译并运行：

```bat
build\qiuc.exe run hello.qiu
```

或者编译成独立的 exe：

```bat
build\qiuc.exe build hello.qiu
hello.exe
```

---

## 编译器命令

| 命令 | 说明 |
|------|------|
| `qiuc build <文件.qiu> [-o 输出.exe] [-k]` | 编译为原生可执行文件 |
| `qiuc run <文件.qiu> [参数...]` | 编译到临时目录并立即运行 |
| `qiuc check <文件.qiu>` | 只做语法与类型检查，不产生 exe |
| `qiuc c <文件.qiu> [-o 输出.c]` | 只生成 C 代码（观察后端产物） |
| `qiuc version` / `qiuc help` | 版本 / 帮助 |

选项：

- `-o <路径>` 指定输出文件
- `-k` 保留生成的 C 代码
- `--gcc <路径>` 指定 gcc
- `-v` 打印实际执行的 gcc 命令

gcc 查找顺序：`--gcc` 参数 → 环境变量 `QIU_GCC` → 内置默认路径 → 常见安装位置 → `PATH`。

---

## 两种后端

QIU++ 有两个独立的后端，可以从同一份源码产出 exe：

| 后端 | 命令 | 说明 |
|------|------|------|
| **C 后端**（默认） | `qiuc build x.qiu` | 生成 C 代码，交给 gcc 编译 |
| **原生 x64** | `qiuc build x.qiu --arch x64` | 直接生成 x86-64 机器码，自建 PE32+ |
| **原生 x86** | `qiuc build x.qiu --arch x86` | 直接生成 x86 机器码，自建 PE32 |

原生后端**不生成 C，也不调用 gcc / 链接器**：语法分析之后，直接把 AST 翻译成机器指令，
自己拼装 DOS 头、COFF 头、可选头、节表和导入表（只依赖系统自带的 `msvcrt.dll`）。

```bat
build\qiuc.exe build hello.qiu --arch x64    →  hello.exe  (x86-64 原生)
build\qiuc.exe build hello.qiu --arch x86    →  hello.exe  (x86 原生)
build\qiuc.exe run   hello.qiu --arch x64    →  编译并立即运行
```

产物大小对比（hello.qiu）：

| 后端 | 体积 |
|------|------|
| C 后端（gcc 静态链接） | 66 KB |
| 原生 x64 | 4.5 KB |
| 原生 x86 | 3.5 KB |

### 能力对照

| 特性 | C 后端 | 原生 x64 | 原生 x86 |
|------|:------:|:--------:|:--------:|
| `int` / `bool` / `string` | ✓ | ✓ | ✓ |
| `float` | ✓ | ✓ | — |
| 数组 `[T]` | ✓ | — | — |
| 函数 / 递归 | ✓ | ✓ | ✓ |
| `if` / `while` / `for` | ✓ | ✓ | ✓ |
| 字符串拼接 | ✓ | ✓ | ✓ |
| 内置函数 | 全部 | 常用子集 | 常用子集 |

原生后端目前覆盖标量类型与完整控制流；数组与浮点（x86）请改用 C 后端，
编译器会明确报错而不是产出错误的机器码。

### 原生后端是怎么工作的

```
AST
 ├─ 栈机求值：表达式结果放 RAX / XMM0，中间值存栈帧临时槽
 ├─ 自定义调用约定：参数放调用者栈上，被调用者用 [rbp+16+8*i] 读取
 ├─ 运行时函数（print / int2str / strcat）由编译器自己发射指令生成
 └─ 指令编码 → 机器码 → 组装 PE → .exe
```

**x64 与 x86 的差异**都收敛在编码器里：x64 走 REX 前缀 + RIP 相对寻址，
x86 走 32 位默认操作数 + 绝对地址（固定 ImageBase，不做 ASLR）。
代码生成器本身只有一份。

**已知取舍**：没有寄存器分配器与优化器，性能约为 `gcc -O2` 的 1/3 ~ 1/5，
但仍远快于解释执行；采用 4KB 固定栈帧，深递归受栈大小限制。

---

## IDE

```bat
build\qiuide.exe
```

浏览器会自动打开 `http://127.0.0.1:8765`，这就是 QIU++ IDE。

| 区域 | 功能 |
|------|------|
| 左侧 | 文件树（工作区根目录 + `examples/`） |
| 中间 | 编辑器：行号、语法高亮、自动缩进、Tab 转 4 空格 |
| 右侧 | 输出终端：编译信息、程序输出、错误定位 |
| 顶栏 | 切换编译目标（C 后端 / 原生 x64 / 原生 x86）、保存、编译、运行 |

**快捷键**：`Ctrl+S` 保存 · `Ctrl+Enter` / `F5` 运行 · `Tab` 缩进

**错误跳转**：输出里的 `文件:行:列: 错误:` 可以点击，编辑器会直接跳到对应行。

`qiuide.exe` 是一个约 700 行的 C 程序：内置 Winsock HTTP 服务，
编译与运行通过 `CreateProcess` 重定向输出完成，**不依赖任何 Web 框架或运行时**。
参数：

```bat
qiuide --port 9000        # 换端口
qiuide --root D:\code     # 指定工作区
qiuide --no-browser       # 不自动开浏览器
```

---

## 编译器优化

优化在 AST 层完成（`src/opt.c` + `native.c`），两个后端共享：

| 优化 | 做法 | 实测效果 |
|------|------|----------|
| 常量折叠 | `i * (3 * 4) + (1+2+3+4+5)` 编译期算成 `i * 12 + 15` | 常量密集代码 **体积 -30%** |
| 死分支消除 | `if true { A } else { B }` 直接保留 A | 消除无效代码 |
| 立即数寻址 | `x < 10` 编码成 `cmp rax, 10`，不经过临时槽 | 循环代码 **体积 -5%** |
| 变量操作数 | `a + b` 直接把 b 读进 RCX | 每处省 2 次栈访问 |

实测（6000 万次循环的基准，原生 x64）：

```
无优化    .text 1290 字节 / 293 条指令
全优化    .text 1212 字节 / 278 条指令     (-5%)
常量密集  .text 1066 字节 → 745 字节       (-30%)
```

**诚实结论**：指令数下降明显，但纯循环 benchmark 的运行时间变化在噪声范围内 ——
当前瓶颈是栈机模型的栈内存访问，不是指令条数。真正的提速需要寄存器分配
（把循环变量与热点局部变量常驻寄存器），这是下一步的方向。

---

## 语言指南

### 注释

```qiu
// 单行注释
/* 块注释
   可以跨行 */
```

### 变量

```qiu
let x = 10;          // 不可重新赋值
var y = 20;          // 可重新赋值
const PI = 3.14159;  // 常量，必须初始化
y = y + 1;
y += 1;              // 复合赋值：+= -= *= /=
```

类型标注可写可不写，编译器会自动推断：

```qiu
let a: int = 42;
let b: float = 3.14;
let c: bool = true;
let d: string = "文本";
let e: [int] = [1, 2, 3];      // 数组
```

### 类型

| 类型 | 说明 | 字面量示例 |
|------|------|-----------|
| `int` | 64 位有符号整数 | `42`, `-7`, `0xFF` |
| `float` | 双精度浮点 | `3.14`, `1e-9` |
| `bool` | 布尔 | `true`, `false` |
| `string` | 不可变字符串 | `"hello"` |
| `[T]` | 动态数组 | `[1, 2, 3]` |
| `void` | 无返回值 | — |

`int` 会自动提升为 `float`，反向必须显式转换（`int(3.9)`）。

### 运算

```qiu
1 + 2 * 3        // 7
7 / 2            // 3     整数除法
7.0 / 2.0        // 3.5
7 % 2            // 1
"QIU" + "++"     // 字符串拼接
"QIU" + 1        // "QIU1"（右侧自动转字符串）
1 == 1, 2 != 3, 4 < 5, 5 >= 5
true && false, true || false, !true
```

字符串比较按字典序：`"abc" < "abd"` 为 `true`。

### 条件

```qiu
if score >= 90 {
    print("A");
} else if score >= 60 {
    print("B");
} else {
    print("C");
}
```

条件必须是 `bool`，QIU++ 不做隐式真假转换。

### 循环

```qiu
// 区间循环：0..10 是半开区间 [0,10)
for i in 0..10 { ... }

// 闭区间：0..=10 包含 10
for i in 0..=10 { ... }

while x > 0 {
    x -= 1;
    if x == 5 { break; }
    if x == 3 { continue; }
}
```

### 函数

```qiu
func add(a: int, b: int) -> int {
    return a + b;
}

func greet(name: string) {      // 省略 -> 即为 void
    print("你好," + name);
}
```

参数**必须**标注类型；返回类型省略时视为 `void`。
函数可以递归，可以调用后面才定义的函数。

### 数组

```qiu
let nums = [3, 1, 4, 1, 5];

nums[0]           // 读，越界会报运行时错误
nums[0] = 9;      // 写
len(nums)         // 长度
push(nums, 7);    // 末尾追加
let last = pop(nums);

// 数组传参是引用语义（共享底层数据）
func sort(a: [int]) { ... }
sort(nums);       // nums 会被修改
```

数组元素类型必须一致（`int` 与 `float` 混合会统一提升为 `float`）。

### 内置函数

| 函数 | 说明 |
|------|------|
| `print(...)` | 打印任意个值，空格分隔，末尾换行 |
| `write(...)` | 同上，但不换行 |
| `len(s)` | 字符串长度 / 数组长度 |
| `push(arr, v)` / `pop(arr)` | 数组追加 / 弹出末尾 |
| `str(x)` | 转字符串 |
| `int(x)` / `float(x)` / `bool(x)` | 类型转换 |
| `abs(x)` `sqrt(x)` `pow(a,b)` | 数学 |
| `floor(x)` `ceil(x)` `round(x)` | 取整 |
| `min(a,b)` `max(a,b)` | 最值 |
| `rand()` `rand_range(lo,hi)` | 随机数 |
| `read_line()` | 读一行输入 |
| `contains(s,sub)` `index_of(s,sub)` | 字符串查找 |
| `substr(s,start,len)` | 子串 |
| `upper(s)` `lower(s)` `trim(s)` | 大小写 / 去空白 |
| `repeat(s,n)` | 重复字符串 |
| `assert(cond,msg)` `exit(code)` | 断言 / 退出 |

---

## 示例程序

`examples/` 目录下有可以直接运行的例子：

| 文件 | 内容 |
|------|------|
| `hello.qiu` | 入门 |
| `fib.qiu` | 递归 / 迭代 / 大整数 |
| `primes.qiu` | 埃拉托斯特尼筛法 |
| `sort.qiu` | 快速排序 / 冒泡排序 |
| `strings.qiu` | 字符串处理与分词 |
| `collatz.qiu` | 考拉兹猜想 |
| `guess.qiu` | 交互式猜数字游戏 |
| `bench.qiu` | 性能基准（整数 / 素数 / 递归 / 数组） |
| `native_demo.qiu` | 原生后端演示（x64 / x86 均可运行） |
| `native_float.qiu` | 浮点与数学（原生 x64） |

```bat
build\qiuc.exe run examples\sort.qiu
build\qiuc.exe run examples\native_demo.qiu --arch x64
```

---

## 错误诊断

编译器会给出带源码位置的错误，并指出具体原因：

```
examples/demo.qiu:7:12: 错误: 无法把 string 赋值给 int
     7 | let n: int = "hello";
       |             ^
```

常见检查：未定义变量、类型不匹配、条件非 bool、常量被修改、数组整体赋值、函数参数数量/类型、`break` 在循环外、缺少 return 等。

运行时错误（数组越界、空数组 `pop`、断言失败）会打印中文提示并以非零码退出。

---

## 项目结构

```
1.0/
├─ build.bat / build.sh     构建脚本（自动定位 D 盘 MinGW）
├─ src/
│  ├─ qiu.h                 公共头：AST、Token、类型定义
│  ├─ lexer.c               基础设施 + 词法分析
│  ├─ parser.c              递归下降语法分析
│  ├─ opt.c                 AST 优化：常量折叠 + 死分支消除
│  ├─ codegen.c             【C 后端】类型推断 + C 代码生成
│  ├─ asm.h / asm.c         【原生后端】x86 / x86-64 指令编码器
│  ├─ pe.h / pe.c           【原生后端】PE32 / PE32+ 可执行文件写出器
│  ├─ native.c              【原生后端】AST → 机器码
│  ├─ main.c                qiuc 命令行驱动
│  └─ runtime_embed.c       （自动生成）嵌入的运行时源码
├─ ide/
│  ├─ server.c              qiuide：内置 HTTP 服务的 IDE 后端
│  └─ index.html            IDE 前端（编辑器 / 文件树 / 终端）
├─ runtime/
│  └─ qiu_runtime.h         C 后端运行时：arena 内存、字符串、动态数组
├─ tools/
│  └─ embed.c               把运行时转成 C 字符串的工具
├─ examples/                示例程序
├─ editors/                 VSCode 语法高亮
└─ build/                   构建产物（qiuc.exe / qiuide.exe）
```

---

## 实现说明

**为什么生成 C 而不是直接生成机器码？**
C 本身就是可移植的汇编，把优化、寄存器分配、链接交给成熟的 gcc，能用几千行代码换来接近 C 的运行效率。这是 Nim、Vala、早期 C++ 都走过的路。

**内存管理**
所有字符串和数组缓冲区都由 arena（bump allocator）分配，程序退出时一次性释放。因此 QIU++ 里没有 `free`，也不会有悬垂指针；代价是长驻程序的内存会持续增长（当前版本的取舍）。

**类型检查**
在生成 C 之前完成，所有类型在 AST 节点上缓存。整数运算映射到 `int64_t`，浮点映射到 `double`，字符串映射到 `char*`，数组映射到带长度和容量的 `qiu_arr` 结构体。

**命名防护**
用户标识符统一加 `v_` 前缀、函数加 `f_` 前缀，避免与 C 关键字和运行时符号冲突。

---

## 已知限制

- 没有结构体 / 类 / 枚举
- 数组只有一维，不支持切片
- 字符串不可变，逐字符处理需要用 `substr`
- 没有闭包与 lambda
- 没有模块系统（单文件编译）
- 递归深度受栈限制

这些是 v1.0 的边界，也是下一步可以长的地方。

---

QIU++ v1.0.0 · 由 QIU 科技构建
