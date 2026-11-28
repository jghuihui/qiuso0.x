/* ============================================================================
 *  QIU++ 原生后端 —— 从 AST 直接生成 x86 / x86-64 机器码
 *
 *  不经 C，不调 gcc，自己拼 PE。
 *
 *  求值模型
 *    · 表达式结果在 RAX（整数/指针）或 XMM0（float）
 *    · 中间值存栈帧底部临时槽，RSP 在函数体内恒定，保证调用对齐
 *
 *  调用约定（自定义）
 *    · 参数按位置放在调用者栈上，每槽 8/4 字节，从右往左求值
 *    · 被调用者通过 [rbp+16+8*i]（x64）或 [ebp+8+4*i]（x86）读取
 *
 *  本后端的语言子集
 *    x64 : int / float / bool / string，完整控制流与函数，字符串拼接
 *    x86 : int / bool / string（无 float）
 *    两个架构暂不支持数组，遇到时报错并提示使用 C 后端
 * ==========================================================================*/
#include "qiu.h"
#include "asm.h"
#include "pe.h"

#define FRAME_SIZE  4096
#define MAX_LOOP    64

/* ------------------------------------------------------------------ 结构 */
typedef struct NVar {
    char*        name;
    Type*        type;
    int          off;      /* 局部：rbp 偏移；全局：.data 槽号 */
    bool         is_const;
    struct NVar* next;
} NVar;

typedef struct NScope {
    NVar*          vars;
    struct NScope* parent;
} NScope;

typedef struct FnEnt {
    char*         name;
    Func*         fn;
    int32_t       label;
    struct FnEnt* next;
} FnEnt;

typedef struct {
    Asm         as;
    Program*    prog;
    SourceFile* sf;
    int         is64;

    uint8_t*    rdata;
    int32_t     rlen, rcap;
    int32_t*    str_offs;
    int32_t     nstr, capstr;

    int32_t*    gvar_offs;
    int32_t     ngvar, capgvar;

    NScope*     scope;
    NScope*     global_scope;
    Func*       cur_fn;
    int         local_used;
    int         temp_used;

    int         loop_depth;
    int32_t     loop_start[MAX_LOOP];
    int32_t     loop_end[MAX_LOOP];

    FnEnt*      funcs;

    int32_t     s_fmt_int, s_fmt_float, s_fmt_str;
    int32_t     s_space, s_nl, s_true, s_false, s_dot0;

    int32_t     L_print_int, L_print_float, L_print_str, L_print_bool;
    int32_t     L_int2str, L_float2str, L_strcat;
    int32_t     L_entry;
} Gen;

enum {
    IMP_PRINTF = 0, IMP_SPRINTF, IMP_CALLOC, IMP_STRTOL, IMP_EXIT,
    IMP_STRLEN, IMP_MEMCPY, IMP_POW, IMP_STRTOD, IMP_STRTOLL, IMP_STRCMP,
    IMP_STRCHR, IMP_STRCAT,
    IMP_COUNT
};

static const char* const IMPORT_NAMES[IMP_COUNT] = {
    "printf", "sprintf", "calloc", "strtol", "exit",
    "strlen", "memcpy", "pow", "strtod", "_strtoi64", "strcmp",
    "strchr", "strcat"
};

/* ------------------------------------------------------------------ 基础 */
static void* xr(void* p, size_t n) {
    void* q = realloc(p, n ? n : 1);
    if (!q) { fputs("qiuc: 内存不足\n", stderr); exit(1); }
    return q;
}

static int32_t add_str(Gen* g, const char* s, int len) {
    if (g->nstr >= g->capstr) {
        g->capstr = g->capstr ? g->capstr * 2 : 64;
        g->str_offs = (int32_t*)xr(g->str_offs, sizeof(int32_t) * (size_t)g->capstr);
    }
    if (g->rlen + len + 1 > g->rcap) {
        g->rcap = g->rcap ? g->rcap * 2 : 4096;
        while (g->rlen + len + 1 > g->rcap) g->rcap *= 2;
        g->rdata = (uint8_t*)xr(g->rdata, (size_t)g->rcap);
    }
    int32_t off = g->rlen;
    if (len > 0) memcpy(g->rdata + g->rlen, s, (size_t)len);
    g->rlen += len;
    g->rdata[g->rlen++] = 0;
    g->str_offs[g->nstr] = off;
    return g->nstr++;
}

static int32_t add_cstr(Gen* g, const char* s) { return add_str(g, s, (int)strlen(s)); }

static void push_scope(Gen* g) {
    NScope* s = (NScope*)xcalloc(1, sizeof(NScope));
    s->parent = g->scope;
    g->scope  = s;
}

static void pop_scope(Gen* g) { g->scope = g->scope->parent; }

static NVar* find_local(Gen* g, const char* name) {
    for (NScope* s = g->scope; s && s != g->global_scope; s = s->parent)
        for (NVar* v = s->vars; v; v = v->next)
            if (strcmp(v->name, name) == 0) return v;
    return NULL;
}

static NVar* find_global(Gen* g, const char* name) {
    for (NVar* v = g->global_scope->vars; v; v = v->next)
        if (strcmp(v->name, name) == 0) return v;
    return NULL;
}

static NVar* find_var(Gen* g, const char* name, bool* is_global) {
    NVar* v = find_local(g, name);
    if (v) { *is_global = false; return v; }
    v = find_global(g, name);
    if (v) { *is_global = true; return v; }
    return NULL;
}

static NVar* decl_local(Gen* g, const char* name, Type* t, bool is_const, int line, int col) {
    if (find_local(g, name))
        diag_fatal(g->sf, line, col, "重复声明：'%s' 在当前作用域已存在", name);
    g->local_used += 8;
    if (g->local_used + 256 > FRAME_SIZE)
        diag_fatal(g->sf, line, col,
                   "函数局部变量过多（原生后端上限 %d 个）",
                   (FRAME_SIZE - 256) / 8);
    NVar* v = (NVar*)xcalloc(1, sizeof(NVar));
    v->name     = xstrdup(name);
    v->type     = t;
    v->off      = -g->local_used;
    v->is_const = is_const;
    v->next     = g->scope->vars;
    g->scope->vars = v;
    return v;
}

static NVar* decl_global(Gen* g, const char* name, Type* t, bool is_const) {
    if (g->ngvar >= g->capgvar) {
        g->capgvar = g->capgvar ? g->capgvar * 2 : 32;
        g->gvar_offs = (int32_t*)xr(g->gvar_offs, sizeof(int32_t) * (size_t)g->capgvar);
    }
    int gid = g->ngvar++;
    g->gvar_offs[gid] = gid * 8;

    NVar* v = (NVar*)xcalloc(1, sizeof(NVar));
    v->name     = xstrdup(name);
    v->type     = t;
    v->off      = gid;
    v->is_const = is_const;
    v->next     = g->global_scope->vars;
    g->global_scope->vars = v;
    return v;
}

static int alloc_temp(Gen* g, int line, int col) {
    g->temp_used += 8;
    if (g->local_used + g->temp_used + 256 > FRAME_SIZE)
        diag_fatal(g->sf, line, col, "表达式嵌套过深，超出栈帧预算");
    return -FRAME_SIZE + (g->temp_used - 8);
}

static FnEnt* find_func(Gen* g, const char* name) {
    for (FnEnt* f = g->funcs; f; f = f->next)
        if (strcmp(f->name, name) == 0) return f;
    return NULL;
}

static bool is_flt(Type* t) { return t && t->kind == TY_FLOAT; }

static Type* infer(Gen* g, Expr* e);

/* ------------------------------------------------------------------ 前向 */
static void gen_expr(Gen* g, Expr* e);
static void gen_stmt(Gen* g, Stmt* s);

/* ------------------------------------------------------------------ 类型推断 */
static Type* infer(Gen* g, Expr* e) {
    if (!e) return &TY_VOID_S;
    if (e->type) return e->type;

    switch (e->kind) {
        case EX_INT:   e->type = &TY_INT_S;    break;
        case EX_FLOAT: e->type = &TY_FLOAT_S;  break;
        case EX_STR:   e->type = &TY_STRING_S; break;
        case EX_BOOL:  e->type = &TY_BOOL_S;   break;

        case EX_IDENT: {
            bool gl = false;
            NVar* v = find_var(g, e->name, &gl);
            if (!v) diag_fatal(g->sf, e->line, e->col, "未定义的变量 '%s'", e->name);
            e->type = v->type;
            break;
        }
        case EX_BINARY: {
            Type* A = infer(g, e->a);
            Type* B = infer(g, e->b);
            switch (e->op) {
                case TK_PLUS:
                    if (A->kind == TY_STRING || B->kind == TY_STRING) { e->type = &TY_STRING_S; break; }
                    /* fallthrough */
                case TK_MINUS: case TK_STAR: case TK_SLASH:
                    e->type = (A->kind == TY_FLOAT || B->kind == TY_FLOAT) ? &TY_FLOAT_S : &TY_INT_S;
                    break;
                case TK_PERCENT:
                    e->type = &TY_INT_S; break;
                default:
                    e->type = &TY_BOOL_S; break;
            }
            break;
        }
        case EX_UNARY:
            e->type = (e->op == TK_BANG) ? &TY_BOOL_S : infer(g, e->a);
            break;
        case EX_ASSIGN:
            e->type = infer(g, e->a);
            break;

        case EX_INDEX:
            diag_fatal(g->sf, e->line, e->col,
                       "原生后端暂不支持数组下标（请用 --backend c 走 gcc 后端）");
            break;
        case EX_ARRAYLIT:
            diag_fatal(g->sf, e->line, e->col,
                       "原生后端暂不支持数组字面量（请用 --backend c 走 gcc 后端）");
            break;

        case EX_CALL: {
            const char* n = e->name;
            if (!strcmp(n, "len"))   { e->type = &TY_INT_S;    break; }
            if (!strcmp(n, "str"))   { e->type = &TY_STRING_S; break; }
            if (!strcmp(n, "int"))   { e->type = &TY_INT_S;    break; }
            if (!strcmp(n, "float")) { e->type = &TY_FLOAT_S;  break; }
            if (!strcmp(n, "bool"))  { e->type = &TY_BOOL_S;   break; }
            if (!strcmp(n, "sqrt") || !strcmp(n, "pow")) { e->type = &TY_FLOAT_S; break; }
            if (!strcmp(n, "abs"))   { e->type = infer(g, e->items[0]); break; }
            if (!strcmp(n, "print") || !strcmp(n, "write") || !strcmp(n, "assert")) {
                e->type = &TY_VOID_S; break;
            }
            FnEnt* f = find_func(g, n);
            if (!f) diag_fatal(g->sf, e->line, e->col, "未定义的函数 '%s'", n);
            e->type = f->fn->ret_type ? f->fn->ret_type : &TY_VOID_S;
            break;
        }
        default: e->type = &TY_INT_S; break;
    }
    return e->type;
}

/* ------------------------------------------------------------------ 辅助 */
/* 把 rax/xmm0 存进新临时槽，返回槽偏移 */
static int spill(Gen* g, Type* t, int line, int col) {
    int off = alloc_temp(g, line, col);
    if (is_flt(t)) asm_movsd_local_x(&g->as, off, 0);
    else           asm_mov_local_r(&g->as, off, RAX);
    return off;
}

/* 值 → 字符串（结果在 RAX） */
static void to_string(Gen* g, Type* t) {
    Asm* a = &g->as;
    if (t->kind == TY_STRING) return;
    if (t->kind == TY_INT)    { asm_call_label(a, g->L_int2str);   return; }
    if (t->kind == TY_FLOAT)  { asm_call_label(a, g->L_float2str); return; }
    if (t->kind == TY_BOOL) {
        int32_t Lf = asm_label(a), Le = asm_label(a);
        asm_test_rr(a, RAX, RAX);
        asm_jcc(a, CC_E, Lf);
        asm_lea_str(a, RAX, g->s_true);
        asm_jmp(a, Le);
        asm_bind(a, Lf);
        asm_lea_str(a, RAX, g->s_false);
        asm_bind(a, Le);
        return;
    }
}

/* ------------------------------------------------------------------ 二元 */
static void gen_binary(Gen* g, Expr* e) {
    Asm* a = &g->as;
    Type* A = infer(g, e->a);
    Type* B = infer(g, e->b);
    int mark = g->temp_used;

    /* --- 字符串拼接 --- */
    if (e->op == TK_PLUS && (A->kind == TY_STRING || B->kind == TY_STRING)) {
        gen_expr(g, e->a);
        to_string(g, A);
        int t1 = spill(g, &TY_STRING_S, e->line, e->col);

        gen_expr(g, e->b);
        to_string(g, B);

        int slot  = g->is64 ? 8 : 4;
        int area  = ((2 * slot) + 15) / 16 * 16;
        asm_sub_imm(a, RSP, area);
        asm_mov_local_r(a, -FRAME_SIZE - area + slot * 1, RAX);   /* arg1 = b */
        asm_mov_r_local(a, RAX, t1);                              /* rax = a */
        asm_mov_local_r(a, -FRAME_SIZE - area + slot * 0, RAX);   /* arg0 = a */
        asm_call_label(a, g->L_strcat);
        asm_add_imm(a, RSP, area);

        g->temp_used = mark;
        return;
    }

    bool flt = is_flt(A) || is_flt(B);
    bool cmp = (e->op == TK_EQ || e->op == TK_NE || e->op == TK_LT ||
                e->op == TK_GT || e->op == TK_LE || e->op == TK_GE);

    if (flt) {
        gen_expr(g, e->a);
        if (!is_flt(A)) asm_cvtsi2sd(a, 0, RAX);
        int t1 = spill(g, &TY_FLOAT_S, e->line, e->col);
        gen_expr(g, e->b);
        if (!is_flt(B)) asm_cvtsi2sd(a, 0, RAX);

        asm_movsd_x_local(a, 1, t1);         /* xmm1 = a, xmm0 = b */
        if (!cmp) {
            switch (e->op) {
                case TK_PLUS:  asm_addsd(a, 1, 0); break;
                case TK_MINUS: asm_subsd(a, 1, 0); break;
                case TK_STAR:  asm_mulsd(a, 1, 0); break;
                case TK_SLASH: asm_divsd(a, 1, 0); break;
                default: break;
            }
            asm_movsd_rr(a, 0, 1);
        } else {
            asm_ucomisd(a, 1, 0);
            int cc = CC_E;
            switch (e->op) {
                case TK_EQ: cc = CC_E;  break;
                case TK_NE: cc = CC_NE; break;
                case TK_LT: cc = CC_B;  break;
                case TK_GT: cc = CC_A;  break;
                case TK_LE: cc = CC_BE; break;
                case TK_GE: cc = CC_AE; break;
                default: break;
            }
            asm_setcc(a, cc, RAX);
            asm_movzx8(a, RAX);
        }
        g->temp_used = mark;
        return;
    }

    /* --- 整数 / 字符串比较 --- */
    bool strcmp_ = (A->kind == TY_STRING && B->kind == TY_STRING);

    /* 立即数优化：右操作数是 32 位以内常量时，直接编码进指令，省掉临时槽往返 */
    if (!strcmp_ && e->b->kind == EX_INT &&
        e->b->ival >= INT32_MIN && e->b->ival <= INT32_MAX &&
        (e->op == TK_PLUS || e->op == TK_MINUS || e->op == TK_EQ || e->op == TK_NE ||
         e->op == TK_LT || e->op == TK_GT || e->op == TK_LE || e->op == TK_GE)) {
        int32_t imm = (int32_t)e->b->ival;
        gen_expr(g, e->a);

        if (e->op == TK_PLUS)       { asm_add_imm(a, RAX, imm); }
        else if (e->op == TK_MINUS) { asm_sub_imm(a, RAX, imm); }
        else {
            asm_cmp_imm(a, RAX, imm);
            int cc = CC_E;
            switch (e->op) {
                case TK_EQ: cc = CC_E;  break;
                case TK_NE: cc = CC_NE; break;
                case TK_LT: cc = CC_L;  break;
                case TK_GT: cc = CC_G;  break;
                case TK_LE: cc = CC_LE; break;
                case TK_GE: cc = CC_GE; break;
                default: break;
            }
            asm_setcc(a, cc, RAX);
            asm_movzx8(a, RAX);
        }
        g->temp_used = mark;
        return;
    }

    /* 变量右操作数优化：直接把变量读进 RCX，省掉一次临时槽往返 */
    if (!strcmp_ && e->b->kind == EX_IDENT && e->b->type &&
        (e->b->type->kind == TY_INT || e->b->type->kind == TY_BOOL) &&
        (e->op == TK_PLUS || e->op == TK_MINUS || e->op == TK_STAR ||
         e->op == TK_EQ || e->op == TK_NE || e->op == TK_LT ||
         e->op == TK_GT || e->op == TK_LE || e->op == TK_GE)) {
        bool gl2 = false;
        NVar* bv = find_var(g, e->b->name, &gl2);
        if (bv) {
            gen_expr(g, e->a);
            if (gl2) asm_mov_r_global(a, RCX, bv->off);
            else     asm_mov_r_local(a, RCX, bv->off);

            if (e->op == TK_PLUS)       { asm_add_rr(a, RAX, RCX); }
            else if (e->op == TK_MINUS) { asm_sub_rr(a, RAX, RCX); }
            else if (e->op == TK_STAR)  { asm_imul_rr(a, RAX, RCX); }
            else {
                asm_cmp_rr(a, RAX, RCX);
                int cc = CC_E;
                switch (e->op) {
                    case TK_EQ: cc = CC_E;  break;
                    case TK_NE: cc = CC_NE; break;
                    case TK_LT: cc = CC_L;  break;
                    case TK_GT: cc = CC_G;  break;
                    case TK_LE: cc = CC_LE; break;
                    case TK_GE: cc = CC_GE; break;
                    default: break;
                }
                asm_setcc(a, cc, RAX);
                asm_movzx8(a, RAX);
            }
            g->temp_used = mark;
            return;
        }
    }

    gen_expr(g, e->a);
    int t1 = spill(g, &TY_INT_S, e->line, e->col);
    gen_expr(g, e->b);                 /* 此时 RAX = b */

    if (strcmp_) {
        if (g->is64) {
            asm_mov_rr(a, RDX, RAX);            /* rdx = b */
            asm_mov_r_local(a, RCX, t1);        /* rcx = a */
            asm_call_import(a, IMP_STRCMP);
        } else {
            asm_push(a, RAX);                   /* b */
            asm_mov_r_local(a, RAX, t1);
            asm_push(a, RAX);                   /* a */
            asm_call_import(a, IMP_STRCMP);
            asm_add_imm(a, RSP, 8);
        }
        asm_cmp_imm(a, RAX, 0);
        int cc = CC_E;
        switch (e->op) {
            case TK_EQ: cc = CC_E;  break;
            case TK_NE: cc = CC_NE; break;
            case TK_LT: cc = CC_L;  break;
            case TK_GT: cc = CC_G;  break;
            case TK_LE: cc = CC_LE; break;
            case TK_GE: cc = CC_GE; break;
            default: cc = CC_E; break;
        }
        asm_setcc(a, cc, RAX);
        asm_movzx8(a, RAX);
        g->temp_used = mark;
        return;
    }

    asm_mov_rr(a, RCX, RAX);           /* rcx = b */
    asm_mov_r_local(a, RAX, t1);       /* rax = a */

    switch (e->op) {
        case TK_PLUS:  asm_add_rr(a, RAX, RCX); break;
        case TK_MINUS: asm_sub_rr(a, RAX, RCX); break;
        case TK_STAR:  asm_imul_rr(a, RAX, RCX); break;
        case TK_SLASH: asm_cqo(a); asm_idiv(a, RCX); break;
        case TK_PERCENT: asm_cqo(a); asm_idiv(a, RCX); asm_mov_rr(a, RAX, RDX); break;
        case TK_EQ: case TK_NE: case TK_LT: case TK_GT: case TK_LE: case TK_GE: {
            asm_cmp_rr(a, RAX, RCX);
            int cc = CC_E;
            switch (e->op) {
                case TK_EQ: cc = CC_E;  break;
                case TK_NE: cc = CC_NE; break;
                case TK_LT: cc = CC_L;  break;
                case TK_GT: cc = CC_G;  break;
                case TK_LE: cc = CC_LE; break;
                case TK_GE: cc = CC_GE; break;
                default: break;
            }
            asm_setcc(a, cc, RAX);
            asm_movzx8(a, RAX);
            break;
        }
        default: break;
    }
    g->temp_used = mark;
}

/* ------------------------------------------------------------------ 逻辑 */
static void gen_logic(Gen* g, Expr* e) {
    Asm* a = &g->as;
    int32_t Lend = asm_label(a);
    int32_t Lfalse = asm_label(a);

    gen_expr(g, e->a);
    asm_test_rr(a, RAX, RAX);
    if (e->op == TK_ANDAND) asm_jcc(a, CC_E, Lfalse);
    else                    asm_jcc(a, CC_NE, Lend);

    gen_expr(g, e->b);
    asm_test_rr(a, RAX, RAX);
    asm_setcc(a, CC_NE, RAX);
    asm_movzx8(a, RAX);
    if (e->op == TK_ANDAND) asm_jmp(a, Lend);

    asm_bind(a, Lfalse);
    asm_mov_ri(a, RAX, 0);
    asm_bind(a, Lend);
}

/* ------------------------------------------------------------------ 打印 */
static void gen_print_value(Gen* g, Expr* e) {
    Asm* a = &g->as;
    Type* t = infer(g, e);
    gen_expr(g, e);
    switch (t->kind) {
        case TY_INT:    asm_call_label(a, g->L_print_int);   break;
        case TY_FLOAT:  asm_call_label(a, g->L_print_float); break;
        case TY_BOOL:   asm_call_label(a, g->L_print_bool);  break;
        case TY_STRING: asm_call_label(a, g->L_print_str);   break;
        default: break;
    }
}

/* ------------------------------------------------------------------ 内置 */
static void gen_builtin(Gen* g, Expr* e, bool* handled) {
    Asm* a = &g->as;
    *handled = true;
    const char* n = e->name;

    if (!strcmp(n, "print") || !strcmp(n, "write")) {
        for (int i = 0; i < e->nitems; i++) {
            if (i > 0) {
                asm_lea_str(a, RAX, g->s_space);
                asm_call_label(a, g->L_print_str);
            }
            gen_print_value(g, e->items[i]);
        }
        if (!strcmp(n, "print")) {
            asm_lea_str(a, RAX, g->s_nl);
            asm_call_label(a, g->L_print_str);
        }
        return;
    }

    if (!strcmp(n, "len")) {
        Type* t = infer(g, e->items[0]);
        gen_expr(g, e->items[0]);
        if (t->kind == TY_STRING) {
            asm_mov_rr(a, RCX, RAX);
            asm_call_import(a, IMP_STRLEN);
        } else {
            diag_fatal(g->sf, e->line, e->col,
                       "原生后端暂不支持 len(数组)（请用 --backend c）");
        }
        return;
    }

    if (!strcmp(n, "str")) {
        Type* t = infer(g, e->items[0]);
        gen_expr(g, e->items[0]);
        to_string(g, t);
        return;
    }

    if (!strcmp(n, "int")) {
        Type* t = infer(g, e->items[0]);
        gen_expr(g, e->items[0]);
        if (t->kind == TY_FLOAT)       asm_cvttsd2si(a, RAX, 0);
        else if (t->kind == TY_BOOL)   { /* 已是 0/1 */ }
        else if (t->kind == TY_STRING) {
            if (g->is64) {
                asm_mov_rr(a, RCX, RAX);
                asm_mov_ri(a, RDX, 0);
                asm_call_import(a, IMP_STRTOLL);
            } else {
                asm_mov_ri(a, RDX, 0);
                asm_push(a, RDX);
                asm_push(a, RAX);
                asm_call_import(a, IMP_STRTOL);
                asm_add_imm(a, RSP, 8);
            }
        }
        return;
    }

    if (!strcmp(n, "float")) {
        Type* t = infer(g, e->items[0]);
        if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
        gen_expr(g, e->items[0]);
        if (t->kind == TY_INT || t->kind == TY_BOOL) asm_cvtsi2sd(a, 0, RAX);
        else if (t->kind == TY_STRING) { asm_mov_rr(a, RCX, RAX); asm_call_import(a, IMP_STRTOD); }
        return;
    }

    if (!strcmp(n, "bool")) {
        gen_expr(g, e->items[0]);
        asm_cmp_imm(a, RAX, 0);
        asm_setcc(a, CC_NE, RAX);
        asm_movzx8(a, RAX);
        return;
    }

    if (!strcmp(n, "abs")) {
        Type* t = infer(g, e->items[0]);
        gen_expr(g, e->items[0]);
        if (is_flt(t)) {
            asm_movq_xr(a, RDX, 0);
            asm_mov_ri(a, RCX, 0x7fffffffffffffffLL);
            asm_and_rr(a, RDX, RCX);
            asm_movq_rx(a, 0, RDX);
        } else {
            asm_mov_rr(a, RCX, RAX);
            asm_sar_imm(a, RCX, g->is64 ? 63 : 31);
            asm_xor_rr(a, RAX, RCX);
            asm_sub_rr(a, RAX, RCX);
        }
        return;
    }

    if (!strcmp(n, "sqrt")) {
        if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
        gen_expr(g, e->items[0]);
        if (!is_flt(infer(g, e->items[0]))) asm_cvtsi2sd(a, 0, RAX);
        asm_sqrtsd(a, 0, 0);
        return;
    }

    if (!strcmp(n, "pow")) {
        if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
        int mark = g->temp_used;
        gen_expr(g, e->items[0]);
        if (!is_flt(infer(g, e->items[0]))) asm_cvtsi2sd(a, 0, RAX);
        int t1 = alloc_temp(g, e->line, e->col);
        asm_movsd_local_x(a, t1, 0);
        gen_expr(g, e->items[1]);
        if (!is_flt(infer(g, e->items[1]))) asm_cvtsi2sd(a, 0, RAX);
        asm_movsd_rr(a, 1, 0);
        asm_movsd_x_local(a, 0, t1);
        asm_call_import(a, IMP_POW);
        g->temp_used = mark;
        return;
    }

    if (!strcmp(n, "exit")) {
        gen_expr(g, e->items[0]);
        if (g->is64) {
            asm_mov_rr(a, RCX, RAX);
        } else {
            asm_push(a, RAX);
        }
        asm_call_import(a, IMP_EXIT);
        return;
    }

    *handled = false;
}

/* ------------------------------------------------------------------ 表达式 */
static void gen_expr(Gen* g, Expr* e) {
    Asm* a = &g->as;
    if (!e) { asm_mov_ri(a, RAX, 0); return; }
    infer(g, e);

    switch (e->kind) {
        case EX_INT:
            asm_mov_ri(a, RAX, e->ival);
            break;

        case EX_FLOAT: {
            if (!g->is64)
                diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float 字面量");
            union { double d; uint64_t u; } cv;
            cv.d = e->fval;
            asm_mov_ri(a, RAX, (int64_t)cv.u);
            asm_movq_rx(a, 0, RAX);
            break;
        }
        case EX_STR:
            asm_lea_str(a, RAX, add_str(g, e->sval ? e->sval : "", e->slen));
            break;

        case EX_BOOL:
            asm_mov_ri(a, RAX, e->bval ? 1 : 0);
            break;

        case EX_IDENT: {
            bool gl = false;
            NVar* v = find_var(g, e->name, &gl);
            if (!v) { asm_mov_ri(a, RAX, 0); break; }
            if (gl) asm_mov_r_global(a, RAX, v->off);
            else    asm_mov_r_local(a, RAX, v->off);
            if (is_flt(v->type)) asm_movq_rx(a, 0, RAX);   /* 位模式 → xmm0 */
            break;
        }
        case EX_BINARY:
            if (e->op == TK_ANDAND || e->op == TK_OROR) gen_logic(g, e);
            else gen_binary(g, e);
            break;

        case EX_UNARY:
            gen_expr(g, e->a);
            if (e->op == TK_MINUS) {
                if (is_flt(e->a->type)) {
                    if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
                    asm_movq_xr(a, RDX, 0);
                    asm_mov_ri(a, RCX, (int64_t)0x8000000000000000ULL);
                    asm_xor_rr(a, RDX, RCX);
                    asm_movq_rx(a, 0, RDX);
                } else {
                    asm_neg(a, RAX);
                }
            } else {
                asm_test_rr(a, RAX, RAX);
                asm_setcc(a, CC_E, RAX);
                asm_movzx8(a, RAX);
            }
            break;

        case EX_ASSIGN: {
            if (e->a->kind != EX_IDENT) break;
            bool gl = false;
            NVar* v = find_var(g, e->a->name, &gl);
            if (!v) break;
            int mark = g->temp_used;

            gen_expr(g, e->b);
            if (is_flt(v->type) && !is_flt(infer(g, e->b)))
                asm_cvtsi2sd(a, 0, RAX);

            if (e->op == TK_ASSIGN) {
                if (is_flt(v->type)) {
                    if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
                    if (gl) {
                        asm_movq_xr(a, RCX, 0);
                        asm_mov_global_r(a, v->off, RCX);
                    } else {
                        asm_movsd_local_x(a, v->off, 0);
                    }
                } else {
                    if (gl) asm_mov_global_r(a, v->off, RAX);
                    else    asm_mov_local_r(a, v->off, RAX);
                }
            } else if (is_flt(v->type)) {
                /* 浮点复合赋值：在 XMM 里做 */
                if (!g->is64) diag_fatal(g->sf, e->line, e->col, "x86 后端暂不支持 float");
                if (gl) {
                    asm_mov_r_global(a, RAX, v->off);
                    asm_movq_rx(a, 1, RAX);
                } else {
                    asm_movsd_x_local(a, 1, v->off);
                }
                switch (e->op) {
                    case TK_PLUS_EQ:  asm_addsd(a, 1, 0); break;
                    case TK_MINUS_EQ: asm_subsd(a, 1, 0); break;
                    case TK_STAR_EQ:  asm_mulsd(a, 1, 0); break;
                    case TK_SLASH_EQ: asm_divsd(a, 1, 0); break;
                    default: break;
                }
                if (gl) {
                    asm_movq_xr(a, RAX, 1);
                    asm_mov_global_r(a, v->off, RAX);
                } else {
                    asm_movsd_local_x(a, v->off, 1);
                }
                asm_movsd_rr(a, 0, 1);
            } else {
                int rhs = spill(g, &TY_INT_S, e->line, e->col);
                if (e->op == TK_SLASH_EQ) {
                    /* a /= b → a = a / b */
                    if (gl) asm_mov_r_global(a, RCX, v->off);
                    else    asm_mov_r_local(a, RCX, v->off);
                    asm_mov_r_local(a, RDX, rhs);
                    asm_mov_rr(a, RAX, RCX);
                    asm_cqo(a);
                    asm_idiv(a, RDX);
                } else {
                    if (gl) asm_mov_r_global(a, RCX, v->off);
                    else    asm_mov_r_local(a, RCX, v->off);
                    asm_mov_r_local(a, RAX, rhs);
                    switch (e->op) {
                        case TK_PLUS_EQ:  asm_add_rr(a, RCX, RAX);  break;
                        case TK_MINUS_EQ: asm_sub_rr(a, RCX, RAX);  break;
                        case TK_STAR_EQ:  asm_imul_rr(a, RCX, RAX); break;
                        default: break;
                    }
                    asm_mov_rr(a, RAX, RCX);
                }
                if (gl) asm_mov_global_r(a, v->off, RAX);
                else    asm_mov_local_r(a, v->off, RAX);
            }
            g->temp_used = mark;
            break;
        }

        case EX_CALL: {
            bool handled = false;
            gen_builtin(g, e, &handled);
            if (handled) break;

            FnEnt* f = find_func(g, e->name);
            if (!f) { asm_mov_ri(a, RAX, 0); break; }

            int n = e->nitems;
            int mark = g->temp_used;

            if (g->is64) {
                int area = ((n * 8) + 15) / 16 * 16;
                if (area == 0) area = 16;
                asm_sub_imm(a, RSP, area);
                for (int i = n - 1; i >= 0; i--) {
                    Type* at = infer(g, e->items[i]);
                    gen_expr(g, e->items[i]);
                    if (is_flt(at)) asm_movsd_local_x(a, -FRAME_SIZE - area + i * 8, 0);
                    else            asm_mov_local_r(a, -FRAME_SIZE - area + i * 8, RAX);
                }
                asm_call_label(a, f->label);
                asm_add_imm(a, RSP, area);
            } else {
                for (int i = n - 1; i >= 0; i--) {
                    gen_expr(g, e->items[i]);
                    asm_push(a, RAX);
                }
                asm_call_label(a, f->label);
                if (n) asm_add_imm(a, RSP, n * 4);
            }
            g->temp_used = mark;
            break;
        }

        default:
            diag_fatal(g->sf, e->line, e->col, "原生后端暂不支持该表达式");
            break;
    }
}

/* ------------------------------------------------------------------ 语句 */
static void gen_stmt(Gen* g, Stmt* s) {
    Asm* a = &g->as;

    switch (s->kind) {
        case ST_LET: {
            if (s->is_global) {
                NVar* gv = find_global(g, s->name);
                if (!gv || !s->init) return;
                gen_expr(g, s->init);
                if (is_flt(gv->type) && !is_flt(infer(g, s->init))) asm_cvtsi2sd(a, 0, RAX);
                if (is_flt(gv->type)) {
                    asm_movq_xr(a, RCX, 0);
                    asm_mov_global_r(a, gv->off, RCX);
                } else {
                    asm_mov_global_r(a, gv->off, RAX);
                }
                return;
            }

            Type* t = s->decl_type;
            NVar* v = decl_local(g, s->name, t ? t : &TY_INT_S, s->let_kind == 2, s->line, s->col);
            if (!s->init) {
                asm_mov_ri(a, RAX, 0);
                if (t && is_flt(t)) {
                    asm_movq_rx(a, 0, RAX);
                    asm_movsd_local_x(a, v->off, 0);
                } else {
                    asm_mov_local_r(a, v->off, RAX);
                }
                return;
            }

            gen_expr(g, s->init);
            if (!t) { t = infer(g, s->init); v->type = t; }
            if (is_flt(t) && !is_flt(infer(g, s->init))) asm_cvtsi2sd(a, 0, RAX);

            if (is_flt(t)) {
                if (!g->is64) diag_fatal(g->sf, s->line, s->col, "x86 后端暂不支持 float");
                asm_movsd_local_x(a, v->off, 0);
            } else {
                asm_mov_local_r(a, v->off, RAX);
            }
            return;
        }
        case ST_EXPR:
            gen_expr(g, s->expr);
            return;

        case ST_IF: {
            int32_t Lelse = asm_label(a), Lend = asm_label(a);
            gen_expr(g, s->cond);
            asm_test_rr(a, RAX, RAX);
            asm_jcc(a, CC_E, Lelse);
            gen_stmt(g, s->body);
            if (s->else_body) asm_jmp(a, Lend);
            asm_bind(a, Lelse);
            if (s->else_body) {
                gen_stmt(g, s->else_body);
                asm_bind(a, Lend);
            }
            return;
        }

        case ST_WHILE: {
            int32_t Lstart = asm_label(a), Lend = asm_label(a);
            asm_bind(a, Lstart);
            gen_expr(g, s->cond);
            asm_test_rr(a, RAX, RAX);
            asm_jcc(a, CC_E, Lend);
            if (g->loop_depth < MAX_LOOP) {
                g->loop_start[g->loop_depth] = Lstart;
                g->loop_end[g->loop_depth]   = Lend;
                g->loop_depth++;
            }
            gen_stmt(g, s->body);
            if (g->loop_depth > 0) g->loop_depth--;
            asm_jmp(a, Lstart);
            asm_bind(a, Lend);
            return;
        }

        case ST_FOR: {
            gen_expr(g, s->from);
            NVar* v = decl_local(g, s->var, &TY_INT_S, false, s->line, s->col);
            asm_mov_local_r(a, v->off, RAX);

            /* 上界是 32 位以内常量时，循环条件直接用立即数比较 */
            bool imm_to = (s->to->kind == EX_INT &&
                           s->to->ival >= INT32_MIN && s->to->ival <= INT32_MAX);
            int tto = 0;
            int32_t immto = 0;
            if (imm_to) {
                immto = (int32_t)s->to->ival;
            } else {
                gen_expr(g, s->to);
                tto = alloc_temp(g, s->line, s->col);
                asm_mov_local_r(a, tto, RAX);
            }

            int32_t Lstart = asm_label(a), Lend = asm_label(a);
            asm_bind(a, Lstart);
            asm_mov_r_local(a, RAX, v->off);
            if (imm_to) {
                asm_cmp_imm(a, RAX, immto);
            } else {
                asm_mov_r_local(a, RCX, tto);
                asm_cmp_rr(a, RAX, RCX);
            }
            asm_jcc(a, s->inclusive ? CC_G : CC_GE, Lend);

            if (g->loop_depth < MAX_LOOP) {
                g->loop_start[g->loop_depth] = Lstart;
                g->loop_end[g->loop_depth]   = Lend;
                g->loop_depth++;
            }
            gen_stmt(g, s->body);
            if (g->loop_depth > 0) g->loop_depth--;

            asm_mov_r_local(a, RAX, v->off);
            asm_add_imm(a, RAX, 1);
            asm_mov_local_r(a, v->off, RAX);
            asm_jmp(a, Lstart);
            asm_bind(a, Lend);
            return;
        }

        case ST_RETURN:
            if (s->ret) {
                gen_expr(g, s->ret);
                if (g->cur_fn && g->cur_fn->ret_type &&
                    is_flt(g->cur_fn->ret_type) && !is_flt(infer(g, s->ret)))
                    asm_cvtsi2sd(a, 0, RAX);
            } else {
                asm_mov_ri(a, RAX, 0);
            }
            asm_mov_rr(a, RSP, RBP);
            asm_pop(a, RBP);
            asm_ret(a);
            return;

        case ST_BREAK:
            if (g->loop_depth > 0) asm_jmp(a, g->loop_end[g->loop_depth - 1]);
            return;

        case ST_CONTINUE:
            if (g->loop_depth > 0) asm_jmp(a, g->loop_start[g->loop_depth - 1]);
            return;

        case ST_BLOCK:
            push_scope(g);
            for (int i = 0; i < s->nstmts; i++) gen_stmt(g, s->stmts[i]);
            pop_scope(g);
            return;

        default:
            return;
    }
}

/* ------------------------------------------------------------------ 运行时 */
static void rt_enter(Gen* g, int frame) {
    asm_push(&g->as, RBP);
    asm_mov_rr(&g->as, RBP, RSP);
    asm_sub_imm(&g->as, RSP, frame);
}

static void rt_leave(Gen* g) {
    asm_mov_rr(&g->as, RSP, RBP);
    asm_pop(&g->as, RBP);
    asm_ret(&g->as);
}

static void gen_runtime(Gen* g) {
    Asm* a = &g->as;
    const int is64 = g->is64;

    /* ---- print_str(rax) ---- */
    asm_bind(a, g->L_print_str);
    rt_enter(g, is64 ? 48 : 24);
    if (is64) {
        asm_mov_rr(a, RDX, RAX);
        asm_lea_str(a, RCX, g->s_fmt_str);
        asm_mov_ri(a, RAX, 0);
    } else {
        asm_push(a, RAX);
        asm_lea_str(a, RAX, g->s_fmt_str);
        asm_push(a, RAX);
    }
    asm_call_import(a, IMP_PRINTF);
    if (!is64) asm_add_imm(a, RSP, 8);
    rt_leave(g);

    /* ---- print_int(rax) ---- */
    asm_bind(a, g->L_print_int);
    rt_enter(g, is64 ? 48 : 24);
    if (is64) {
        asm_mov_rr(a, RDX, RAX);
        asm_lea_str(a, RCX, g->s_fmt_int);
        asm_mov_ri(a, RAX, 0);
    } else {
        asm_push(a, RAX);
        asm_lea_str(a, RAX, g->s_fmt_int);
        asm_push(a, RAX);
    }
    asm_call_import(a, IMP_PRINTF);
    if (!is64) asm_add_imm(a, RSP, 8);
    rt_leave(g);

    /* ---- print_float(xmm0) —— 仅 x64 ---- */
    if (is64) {
        asm_bind(a, g->L_print_float);
        rt_enter(g, 96);
        {
            int32_t Lprint = asm_label(a);
            /* sprintf(buf, "%.15g", v) */
            asm_movsd_local_x(a, -8, 0);
            asm_lea_local(a, RCX, -80);
            asm_lea_str(a, RDX, g->s_fmt_float);
            asm_movsd_x_local(a, 2, -8);
            asm_mov_r_local(a, R8, -8);
            asm_mov_ri(a, RAX, 1);
            asm_call_import(a, IMP_SPRINTF);

            /* 没有小数点和指数时补 ".0"，与 C 后端保持一致 */
            asm_lea_local(a, RCX, -80);
            asm_mov_ri(a, RDX, '.');
            asm_call_import(a, IMP_STRCHR);
            asm_test_rr(a, RAX, RAX);
            asm_jcc(a, CC_NE, Lprint);

            asm_lea_local(a, RCX, -80);
            asm_mov_ri(a, RDX, 'e');
            asm_call_import(a, IMP_STRCHR);
            asm_test_rr(a, RAX, RAX);
            asm_jcc(a, CC_NE, Lprint);

            asm_lea_local(a, RCX, -80);
            asm_lea_str(a, RDX, g->s_dot0);
            asm_call_import(a, IMP_STRCAT);

            asm_bind(a, Lprint);
            asm_lea_local(a, RAX, -80);
            asm_call_label(a, g->L_print_str);
        }
        rt_leave(g);
    } else {
        asm_bind(a, g->L_print_float);
        rt_leave(g);
    }

    /* ---- print_bool(rax) ---- */
    asm_bind(a, g->L_print_bool);
    rt_enter(g, is64 ? 48 : 24);
    {
        int32_t Lf = asm_label(a), Le = asm_label(a);
        asm_test_rr(a, RAX, RAX);
        asm_jcc(a, CC_E, Lf);
        asm_lea_str(a, RAX, g->s_true);
        asm_jmp(a, Le);
        asm_bind(a, Lf);
        asm_lea_str(a, RAX, g->s_false);
        asm_bind(a, Le);
    }
    asm_call_label(a, g->L_print_str);
    rt_leave(g);

    /* ---- int2str(rax) → rax ---- */
    asm_bind(a, g->L_int2str);
    rt_enter(g, is64 ? 64 : 40);
    if (is64) {
        asm_mov_local_r(a, -8, RAX);              /* 值 */
        asm_mov_ri(a, RCX, 32);
        asm_mov_ri(a, RDX, 1);
        asm_call_import(a, IMP_CALLOC);
        asm_mov_local_r(a, -16, RAX);             /* buf */
        asm_mov_rr(a, RCX, RAX);
        asm_lea_str(a, RDX, g->s_fmt_int);
        asm_mov_r_local(a, R8, -8);
        asm_mov_ri(a, RAX, 0);
        asm_call_import(a, IMP_SPRINTF);
        asm_mov_r_local(a, RAX, -16);
    } else {
        asm_mov_local_r(a, -8, RAX);
        asm_mov_ri(a, RDX, 1);
        asm_push(a, RDX);
        asm_mov_ri(a, RAX, 32);
        asm_push(a, RAX);
        asm_call_import(a, IMP_CALLOC);
        asm_add_imm(a, RSP, 8);
        asm_mov_local_r(a, -16, RAX);
        asm_mov_r_local(a, RAX, -8);
        asm_push(a, RAX);
        asm_lea_str(a, RAX, g->s_fmt_int);
        asm_push(a, RAX);
        asm_mov_r_local(a, RAX, -16);
        asm_push(a, RAX);
        asm_call_import(a, IMP_SPRINTF);
        asm_add_imm(a, RSP, 12);
        asm_mov_r_local(a, RAX, -16);
    }
    rt_leave(g);

    /* ---- float2str(xmm0) → rax —— 仅 x64 ---- */
    asm_bind(a, g->L_float2str);
    rt_enter(g, is64 ? 64 : 24);
    if (is64) {
        asm_movsd_local_x(a, -8, 0);
        asm_mov_ri(a, RCX, 40);
        asm_mov_ri(a, RDX, 1);
        asm_call_import(a, IMP_CALLOC);
        asm_mov_local_r(a, -16, RAX);
        asm_mov_rr(a, RCX, RAX);              /* sprintf 参数0 = buf */
        asm_lea_str(a, RDX, g->s_fmt_float);  /* 参数1 = fmt */
        asm_movsd_x_local(a, 2, -8);          /* 参数2 的浮点槽 = 值 */
        asm_mov_r_local(a, R8, -8);           /* Win64 varargs：RDX.. 之后是 R8 */
        asm_mov_ri(a, RAX, 1);
        asm_call_import(a, IMP_SPRINTF);
        asm_mov_r_local(a, RAX, -16);
    } else {
        asm_mov_ri(a, RAX, 0);
    }
    rt_leave(g);

    /* ---- strcat(a=[rbp+16], b=[rbp+24]) → rax ---- */
    asm_bind(a, g->L_strcat);
    rt_enter(g, 96);
    if (is64) {
        asm_mov_r_local(a, RCX, 16);
        asm_call_import(a, IMP_STRLEN);
        asm_mov_local_r(a, -8, RAX);              /* la */

        asm_mov_r_local(a, RCX, 24);
        asm_call_import(a, IMP_STRLEN);
        asm_mov_local_r(a, -16, RAX);             /* lb */

        asm_mov_r_local(a, RCX, -8);
        asm_add_rr(a, RCX, RAX);
        asm_add_imm(a, RCX, 1);
        asm_mov_ri(a, RDX, 1);
        asm_call_import(a, IMP_CALLOC);
        asm_mov_local_r(a, -24, RAX);             /* p */

        asm_mov_rr(a, RCX, RAX);
        asm_mov_r_local(a, RDX, 16);
        asm_mov_r_local(a, R8, -8);
        asm_call_import(a, IMP_MEMCPY);

        asm_mov_r_local(a, RCX, -24);
        asm_mov_r_local(a, RDX, -8);
        asm_add_rr(a, RCX, RDX);
        asm_mov_r_local(a, RDX, 24);
        asm_mov_r_local(a, R8, -16);
        asm_call_import(a, IMP_MEMCPY);

        asm_mov_r_local(a, RAX, -24);
    } else {
        /* ---- x86：cdecl，参数全部走栈 ---- */
        /* la = strlen(a) */
        asm_mov_r_local(a, RAX, 8);
        asm_push(a, RAX);
        asm_call_import(a, IMP_STRLEN);
        asm_add_imm(a, RSP, 4);
        asm_mov_local_r(a, -8, RAX);

        /* lb = strlen(b) */
        asm_mov_r_local(a, RAX, 12);
        asm_push(a, RAX);
        asm_call_import(a, IMP_STRLEN);
        asm_add_imm(a, RSP, 4);
        asm_mov_local_r(a, -16, RAX);

        /* p = calloc(la + lb + 1, 1) */
        asm_mov_r_local(a, RAX, -8);
        asm_mov_r_local(a, RCX, -16);
        asm_add_rr(a, RAX, RCX);
        asm_add_imm(a, RAX, 1);
        asm_mov_ri(a, RDX, 1);
        asm_push(a, RDX);
        asm_push(a, RAX);
        asm_call_import(a, IMP_CALLOC);
        asm_add_imm(a, RSP, 8);
        asm_mov_local_r(a, -24, RAX);

        /* memcpy(p, a, la) */
        asm_mov_r_local(a, RAX, -8);
        asm_push(a, RAX);
        asm_mov_r_local(a, RAX, 8);
        asm_push(a, RAX);
        asm_mov_r_local(a, RAX, -24);
        asm_push(a, RAX);
        asm_call_import(a, IMP_MEMCPY);
        asm_add_imm(a, RSP, 12);

        /* memcpy(p + la, b, lb) */
        asm_mov_r_local(a, RAX, -16);
        asm_push(a, RAX);
        asm_mov_r_local(a, RAX, 12);
        asm_push(a, RAX);
        asm_mov_r_local(a, RAX, -24);
        asm_mov_r_local(a, RCX, -8);
        asm_add_rr(a, RAX, RCX);
        asm_push(a, RAX);
        asm_call_import(a, IMP_MEMCPY);
        asm_add_imm(a, RSP, 12);

        asm_mov_r_local(a, RAX, -24);
    }
    rt_leave(g);
}

/* ------------------------------------------------------------------ 入口 */
int native_compile(Program* prog, const char* outpath, int is64, const char* src_name) {
    (void)src_name;
    Gen g;
    memset(&g, 0, sizeof(g));
    g.prog = prog;
    g.sf   = prog->sf;
    g.is64 = is64;
    asm_init(&g.as, is64);

    g.s_fmt_int   = add_cstr(&g, is64 ? "%lld" : "%d");
    g.s_fmt_float = add_cstr(&g, "%.15g");
    g.s_fmt_str   = add_cstr(&g, "%s");
    g.s_space     = add_cstr(&g, " ");
    g.s_nl        = add_cstr(&g, "\n");
    g.s_true      = add_cstr(&g, "true");
    g.s_false     = add_cstr(&g, "false");
    g.s_dot0      = add_cstr(&g, ".0");

    g.L_print_int   = asm_label(&g.as);
    g.L_print_float = asm_label(&g.as);
    g.L_print_str   = asm_label(&g.as);
    g.L_print_bool  = asm_label(&g.as);
    g.L_int2str     = asm_label(&g.as);
    g.L_float2str   = asm_label(&g.as);
    g.L_strcat      = asm_label(&g.as);
    g.L_entry       = asm_label(&g.as);

    /* 全局作用域 */
    push_scope(&g);
    g.global_scope = g.scope;

    /* 注册顶层变量 */
    for (TopItem* it = prog->head; it; it = it->next) {
        if (it->is_func) continue;
        Stmt* s = it->stmt;
        if (s->kind != ST_LET) continue;
        Type* t = s->decl_type;
        if (!t && s->init) t = infer(&g, s->init);
        if (!t) t = &TY_INT_S;
        decl_global(&g, s->name, t, s->let_kind == 2);
    }

    /* 收集函数 */
    for (TopItem* it = prog->head; it; it = it->next) {
        if (!it->is_func) continue;
        FnEnt* f = (FnEnt*)xcalloc(1, sizeof(FnEnt));
        f->name  = it->fn->name;
        f->fn    = it->fn;
        f->label = asm_label(&g.as);
        f->next  = g.funcs;
        g.funcs  = f;
    }

    gen_runtime(&g);

    /* 函数体 */
    for (FnEnt* f = g.funcs; f; f = f->next) {
        asm_bind(&g.as, f->label);
        g.cur_fn     = f->fn;
        g.local_used = 0;
        g.temp_used  = 0;
        push_scope(&g);

        rt_enter(&g, FRAME_SIZE);

        int slot = is64 ? 8 : 4;
        int pbase = is64 ? 16 : 8;      /* 返回地址 + 保存的 rbp/ebp */
        for (int i = 0; i < f->fn->nparams; i++) {
            NVar* v = decl_local(&g, f->fn->pnames[i], f->fn->ptypes[i], false,
                                 f->fn->line, f->fn->col);
            asm_mov_r_local(&g.as, RAX, pbase + i * slot);
            asm_mov_local_r(&g.as, v->off, RAX);
        }
        for (int i = 0; i < f->fn->body->nstmts; i++)
            gen_stmt(&g, f->fn->body->stmts[i]);

        asm_mov_ri(&g.as, RAX, 0);
        rt_leave(&g);
        pop_scope(&g);
    }

    /* 入口代码 */
    asm_bind(&g.as, g.L_entry);
    rt_enter(&g, FRAME_SIZE);
    g.cur_fn     = NULL;
    g.local_used = 0;
    g.temp_used  = 0;
    push_scope(&g);

    for (TopItem* it = prog->head; it; it = it->next) {
        if (it->is_func) continue;
        gen_stmt(&g, it->stmt);
    }

    /* 进程入口不能 ret —— 必须显式退出 */
    if (is64) {
        asm_mov_ri(&g.as, RCX, 0);
    } else {
        asm_mov_ri(&g.as, RAX, 0);
        asm_push(&g.as, RAX);
    }
    asm_call_import(&g.as, IMP_EXIT);

    /* 输出 PE */
    int32_t* gv = (int32_t*)xcalloc((size_t)(g.ngvar ? g.ngvar : 1), sizeof(int32_t));
    for (int i = 0; i < g.ngvar; i++) gv[i] = g.gvar_offs[i];

    uint8_t* data = NULL;
    if (g.ngvar > 0) data = (uint8_t*)xcalloc((size_t)g.ngvar * 8, 1);

    PeInput in;
    memset(&in, 0, sizeof(in));
    in.is64      = is64;
    in.text      = g.as.code;
    in.text_len  = g.as.len;
    in.rdata     = g.rdata;
    in.rdata_len = g.rlen;
    in.data      = data;
    in.data_len  = g.ngvar * 8;
    in.str_offs  = g.str_offs;
    in.nstr      = g.nstr;
    in.gvar_offs = gv;
    in.ngvar     = g.ngvar;
    in.imports   = IMPORT_NAMES;
    in.nimports  = IMP_COUNT;
    in.entry_off = g.as.labels[g.L_entry];

    int rc = pe_write_exe(outpath, &in, &g.as);

    free(data);
    free(gv);
    asm_free(&g.as);
    free(g.rdata);
    free(g.str_offs);
    free(g.gvar_offs);
    return rc;
}
