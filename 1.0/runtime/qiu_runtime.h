/* ============================================================================
 *  QIU++ 运行时库 (qiu_runtime.h)
 *  该文件的内容会被 qiuc 编译器原样嵌入到生成的 C 代码顶部，
 *  因此它必须完全自包含。
 * ==========================================================================*/
#ifndef QIU_RUNTIME_H
#define QIU_RUNTIME_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <time.h>
#include <math.h>

#ifdef _WIN32
#  ifndef UNICODE
#    define UNICODE
#  endif
#  ifndef _UNICODE
#    define _UNICODE
#  endif
#  include <windows.h>
#endif

typedef int64_t qiu_int;
typedef double  qiu_float;
typedef bool    qiu_bool;
typedef char*   qiu_str;

/* ------------------------------------------------------------ 内存 arena */
typedef struct QiuBlock {
    struct QiuBlock* next;
    size_t used, cap;
    char   data[8];
} QiuBlock;

static QiuBlock* qiu_arena = NULL;

static void* qiu_alloc(size_t n) {
    n = (n + 15u) & ~(size_t)15u;
    if (!qiu_arena || qiu_arena->used + n > qiu_arena->cap) {
        size_t cap = 64u * 1024u;
        while (cap < n) cap *= 2;
        QiuBlock* b = (QiuBlock*)malloc(sizeof(QiuBlock) + cap);
        if (!b) { fputs("QIU++: 内存耗尽\n", stderr); exit(1); }
        b->next = qiu_arena;
        b->used = 0;
        b->cap  = cap;
        qiu_arena = b;
    }
    void* p = qiu_arena->data + qiu_arena->used;
    qiu_arena->used += n;
    return p;
}

/* ------------------------------------------------------------ 字符串 */
static qiu_str qiu_str_new(const char* s, size_t n) {
    char* r = (char*)qiu_alloc(n + 1);
    if (n) memcpy(r, s, n);
    r[n] = '\0';
    return r;
}

static qiu_str qiu_str_concat(qiu_str a, qiu_str b) {
    size_t la = a ? strlen(a) : 0;
    size_t lb = b ? strlen(b) : 0;
    char*  r  = (char*)qiu_alloc(la + lb + 1);
    if (la) memcpy(r, a, la);
    if (lb) memcpy(r + la, b, lb);
    r[la + lb] = '\0';
    return r;
}

static qiu_str qiu_str_from_int(qiu_int v) {
    char b[32];
    int n = snprintf(b, sizeof b, "%lld", (long long)v);
    return qiu_str_new(b, (size_t)n);
}

static qiu_str qiu_str_from_float(qiu_float v) {
    char b[64];
    int n = snprintf(b, sizeof b, "%.15g", v);
    if (!strpbrk(b, ".eEnN")) { b[n++] = '.'; b[n++] = '0'; b[n] = '\0'; }
    return qiu_str_new(b, (size_t)n);
}

static qiu_str qiu_str_from_bool(qiu_bool v) {
    return v ? qiu_str_new("true", 4) : qiu_str_new("false", 5);
}

static qiu_str qiu_str_repeat(qiu_str s, qiu_int times) {
    if (!s || times <= 0) return qiu_str_new("", 0);
    size_t n  = strlen(s);
    size_t nn = n * (size_t)times;
    char*  r  = (char*)qiu_alloc(nn + 1);
    for (qiu_int i = 0; i < times; i++) memcpy(r + n * (size_t)i, s, n);
    r[nn] = '\0';
    return r;
}

static qiu_int qiu_str_len(qiu_str s) { return s ? (qiu_int)strlen(s) : 0; }

static qiu_bool qiu_str_eq(qiu_str a, qiu_str b) {
    if (a == b) return true;
    if (!a || !b) return false;
    return strcmp(a, b) == 0;
}

static qiu_int qiu_str_cmp(qiu_str a, qiu_str b) {
    return (qiu_int)strcmp(a ? a : "", b ? b : "");
}

static qiu_int qiu_str_to_int(qiu_str s) {
    return (qiu_int)strtoll(s ? s : "0", NULL, 10);
}

static qiu_float qiu_str_to_float(qiu_str s) {
    return (qiu_float)strtod(s ? s : "0", NULL);
}

static qiu_bool qiu_str_contains(qiu_str s, qiu_str sub) {
    return strstr(s ? s : "", sub ? sub : "") != NULL;
}

static qiu_int qiu_str_index_of(qiu_str s, qiu_str sub) {
    const char* base = s ? s : "";
    const char* p = strstr(base, sub ? sub : "");
    return p ? (qiu_int)(p - base) : -1;
}

static qiu_str qiu_str_substr(qiu_str s, qiu_int start, qiu_int len) {
    if (!s) return qiu_str_new("", 0);
    qiu_int n = (qiu_int)strlen(s);
    if (start < 0) start = 0;
    if (start > n) start = n;
    if (len < 0) len = 0;
    if (start + len > n) len = n - start;
    return qiu_str_new(s + start, (size_t)len);
}

static qiu_str qiu_str_upper(qiu_str s) {
    if (!s) return qiu_str_new("", 0);
    size_t n = strlen(s);
    char*  r = (char*)qiu_alloc(n + 1);
    for (size_t i = 0; i < n; i++) {
        char c = s[i];
        r[i] = (c >= 'a' && c <= 'z') ? (char)(c - 32) : c;
    }
    r[n] = '\0';
    return r;
}

static qiu_str qiu_str_lower(qiu_str s) {
    if (!s) return qiu_str_new("", 0);
    size_t n = strlen(s);
    char*  r = (char*)qiu_alloc(n + 1);
    for (size_t i = 0; i < n; i++) {
        char c = s[i];
        r[i] = (c >= 'A' && c <= 'Z') ? (char)(c + 32) : c;
    }
    r[n] = '\0';
    return r;
}

static qiu_str qiu_str_trim(qiu_str s) {
    if (!s) return qiu_str_new("", 0);
    const char* b = s;
    while (*b == ' ' || *b == '\t' || *b == '\r' || *b == '\n') b++;
    const char* e = s + strlen(s);
    while (e > b && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r' || e[-1] == '\n')) e--;
    return qiu_str_new(b, (size_t)(e - b));
}

/* ------------------------------------------------------------ 输出 */
static void qiu_print_int(qiu_int v)    { printf("%lld", (long long)v); }
static void qiu_print_bool(qiu_bool v)  { fputs(v ? "true" : "false", stdout); }
static void qiu_print_str(qiu_str s)    { fputs(s ? s : "", stdout); }
static void qiu_print_float(qiu_float v) {
    char b[64];
    snprintf(b, sizeof b, "%.15g", v);
    if (!strpbrk(b, ".eEnN")) strcat(b, ".0");
    fputs(b, stdout);
}

static void qiu_print_sep(void) { fputc(' ', stdout); }
static void qiu_print_end(void) { fputc('\n', stdout); }

/* ------------------------------------------------------------ 数组 */
typedef struct {
    void*    data;
    qiu_int  len;
    qiu_int  cap;
    int32_t  elem_size;
} qiu_arr;

static qiu_arr qiu_arr_new(int32_t elem_size, qiu_int cap) {
    qiu_arr a;
    a.elem_size = elem_size;
    a.len = 0;
    a.cap = cap > 0 ? cap : 0;
    a.data = a.cap ? qiu_alloc((size_t)elem_size * (size_t)a.cap) : NULL;
    return a;
}

static void qiu_arr_reserve(qiu_arr* a, qiu_int need) {
    if (a->cap >= need) return;
    qiu_int nc = a->cap ? a->cap * 2 : 8;
    while (nc < need) nc *= 2;
    void* nd = qiu_alloc((size_t)a->elem_size * (size_t)nc);
    if (a->len) memcpy(nd, a->data, (size_t)a->elem_size * (size_t)a->len);
    a->data = nd;
    a->cap  = nc;
}

static void qiu_arr_push_ptr(qiu_arr* a, const void* item) {
    qiu_arr_reserve(a, a->len + 1);
    memcpy((char*)a->data + (size_t)a->elem_size * (size_t)a->len, item, (size_t)a->elem_size);
    a->len++;
}

static void* qiu_arr_pop_ptr(qiu_arr* a) {
    if (a->len <= 0) {
        fputs("\nQIU++ 运行时错误: 对空数组执行 pop()\n", stderr);
        exit(1);
    }
    a->len--;
    return (char*)a->data + (size_t)a->elem_size * (size_t)a->len;
}

static void qiu_bound_check(qiu_arr* a, qiu_int i) {
    if (i < 0 || i >= a->len) {
        fprintf(stderr, "\nQIU++ 运行时错误: 数组下标越界（index=%lld, len=%lld）\n",
                (long long)i, (long long)a->len);
        exit(1);
    }
}

#define QIU_IDX(a, T, i)     (qiu_bound_check(&(a), (i)), ((T*)((a).data))[(i)])
#define QIU_SETIDX(a, T, i, v) do { qiu_bound_check(&(a), (i)); ((T*)((a).data))[(i)] = (v); } while (0)
#define QIU_PUSH(a, T, v)    do { T qiu__t = (v); qiu_arr_push_ptr(&(a), &qiu__t); } while (0)
#define QIU_POP(a, T)        (*((T*)qiu_arr_pop_ptr(&(a))))
#define QIU_ARR_LIT_BEGIN(T, N) ({ qiu_arr qiu__a = qiu_arr_new((int32_t)sizeof(T), (N));
#define QIU_ARR_LIT_ITEM(T, I, V) ((T*)qiu__a.data)[I] = (V);
#define QIU_ARR_LIT_END(N)      qiu__a.len = (N); qiu__a; })

/* ------------------------------------------------------------ 内置函数 */
static qiu_int qiu_abs_int(qiu_int v) { return v < 0 ? -v : v; }

static qiu_int qiu_min_int(qiu_int a, qiu_int b) { return a < b ? a : b; }
static qiu_int qiu_max_int(qiu_int a, qiu_int b) { return a > b ? a : b; }
static qiu_float qiu_min_float(qiu_float a, qiu_float b) { return a < b ? a : b; }
static qiu_float qiu_max_float(qiu_float a, qiu_float b) { return a > b ? a : b; }

static void qiu_srand_seed(void) { srand((unsigned)time(NULL)); }

static qiu_int qiu_now_ms(void) {
#ifdef _WIN32
    return (qiu_int)GetTickCount64();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (qiu_int)ts.tv_sec * 1000 + (qiu_int)(ts.tv_nsec / 1000000);
#endif
}
static qiu_int qiu_rand_int(void) { return (qiu_int)rand(); }
static qiu_int qiu_rand_range(qiu_int lo, qiu_int hi) {
    if (hi <= lo) return lo;
    return lo + (qiu_int)(rand() % (int)(hi - lo));
}

static qiu_str qiu_read_line(void) {
    char buf[8192];
    if (!fgets(buf, (int)sizeof buf, stdin)) return qiu_str_new("", 0);
    size_t n = strlen(buf);
    while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r')) buf[--n] = '\0';
    return qiu_str_new(buf, n);
}

static void qiu_fail(const char* msg) {
    fprintf(stderr, "\nQIU++ 运行时错误: %s\n", msg ? msg : "");
    exit(1);
}

static void qiu_assert(qiu_bool cond, qiu_str msg) {
    if (!cond) {
        fprintf(stderr, "\nQIU++ 断言失败: %s\n", msg ? msg : "");
        exit(1);
    }
}

static void qiu_runtime_init(void) {
#ifdef _WIN32
    SetConsoleOutputCP(65001);   /* 让控制台正确显示 UTF-8 中文 */
    SetConsoleCP(65001);
#endif
    qiu_srand_seed();
}

/* ============================================================ GUI (Win32)
 * QIU++ 的图形界面能力：窗口 + 标签 / 按钮 / 输入框 / 多行文本
 * 模型：创建控件 → gui_run 进入消息循环 → 点击时回调用户定义的 on_click(id)
 * ==========================================================================*/
#ifdef _WIN32

typedef void (*QiuClickFn)(qiu_int);

static QiuClickFn qiu_click_fn = NULL;
static HWND       qiu_main_wnd = NULL;
static HFONT      qiu_ui_font  = NULL;
static int        qiu_next_id  = 1000;

/* UTF-8 → UTF-16（Win32 宽字符 API 需要） */
static wchar_t* qiu_wide(const char* s) {
    if (!s) s = "";
    int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, NULL, 0);
    if (n <= 0) n = 1;
    wchar_t* w = (wchar_t*)qiu_alloc(sizeof(wchar_t) * (size_t)n);
    if (n > 1) MultiByteToWideChar(CP_UTF8, 0, s, -1, w, n);
    else w[0] = 0;
    return w;
}

static qiu_str qiu_utf8(const wchar_t* w) {
    if (!w) return qiu_str_new("", 0);
    int n = WideCharToMultiByte(CP_UTF8, 0, w, -1, NULL, 0, NULL, NULL);
    if (n <= 0) return qiu_str_new("", 0);
    char* s = (char*)qiu_alloc((size_t)n);
    WideCharToMultiByte(CP_UTF8, 0, w, -1, s, n, NULL, NULL);
    return s;
}

static LRESULT CALLBACK qiu_wndproc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    switch (m) {
        case WM_COMMAND:
            if (qiu_click_fn && HIWORD(wp) == BN_CLICKED)
                qiu_click_fn((qiu_int)LOWORD(wp));
            return 0;
        case WM_DESTROY:
            PostQuitMessage(0);
            return 0;
        default:
            break;
    }
    return DefWindowProcW(h, m, wp, lp);
}

static qiu_int qiu_window(qiu_str title, qiu_int w, qiu_int h) {
    static int reg = 0;
    HINSTANCE inst = GetModuleHandleW(NULL);

    if (!reg) {
        WNDCLASSEXW wc;
        memset(&wc, 0, sizeof wc);
        wc.cbSize        = sizeof wc;
        wc.lpfnWndProc   = qiu_wndproc;
        wc.hInstance     = inst;
        wc.hCursor       = LoadCursorW(NULL, IDC_ARROW);
        wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
        wc.lpszClassName = L"QiuWindowClass";
        wc.hIcon         = LoadIconW(NULL, IDI_APPLICATION);
        RegisterClassExW(&wc);
        reg = 1;
    }

    /* GUI 程序不需要控制台窗口 */
    HWND con = GetConsoleWindow();
    if (con) ShowWindow(con, SW_HIDE);

    int sw = GetSystemMetrics(SM_CXSCREEN);
    int sh = GetSystemMetrics(SM_CYSCREEN);

    RECT r;
    r.left = 0; r.top = 0;
    r.right = (LONG)w; r.bottom = (LONG)h;
    AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
    int ww = r.right - r.left;
    int wh = r.bottom - r.top;

    HWND hwnd = CreateWindowExW(0, L"QiuWindowClass", qiu_wide(title),
                                WS_OVERLAPPEDWINDOW,
                                (sw - ww) / 2, (sh - wh) / 2, ww, wh,
                                NULL, NULL, inst, NULL);
    qiu_main_wnd = hwnd;

    if (!qiu_ui_font) {
        qiu_ui_font = CreateFontW(-15, 0, 0, 0, FW_NORMAL, 0, 0, 0,
                                  DEFAULT_CHARSET, OUT_TT_PRECIS,
                                  CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
                                  DEFAULT_PITCH | FF_DONTCARE,
                                  L"Microsoft YaHei UI");
    }
    return (qiu_int)(intptr_t)hwnd;
}

static qiu_int qiu_ctl(qiu_int win, const wchar_t* cls, qiu_str text,
                       qiu_int x, qiu_int y, qiu_int w, qiu_int h, DWORD style) {
    int id = qiu_next_id++;
    HWND c = CreateWindowExW(0, cls, qiu_wide(text),
                             WS_CHILD | WS_VISIBLE | style,
                             (int)x, (int)y, (int)w, (int)h,
                             (HWND)(intptr_t)win, (HMENU)(intptr_t)id,
                             GetModuleHandleW(NULL), NULL);
    if (c && qiu_ui_font) SendMessageW(c, WM_SETFONT, (WPARAM)qiu_ui_font, TRUE);
    return (qiu_int)id;
}

static qiu_int qiu_label(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
    return qiu_ctl(win, L"STATIC", text, x, y, w, h, SS_LEFT | SS_CENTERIMAGE);
}

static qiu_int qiu_button(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
    return qiu_ctl(win, L"BUTTON", text, x, y, w, h, BS_PUSHBUTTON);
}

static qiu_int qiu_input(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
    return qiu_ctl(win, L"EDIT", text, x, y, w, h,
                   WS_BORDER | ES_AUTOHSCROLL | ES_LEFT);
}

static qiu_int qiu_textarea(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
    return qiu_ctl(win, L"EDIT", text, x, y, w, h,
                   WS_BORDER | WS_VSCROLL | ES_MULTILINE | ES_AUTOVSCROLL | ES_LEFT);
}

static void qiu_set_text(qiu_int id, qiu_str text) {
    HWND h = GetDlgItem(qiu_main_wnd, (int)id);
    if (h) SetWindowTextW(h, qiu_wide(text));
}

static void qiu_set_font(qiu_int id, qiu_int size) {
    HWND h = GetDlgItem(qiu_main_wnd, (int)id);
    if (!h) return;
    if (size < 8) size = 8;
    if (size > 72) size = 72;
    HFONT f = CreateFontW(-(int)size, 0, 0, 0, FW_NORMAL, 0, 0, 0,
                          DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
                          CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_DONTCARE,
                          L"Microsoft YaHei UI");
    SendMessageW(h, WM_SETFONT, (WPARAM)f, TRUE);
}

static qiu_str qiu_text_of(qiu_int id) {
    HWND h = GetDlgItem(qiu_main_wnd, (int)id);
    if (!h) return qiu_str_new("", 0);
    int n = GetWindowTextLengthW(h);
    if (n < 0) n = 0;
    wchar_t* buf = (wchar_t*)qiu_alloc(sizeof(wchar_t) * (size_t)(n + 2));
    GetWindowTextW(h, buf, n + 1);
    buf[n] = 0;
    return qiu_utf8(buf);
}

static void qiu_set_click(void (*fn)(qiu_int)) { qiu_click_fn = fn; }

static void qiu_gui_run(qiu_int win) {
    HWND h = (HWND)(intptr_t)win;
    if (!h) return;
    ShowWindow(h, SW_SHOW);
    UpdateWindow(h);
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
}

#endif /* _WIN32 */

/* -------------------------------------------------- GUI stub（Linux C 后端）
 * Windows 版 GUI API 依赖 Win32。Linux 版提供同签名空实现，保证生成的 C
 * 代码可编译链接；GUI 程序会打印提示，非 GUI 程序不受影响。
 */
#ifndef _WIN32
typedef void (*QiuClickFn)(qiu_int);
static void qiu_set_click(QiuClickFn fn) { (void)fn; }
static qiu_int qiu_window(qiu_str title, qiu_int w, qiu_int h) {
 (void)title; (void)w; (void)h;
 fprintf(stderr, "QIU++ GUI API 在 Linux C 后端为 stub（无窗口输出）\n");
 return 0;
}
static qiu_int qiu_label(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
 (void)win; (void)text; (void)x; (void)y; (void)w; (void)h; return 0;
}
static qiu_int qiu_button(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
 (void)win; (void)text; (void)x; (void)y; (void)w; (void)h; return 0;
}
static qiu_int qiu_input(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
 (void)win; (void)text; (void)x; (void)y; (void)w; (void)h; return 0;
}
static qiu_int qiu_textarea(qiu_int win, qiu_str text, qiu_int x, qiu_int y, qiu_int w, qiu_int h) {
 (void)win; (void)text; (void)x; (void)y; (void)w; (void)h; return 0;
}
static void qiu_set_text(qiu_int id, qiu_str text) { (void)id; (void)text; }
static void qiu_set_font(qiu_int id, qiu_int size) { (void)id; (void)size; }
static qiu_str qiu_text_of(qiu_int id) { (void)id; return ""; }
static void qiu_gui_run(qiu_int win) { (void)win; }
#endif /* !_WIN32 */

#endif /* QIU_RUNTIME_H */
