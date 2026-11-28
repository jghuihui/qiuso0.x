/* ============================================================================
 *  QIU++ 编译器 —— 语义分析（类型推断）与 C 代码生成
 * ==========================================================================*/
#include "qiu.h"

/* ---------------------------------------------------------------- 符号表 */
typedef struct Var {
    const char*  name;
    Type*        type;
    bool         is_const;
    bool         is_global;
    struct Var*  next;
} Var;

typedef struct Scope {
    Var*          vars;
    struct Scope* parent;
} Scope;

typedef struct FnInfo {
    const char*   name;
    Func*         fn;
    Type*         ret;
    struct FnInfo* next;
} FnInfo;

typedef struct {
    Program*    prog;
    SourceFile* sf;
    FILE*       out;
    Scope*      scope;      /* 当前作用域 */
    FnInfo*     funcs;
    Func*       cur_fn;
    int         tmp;
    int         indent;
    int         loop_depth;
} CG;

/* ---------------------------------------------------------------- 输出工具 */
static void emit(CG* cg, const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vfprintf(cg->out, fmt, ap);
    va_end(ap);
}

static void emit_indent(CG* cg) {
    for (int i = 0; i < cg->indent; i++) fputs("    ", cg->out);
}

static void emit_c_string(FILE* out, const char* s, int len) {
    fputc('"', out);
    for (int i = 0; i < len; i++) {
        unsigned char c = (unsigned char)s[i];
        switch (c) {
            case '"':  fputs("\\\"", out); break;
            case '\\': fputs("\\\\", out); break;
            case '\n': fputs("\\n", out);  break;
            case '\t': fputs("\\t", out);  break;
            case '\r': fputs("\\r", out);  break;
            default:
                if (c < 0x20 || c == 0x7f) fprintf(out, "\\%03o", c);
                else fputc((int)c, out);
        }
    }
    fputc('"', out);
}

/* ---------------------------------------------------------------- 作用域 */
static void push_scope(CG* cg) {
    Scope* s = (Scope*)xcalloc(1, sizeof(Scope));
    s->parent = cg->scope;
    cg->scope = s;
}

static void pop_scope(CG* cg) {
    cg->scope = cg->scope->parent;
}

static Var* lookup_var(CG* cg, const char* name) {
    for (Scope* s = cg->scope; s; s = s->parent)
        for (Var* v = s->vars; v; v = v->next)
            if (strcmp(v->name, name) == 0) return v;
    return NULL;
}

static Var* lookup_var_local(CG* cg, const char* name) {
    if (!cg->scope) return NULL;
    for (Var* v = cg->scope->vars; v; v = v->next)
        if (strcmp(v->name, name) == 0) return v;
    return NULL;
}

static Var* declare_var(CG* cg, const char* name, Type* t, bool is_const,
                        int line, int col, bool is_global) {
    if (lookup_var_local(cg, name)) {
        diag_fatal(cg->sf, line, col, "重复声明：'%s' 在当前作用域已存在", name);
    }
    Var* v = (Var*)xcalloc(1, sizeof(Var));
    v->name      = xstrdup(name);
    v->type      = t;
    v->is_const  = is_const;
    v->is_global = is_global;
    v->next      = cg->scope->vars;
    cg->scope->vars = v;
    return v;
}

static FnInfo* lookup_func(CG* cg, const char* name) {
    for (FnInfo* f = cg->funcs; f; f = f->next)
        if (strcmp(f->name, name) == 0) return f;
    return NULL;
}

/* ---------------------------------------------------------------- 类型规则 */
static bool is_numeric(Type* t) { return t && (t->kind == TY_INT || t->kind == TY_FLOAT); }
static bool is_printable(Type* t) {
    if (!t) return false;
    return t->kind == TY_INT || t->kind == TY_FLOAT || t->kind == TY_BOOL || t->kind == TY_STRING;
}
static bool can_to_string(Type* t) { return is_printable(t); }

static Type* type_common(Type* a, Type* b) {
    if (type_eq(a, b)) return a;
    if ((a->kind == TY_INT && b->kind == TY_FLOAT) ||
        (a->kind == TY_FLOAT && b->kind == TY_INT)) return &TY_FLOAT_S;
    return NULL;
}

/* 检查把 src 赋给 dst 是否合法（仅 int -> float 允许隐式提升） */
static bool assignable(Type* dst, Type* src) {
    if (type_eq(dst, src)) return true;
    if (dst->kind == TY_FLOAT && src->kind == TY_INT) return true;
    return false;
}

/* ---------------------------------------------------------------- 类型推断 */
static Type* infer_expr(CG* cg, Expr* e);

static Type* infer_binary(CG* cg, Expr* e) {
    Type* A = infer_expr(cg, e->a);
    Type* B = infer_expr(cg, e->b);

    switch (e->op) {
        case TK_PLUS:
            if (A->kind == TY_STRING || B->kind == TY_STRING) {
                if (!can_to_string(A) || !can_to_string(B)) {
                    diag_fatal(cg->sf, e->line, e->col,
                               "字符串拼接不支持 %s 与 %s 的组合",
                               type_name(A), type_name(B));
                }
                return &TY_STRING_S;
            }
            /* fallthrough */
        case TK_MINUS:
        case TK_STAR:
        case TK_SLASH:
            if (!is_numeric(A) || !is_numeric(B)) {
                diag_fatal(cg->sf, e->line, e->col,
                           "运算符需要数值类型，实际是 %s 与 %s",
                           type_name(A), type_name(B));
            }
            return (A->kind == TY_FLOAT || B->kind == TY_FLOAT) ? &TY_FLOAT_S : &TY_INT_S;

        case TK_PERCENT:
            if (A->kind != TY_INT || B->kind != TY_INT) {
                diag_fatal(cg->sf, e->line, e->col,
                           "取模运算符 '%%' 只支持 int，实际是 %s 与 %s",
                           type_name(A), type_name(B));
            }
            return &TY_INT_S;

        case TK_EQ:
        case TK_NE:
            if (A->kind == TY_ARRAY || B->kind == TY_ARRAY) {
                diag_fatal(cg->sf, e->line, e->col, "数组不能直接比较");
            }
            if (is_numeric(A) && is_numeric(B)) return &TY_BOOL_S;
            if (A->kind == TY_STRING && B->kind == TY_STRING) return &TY_BOOL_S;
            if (A->kind == TY_BOOL && B->kind == TY_BOOL) return &TY_BOOL_S;
            diag_fatal(cg->sf, e->line, e->col, "无法比较 %s 与 %s", type_name(A), type_name(B));
            return &TY_BOOL_S;

        case TK_LT:
        case TK_GT:
        case TK_LE:
        case TK_GE:
            if (is_numeric(A) && is_numeric(B)) return &TY_BOOL_S;
            if (A->kind == TY_STRING && B->kind == TY_STRING) return &TY_BOOL_S;
            diag_fatal(cg->sf, e->line, e->col, "无法比较 %s 与 %s", type_name(A), type_name(B));
            return &TY_BOOL_S;

        case TK_ANDAND:
        case TK_OROR:
            if (A->kind != TY_BOOL || B->kind != TY_BOOL) {
                diag_fatal(cg->sf, e->line, e->col,
                           "逻辑运算符需要 bool 类型，实际是 %s 与 %s",
                           type_name(A), type_name(B));
            }
            return &TY_BOOL_S;

        default:
            diag_fatal(cg->sf, e->line, e->col, "不支持的二元运算符");
            return &TY_INT_S;
    }
}

/* 内置函数 —— 返回类型；若不是内置函数返回 NULL 并令 *handled = false */
static Type* infer_builtin(CG* cg, Expr* e, bool* handled) {
    const char* n = e->name;
    int argc = e->nitems;
    *handled = true;

    #define ARG(i) infer_expr(cg, e->items[(i)])
    #define NEED_ARGS(minv, maxv)                                                   \
        do {                                                                        \
            if (argc < (minv) || argc > (maxv)) {                                   \
                diag_fatal(cg->sf, e->line, e->col,                                 \
                    "内置函数 '%s' 需要 %s%d 个参数，实际传入 %d 个", n,            \
                    ((minv) == (maxv)) ? "" : "至少 ", (minv), argc);               \
            }                                                                       \
        } while (0)

    if (strcmp(n, "print") == 0 || strcmp(n, "write") == 0) {
        for (int i = 0; i < argc; i++) {
            Type* at = ARG(i);
            if (at->kind == TY_VOID) {
                diag_fatal(cg->sf, e->items[i]->line, e->items[i]->col,
                           "不能打印 void 值");
            }
            if (at->kind == TY_ARRAY && !is_printable(at->elem)) {
                diag_fatal(cg->sf, e->items[i]->line, e->items[i]->col,
                           "不支持打印 %s 类型的数组", type_name(at));
            }
        }
        return &TY_VOID_S;
    }

    if (strcmp(n, "len") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (t->kind != TY_STRING && t->kind != TY_ARRAY) {
            diag_fatal(cg->sf, e->line, e->col, "len() 只支持 string 或数组，实际是 %s", type_name(t));
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "push") == 0) {
        NEED_ARGS(2, 2);
        Type* at = ARG(0);
        Type* vt = ARG(1);
        if (at->kind != TY_ARRAY) {
            diag_fatal(cg->sf, e->line, e->col, "push() 的第一个参数必须是数组，实际是 %s", type_name(at));
        }
        if (!assignable(at->elem, vt)) {
            diag_fatal(cg->sf, e->line, e->col, "无法把 %s 加入 %s",
                       type_name(vt), type_name(at));
        }
        if (e->items[0]->kind != EX_IDENT) {
            diag_fatal(cg->sf, e->line, e->col, "push() 的第一个参数必须是数组变量");
        }
        return &TY_VOID_S;
    }

    if (strcmp(n, "pop") == 0) {
        NEED_ARGS(1, 1);
        Type* at = ARG(0);
        if (at->kind != TY_ARRAY) {
            diag_fatal(cg->sf, e->line, e->col, "pop() 的参数必须是数组，实际是 %s", type_name(at));
        }
        if (e->items[0]->kind != EX_IDENT) {
            diag_fatal(cg->sf, e->line, e->col, "pop() 的参数必须是数组变量");
        }
        return at->elem;
    }

    if (strcmp(n, "contains") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_STRING || ARG(1)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "contains() 需要两个 string 参数");
        }
        return &TY_BOOL_S;
    }

    if (strcmp(n, "index_of") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_STRING || ARG(1)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "index_of() 需要两个 string 参数");
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "substr") == 0) {
        NEED_ARGS(3, 3);
        if (ARG(0)->kind != TY_STRING || ARG(1)->kind != TY_INT || ARG(2)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "substr() 需要 (string, int, int) 参数");
        }
        return &TY_STRING_S;
    }

    if (strcmp(n, "upper") == 0 || strcmp(n, "lower") == 0 || strcmp(n, "trim") == 0) {
        NEED_ARGS(1, 1);
        if (ARG(0)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "%s() 需要 string 参数", n);
        }
        return &TY_STRING_S;
    }

    if (strcmp(n, "repeat") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_STRING || ARG(1)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "repeat() 需要 (string, int) 参数");
        }
        return &TY_STRING_S;
    }

    if (strcmp(n, "str") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!can_to_string(t)) {
            diag_fatal(cg->sf, e->line, e->col, "str() 不支持 %s", type_name(t));
        }
        return &TY_STRING_S;
    }

    if (strcmp(n, "int") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!(t->kind == TY_INT || t->kind == TY_FLOAT || t->kind == TY_STRING || t->kind == TY_BOOL)) {
            diag_fatal(cg->sf, e->line, e->col, "int() 不支持 %s", type_name(t));
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "float") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!(t->kind == TY_INT || t->kind == TY_FLOAT || t->kind == TY_STRING || t->kind == TY_BOOL)) {
            diag_fatal(cg->sf, e->line, e->col, "float() 不支持 %s", type_name(t));
        }
        return &TY_FLOAT_S;
    }

    if (strcmp(n, "bool") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!(t->kind == TY_INT || t->kind == TY_FLOAT || t->kind == TY_BOOL)) {
            diag_fatal(cg->sf, e->line, e->col, "bool() 不支持 %s", type_name(t));
        }
        return &TY_BOOL_S;
    }

    if (strcmp(n, "abs") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!is_numeric(t)) {
            diag_fatal(cg->sf, e->line, e->col, "abs() 需要数值，实际是 %s", type_name(t));
        }
        return t;
    }

    if (strcmp(n, "sqrt") == 0 || strcmp(n, "floor") == 0 ||
        strcmp(n, "ceil") == 0 || strcmp(n, "round") == 0) {
        NEED_ARGS(1, 1);
        Type* t = ARG(0);
        if (!is_numeric(t)) {
            diag_fatal(cg->sf, e->line, e->col, "%s() 需要数值，实际是 %s", n, type_name(t));
        }
        return &TY_FLOAT_S;
    }

    if (strcmp(n, "pow") == 0) {
        NEED_ARGS(2, 2);
        if (!is_numeric(ARG(0)) || !is_numeric(ARG(1))) {
            diag_fatal(cg->sf, e->line, e->col, "pow() 需要数值参数");
        }
        return &TY_FLOAT_S;
    }

    if (strcmp(n, "min") == 0 || strcmp(n, "max") == 0) {
        NEED_ARGS(2, 2);
        Type* a = ARG(0);
        Type* b = ARG(1);
        Type* c = type_common(a, b);
        if (!c || !is_numeric(c)) {
            diag_fatal(cg->sf, e->line, e->col, "%s() 需要两个数值", n);
        }
        return c;
    }

    if (strcmp(n, "rand") == 0) {
        NEED_ARGS(0, 0);
        return &TY_INT_S;
    }

    if (strcmp(n, "rand_range") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_INT || ARG(1)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "rand_range() 需要两个 int 参数");
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "now_ms") == 0) {
        NEED_ARGS(0, 0);
        return &TY_INT_S;
    }

    if (strcmp(n, "read_line") == 0) {
        NEED_ARGS(0, 0);
        return &TY_STRING_S;
    }

    if (strcmp(n, "assert") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_BOOL) {
            diag_fatal(cg->sf, e->line, e->col, "assert() 的第一个参数必须是 bool");
        }
        if (ARG(1)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "assert() 的第二个参数必须是 string");
        }
        return &TY_VOID_S;
    }

    /* ---- GUI ---- */
    if (strcmp(n, "window") == 0) {
        NEED_ARGS(3, 3);
        if (ARG(0)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "window() 的第一个参数必须是 string（窗口标题）");
        }
        if (ARG(1)->kind != TY_INT || ARG(2)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "window() 的宽高必须是 int");
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "label") == 0 || strcmp(n, "button") == 0 ||
        strcmp(n, "input") == 0 || strcmp(n, "textarea") == 0) {
        NEED_ARGS(6, 6);
        if (ARG(0)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "%s() 的第一个参数必须是窗口句柄", n);
        }
        if (ARG(1)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "%s() 的第二个参数必须是 string", n);
        }
        for (int i = 2; i < 6; i++) {
            if (ARG(i)->kind != TY_INT) {
                diag_fatal(cg->sf, e->line, e->col, "%s() 的位置与尺寸必须是 int", n);
            }
        }
        return &TY_INT_S;
    }

    if (strcmp(n, "set_text") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_INT || ARG(1)->kind != TY_STRING) {
            diag_fatal(cg->sf, e->line, e->col, "set_text() 需要 (控件, string)");
        }
        return &TY_VOID_S;
    }

    if (strcmp(n, "set_font") == 0) {
        NEED_ARGS(2, 2);
        if (ARG(0)->kind != TY_INT || ARG(1)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "set_font() 需要 (控件, 字号)");
        }
        return &TY_VOID_S;
    }

    if (strcmp(n, "text_of") == 0) {
        NEED_ARGS(1, 1);
        if (ARG(0)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "text_of() 需要控件句柄");
        }
        return &TY_STRING_S;
    }

    if (strcmp(n, "gui_run") == 0) {
        NEED_ARGS(1, 1);
        if (ARG(0)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "gui_run() 需要窗口句柄");
        }
        return &TY_VOID_S;
    }

    if (strcmp(n, "exit") == 0) {
        NEED_ARGS(1, 1);
        if (ARG(0)->kind != TY_INT) {
            diag_fatal(cg->sf, e->line, e->col, "exit() 的参数必须是 int");
        }
        return &TY_VOID_S;
    }

    #undef ARG
    #undef NEED_ARGS

    *handled = false;
    return NULL;
}

static Type* infer_expr(CG* cg, Expr* e) {
    if (e->type) return e->type;

    Type* t = NULL;
    switch (e->kind) {
        case EX_INT:   t = &TY_INT_S;    break;
        case EX_FLOAT: t = &TY_FLOAT_S;  break;
        case EX_STR:   t = &TY_STRING_S; break;
        case EX_BOOL:  t = &TY_BOOL_S;   break;

        case EX_IDENT: {
            Var* v = lookup_var(cg, e->name);
            if (!v) {
                diag_fatal(cg->sf, e->line, e->col, "未定义的变量 '%s'", e->name);
            }
            t = v->type;
            break;
        }

        case EX_BINARY:
            t = infer_binary(cg, e);
            break;

        case EX_UNARY: {
            Type* a = infer_expr(cg, e->a);
            if (e->op == TK_MINUS) {
                if (!is_numeric(a)) {
                    diag_fatal(cg->sf, e->line, e->col, "一元 '-' 需要数值，实际是 %s", type_name(a));
                }
                t = a;
            } else {
                if (a->kind != TY_BOOL) {
                    diag_fatal(cg->sf, e->line, e->col, "一元 '!' 需要 bool，实际是 %s", type_name(a));
                }
                t = &TY_BOOL_S;
            }
            break;
        }

        case EX_ASSIGN: {
            Type* dst = infer_expr(cg, e->a);
            Type* src = infer_expr(cg, e->b);
            if (e->a->kind == EX_IDENT) {
                Var* v = lookup_var(cg, e->a->name);
                if (!v) diag_fatal(cg->sf, e->line, e->col, "未定义的变量 '%s'", e->a->name);
                if (v->is_const) {
                    diag_fatal(cg->sf, e->line, e->col, "不能给常量 '%s' 重新赋值", e->a->name);
                }
            } else {
                /* 数组元素 */
                if (dst->kind == TY_ARRAY) {
                    diag_fatal(cg->sf, e->line, e->col, "数组不支持整体赋值");
                }
            }
            if (e->op == TK_ASSIGN) {
                if (dst->kind == TY_ARRAY) {
                    diag_fatal(cg->sf, e->line, e->col, "数组不支持整体赋值（请使用 push 或逐元素赋值）");
                }
                if (!assignable(dst, src)) {
                    diag_fatal(cg->sf, e->line, e->col, "无法把 %s 赋值给 %s", type_name(src), type_name(dst));
                }
            } else {
                if (!is_numeric(dst) || !is_numeric(src)) {
                    diag_fatal(cg->sf, e->line, e->col, "复合赋值需要数值类型");
                }
                if (dst->kind == TY_INT && src->kind == TY_FLOAT) {
                    diag_fatal(cg->sf, e->line, e->col,
                               "复合赋值会丢失精度，请显式使用 int(...)");
                }
            }
            t = dst;
            break;
        }

        case EX_INDEX: {
            Type* base = infer_expr(cg, e->a);
            Type* idx  = infer_expr(cg, e->b);
            if (base->kind != TY_ARRAY) {
                diag_fatal(cg->sf, e->line, e->col, "只有数组支持下标访问，实际是 %s", type_name(base));
            }
            if (idx->kind != TY_INT) {
                diag_fatal(cg->sf, e->b->line, e->b->col, "数组下标必须是 int，实际是 %s", type_name(idx));
            }
            t = base->elem;
            break;
        }

        case EX_ARRAYLIT: {
            if (e->nitems == 0) {
                diag_fatal(cg->sf, e->line, e->col,
                           "无法推断空数组 [] 的元素类型，请改用 [0] 之类的初始化或声明类型");
            }
            Type* elem = NULL;
            for (int i = 0; i < e->nitems; i++) {
                Type* it = infer_expr(cg, e->items[i]);
                if (it->kind == TY_VOID) {
                    diag_fatal(cg->sf, e->items[i]->line, e->items[i]->col, "数组元素不能是 void");
                }
                if (!elem) elem = it;
                else {
                    Type* c = type_common(elem, it);
                    if (!c) {
                        diag_fatal(cg->sf, e->items[i]->line, e->items[i]->col,
                                   "数组元素类型不一致：%s 与 %s", type_name(elem), type_name(it));
                    }
                    elem = c;
                }
            }
            t = type_array(elem);
            break;
        }

        case EX_CALL: {
            bool handled = false;
            Type* bt = infer_builtin(cg, e, &handled);
            if (handled) { t = bt; break; }

            FnInfo* fi = lookup_func(cg, e->name);
            if (!fi) {
                diag_fatal(cg->sf, e->line, e->col, "未定义的函数 '%s'", e->name);
            }
            if (fi->fn->nparams != e->nitems) {
                diag_fatal(cg->sf, e->line, e->col,
                           "函数 '%s' 需要 %d 个参数，实际传入 %d 个",
                           e->name, fi->fn->nparams, e->nitems);
            }
            for (int i = 0; i < e->nitems; i++) {
                if (e->items[i]->kind == EX_ARRAYLIT && e->items[i]->nitems == 0 &&
                    fi->fn->ptypes[i]->kind == TY_ARRAY) {
                    e->items[i]->type = fi->fn->ptypes[i];
                }
                Type* at = infer_expr(cg, e->items[i]);
                if (!assignable(fi->fn->ptypes[i], at)) {
                    diag_fatal(cg->sf, e->items[i]->line, e->items[i]->col,
                               "参数 %d 类型不匹配：期望 %s，实际是 %s",
                               i + 1, type_name(fi->fn->ptypes[i]), type_name(at));
                }
            }
            t = fi->ret;
            break;
        }

        default:
            diag_fatal(cg->sf, e->line, e->col, "内部错误：未知表达式节点");
            t = &TY_INT_S;
    }

    e->type = t;
    return t;
}

/* ---------------------------------------------------------------- 表达式生成 */
static void gen_expr(CG* cg, Expr* e);
static void gen_stmt(CG* cg, Stmt* s);

static void gen_to_string(CG* cg, Expr* e) {
    Type* t = e->type;
    switch (t->kind) {
        case TY_STRING: gen_expr(cg, e); break;
        case TY_INT:    emit(cg, "qiu_str_from_int(");    gen_expr(cg, e); emit(cg, ")"); break;
        case TY_FLOAT:  emit(cg, "qiu_str_from_float(");  gen_expr(cg, e); emit(cg, ")"); break;
        case TY_BOOL:   emit(cg, "qiu_str_from_bool(");   gen_expr(cg, e); emit(cg, ")"); break;
        default: diag_fatal(cg->sf, e->line, e->col, "无法转换为字符串");
    }
}

static void gen_array_literal(CG* cg, Expr* e) {
    int id = ++cg->tmp;
    Type* elem = e->type->elem;
    emit(cg, "({ qiu_arr qiu__a%d = qiu_arr_new((int32_t)sizeof(%s), %d); ",
         id, c_type(elem), e->nitems);
    for (int i = 0; i < e->nitems; i++) {
        emit(cg, "((%s*)qiu__a%d.data)[%d] = ", c_type(elem), id, i);
        gen_expr(cg, e->items[i]);
        emit(cg, "; ");
    }
    emit(cg, "qiu__a%d.len = %d; qiu__a%d; })", id, e->nitems, id);
}

static void gen_print_arg(CG* cg, Expr* e) {
    Type* t = e->type;
    if (t->kind == TY_ARRAY) {
        int id = ++cg->tmp;
        Type* el = t->elem;
        emit(cg, "({ qiu_arr qiu__p%d = ", id);
        gen_expr(cg, e);
        emit(cg, "; fputc('[', stdout); for (qiu_int qiu__i%d = 0; qiu__i%d < qiu__p%d.len; qiu__i%d++) { "
                "if (qiu__i%d) fputs(\", \", stdout); ",
             id, id, id, id, id);
        emit(cg, "qiu_print_%s(((%s*)qiu__p%d.data)[qiu__i%d]); ",
             el->kind == TY_INT ? "int" :
             el->kind == TY_FLOAT ? "float" :
             el->kind == TY_BOOL ? "bool" : "str",
             c_type(el), id, id);
        emit(cg, "} fputc(']', stdout); })");
        return;
    }
    switch (t->kind) {
        case TY_INT:    emit(cg, "qiu_print_int(");   gen_expr(cg, e); emit(cg, ")"); break;
        case TY_FLOAT:  emit(cg, "qiu_print_float("); gen_expr(cg, e); emit(cg, ")"); break;
        case TY_BOOL:   emit(cg, "qiu_print_bool(");  gen_expr(cg, e); emit(cg, ")"); break;
        case TY_STRING: emit(cg, "qiu_print_str(");   gen_expr(cg, e); emit(cg, ")"); break;
        default: diag_fatal(cg->sf, e->line, e->col, "无法打印该类型");
    }
}

static void gen_builtin_call(CG* cg, Expr* e) {
    const char* n = e->name;
    int argc = e->nitems;
    #define GEN(i) gen_expr(cg, e->items[(i)])

    if (strcmp(n, "print") == 0 || strcmp(n, "write") == 0) {
        if (argc == 0) {
            if (strcmp(n, "print") == 0) emit(cg, "qiu_print_end()");
            else emit(cg, "(void)0");
            return;
        }
        for (int i = 0; i < argc; i++) {
            if (i > 0) emit(cg, ", qiu_print_sep(), ");
            gen_print_arg(cg, e->items[i]);
        }
        if (strcmp(n, "print") == 0) emit(cg, ", qiu_print_end()");
        return;
    }

    if (strcmp(n, "len") == 0) {
        if (e->items[0]->type->kind == TY_STRING) {
            emit(cg, "qiu_str_len("); GEN(0); emit(cg, ")");
        } else {
            emit(cg, "("); GEN(0); emit(cg, ").len");
        }
        return;
    }
    if (strcmp(n, "push") == 0) {
        const char* vname = e->items[0]->name;
        emit(cg, "QIU_PUSH(v_%s, %s, ", vname, c_type(e->items[0]->type->elem));
        GEN(1);
        emit(cg, ")");
        return;
    }
    if (strcmp(n, "pop") == 0) {
        emit(cg, "QIU_POP(v_%s, %s)", e->items[0]->name, c_type(e->items[0]->type->elem));
        return;
    }
    if (strcmp(n, "contains") == 0)  { emit(cg, "qiu_str_contains("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "index_of") == 0)  { emit(cg, "qiu_str_index_of("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "substr") == 0)    { emit(cg, "qiu_str_substr("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ", "); GEN(2); emit(cg, ")"); return; }
    if (strcmp(n, "upper") == 0)     { emit(cg, "qiu_str_upper("); GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "lower") == 0)     { emit(cg, "qiu_str_lower("); GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "trim") == 0)      { emit(cg, "qiu_str_trim("); GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "repeat") == 0)    { emit(cg, "qiu_str_repeat("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "str") == 0) { gen_to_string(cg, e->items[0]); return; }
    if (strcmp(n, "int") == 0) {
        Type* t = e->items[0]->type;
        if (t->kind == TY_STRING) { emit(cg, "qiu_str_to_int("); GEN(0); emit(cg, ")"); }
        else if (t->kind == TY_FLOAT) { emit(cg, "(qiu_int)("); GEN(0); emit(cg, ")"); }
        else if (t->kind == TY_BOOL) { emit(cg, "(qiu_int)("); GEN(0); emit(cg, ")"); }
        else { GEN(0); }
        return;
    }
    if (strcmp(n, "float") == 0) {
        Type* t = e->items[0]->type;
        if (t->kind == TY_STRING) { emit(cg, "qiu_str_to_float("); GEN(0); emit(cg, ")"); }
        else if (t->kind == TY_BOOL) { emit(cg, "(qiu_float)("); GEN(0); emit(cg, ")"); }
        else if (t->kind == TY_INT) { emit(cg, "(qiu_float)("); GEN(0); emit(cg, ")"); }
        else { GEN(0); }
        return;
    }
    if (strcmp(n, "bool") == 0) {
        emit(cg, "((qiu_bool)(");
        GEN(0);
        emit(cg, " != 0))");
        return;
    }
    if (strcmp(n, "abs") == 0) {
        if (e->items[0]->type->kind == TY_INT) {
            emit(cg, "qiu_abs_int("); GEN(0); emit(cg, ")");
        } else {
            emit(cg, "fabs("); GEN(0); emit(cg, ")");
        }
        return;
    }
    if (strcmp(n, "sqrt") == 0)  { emit(cg, "sqrt(");  GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "floor") == 0) { emit(cg, "floor("); GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "ceil") == 0)  { emit(cg, "ceil(");  GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "round") == 0) { emit(cg, "round("); GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "pow") == 0)   { emit(cg, "pow(");   GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }

    if (strcmp(n, "min") == 0 || strcmp(n, "max") == 0) {
        bool ismin = (n[1] == 'i');
        Type* t = e->type;
        emit(cg, "qiu_%s_%s(", ismin ? "min" : "max", t->kind == TY_INT ? "int" : "float");
        GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")");
        return;
    }
    if (strcmp(n, "rand") == 0)       { emit(cg, "qiu_rand_int()"); return; }
    if (strcmp(n, "rand_range") == 0){ emit(cg, "qiu_rand_range("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "now_ms") == 0)     { emit(cg, "qiu_now_ms()"); return; }
    if (strcmp(n, "read_line") == 0)  { emit(cg, "qiu_read_line()"); return; }
    if (strcmp(n, "assert") == 0)     { emit(cg, "qiu_assert("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    /* ---- GUI ---- */
    if (strcmp(n, "window") == 0) {
        emit(cg, "qiu_window("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ", "); GEN(2); emit(cg, ")");
        return;
    }
    if (strcmp(n, "label") == 0)    { emit(cg, "qiu_label(");    GEN(0);
        for (int i = 1; i < 6; i++) { emit(cg, ", "); GEN(i); }
        emit(cg, ")"); return; }
    if (strcmp(n, "button") == 0)   { emit(cg, "qiu_button(");   GEN(0);
        for (int i = 1; i < 6; i++) { emit(cg, ", "); GEN(i); }
        emit(cg, ")"); return; }
    if (strcmp(n, "input") == 0)    { emit(cg, "qiu_input(");    GEN(0);
        for (int i = 1; i < 6; i++) { emit(cg, ", "); GEN(i); }
        emit(cg, ")"); return; }
    if (strcmp(n, "textarea") == 0) { emit(cg, "qiu_textarea("); GEN(0);
        for (int i = 1; i < 6; i++) { emit(cg, ", "); GEN(i); }
        emit(cg, ")"); return; }
    if (strcmp(n, "set_text") == 0) { emit(cg, "qiu_set_text("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "set_font") == 0) { emit(cg, "qiu_set_font("); GEN(0); emit(cg, ", "); GEN(1); emit(cg, ")"); return; }
    if (strcmp(n, "text_of") == 0)  { emit(cg, "qiu_text_of(");  GEN(0); emit(cg, ")"); return; }
    if (strcmp(n, "gui_run") == 0)  { emit(cg, "qiu_gui_run(");  GEN(0); emit(cg, ")"); return; }

    if (strcmp(n, "exit") == 0)       { emit(cg, "exit("); GEN(0); emit(cg, ")"); return; }

    #undef GEN
    diag_fatal(cg->sf, e->line, e->col, "内部错误：未处理的内置函数 '%s'", e->name);
}

static void gen_expr(CG* cg, Expr* e) {
    infer_expr(cg, e);

    switch (e->kind) {
        case EX_INT:
            if (e->ival == INT64_MIN) emit(cg, "((qiu_int)INT64_MIN)");
            else emit(cg, "INT64_C(%lld)", (long long)e->ival);
            break;

        case EX_FLOAT: {
            char fbuf[64];
            snprintf(fbuf, sizeof fbuf, "%.17g", e->fval);
            emit(cg, "%s", fbuf);
            if (!strpbrk(fbuf, ".eEnN")) emit(cg, ".0");
            break;
        }

        case EX_STR:
            emit_c_string(cg->out, e->sval ? e->sval : "", e->slen);
            break;

        case EX_BOOL:
            emit(cg, e->bval ? "true" : "false");
            break;

        case EX_IDENT:
            emit(cg, "v_%s", e->name);
            break;

        case EX_UNARY:
            if (e->op == TK_MINUS) emit(cg, "(-");
            else emit(cg, "(!");
            gen_expr(cg, e->a);
            emit(cg, ")");
            break;

        case EX_BINARY: {
            Type* A = e->a->type;
            Type* B = e->b->type;
            bool strcat = (e->op == TK_PLUS) && (A->kind == TY_STRING || B->kind == TY_STRING);

            if (strcat) {
                emit(cg, "qiu_str_concat(");
                gen_to_string(cg, e->a);
                emit(cg, ", ");
                gen_to_string(cg, e->b);
                emit(cg, ")");
                break;
            }

            bool strcmp_ = (A->kind == TY_STRING && B->kind == TY_STRING);
            if (strcmp_) {
                switch (e->op) {
                    case TK_EQ: emit(cg, "qiu_str_eq(");  gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, ")"); break;
                    case TK_NE: emit(cg, "(!qiu_str_eq("); gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, "))"); break;
                    case TK_LT: emit(cg, "(qiu_str_cmp("); gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, ") < 0)"); break;
                    case TK_GT: emit(cg, "(qiu_str_cmp("); gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, ") > 0)"); break;
                    case TK_LE: emit(cg, "(qiu_str_cmp("); gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, ") <= 0)"); break;
                    case TK_GE: emit(cg, "(qiu_str_cmp("); gen_expr(cg, e->a); emit(cg, ", "); gen_expr(cg, e->b); emit(cg, ") >= 0)"); break;
                    default: diag_fatal(cg->sf, e->line, e->col, "不支持的字符串运算");
                }
                break;
            }

            const char* op = "?";
            switch (e->op) {
                case TK_PLUS:    op = "+";  break;
                case TK_MINUS:   op = "-";  break;
                case TK_STAR:    op = "*";  break;
                case TK_SLASH:   op = "/";  break;
                case TK_PERCENT: op = "%";  break;
                case TK_EQ:      op = "=="; break;
                case TK_NE:      op = "!="; break;
                case TK_LT:      op = "<";  break;
                case TK_GT:      op = ">";  break;
                case TK_LE:      op = "<="; break;
                case TK_GE:      op = ">="; break;
                case TK_ANDAND:  op = "&&"; break;
                case TK_OROR:    op = "||"; break;
                default: diag_fatal(cg->sf, e->line, e->col, "内部错误：未知运算符");
            }
            emit(cg, "(");
            gen_expr(cg, e->a);
            emit(cg, " %s ", op);
            gen_expr(cg, e->b);
            emit(cg, ")");
            break;
        }

        case EX_ASSIGN: {
            if (e->a->kind == EX_IDENT) {
                const char* vn = e->a->name;
                switch (e->op) {
                    case TK_ASSIGN:    emit(cg, "(v_%s = ", vn); break;
                    case TK_PLUS_EQ:   emit(cg, "(v_%s += ", vn); break;
                    case TK_MINUS_EQ:  emit(cg, "(v_%s -= ", vn); break;
                    case TK_STAR_EQ:   emit(cg, "(v_%s *= ", vn); break;
                    case TK_SLASH_EQ:  emit(cg, "(v_%s /= ", vn); break;
                    default: diag_fatal(cg->sf, e->line, e->col, "未知赋值运算符");
                }
                gen_expr(cg, e->b);
                emit(cg, ")");
            } else {
                /* 数组元素 */
                Type* el = e->a->type;
                Expr* base = e->a->a;
                Expr* idx  = e->a->b;
                int id = ++cg->tmp;
                emit(cg, "({ qiu_int qiu__i%d = (qiu_int)(", id);
                gen_expr(cg, idx);
                emit(cg, "); ");
                if (e->op == TK_ASSIGN) {
                    emit(cg, "QIU_SETIDX(");
                    gen_expr(cg, base);
                    emit(cg, ", %s, qiu__i%d, (", c_type(el), id);
                    gen_expr(cg, e->b);
                    emit(cg, ")); })");
                } else {
                    const char* op = e->op == TK_PLUS_EQ ? "+" :
                                     e->op == TK_MINUS_EQ ? "-" :
                                     e->op == TK_STAR_EQ ? "*" : "/";
                    emit(cg, "QIU_SETIDX(");
                    gen_expr(cg, base);
                    emit(cg, ", %s, qiu__i%d, ((%s*)(", c_type(el), id, c_type(el));
                    gen_expr(cg, base);
                    emit(cg, ").data)[qiu__i%d] %s (", id, op);
                    gen_expr(cg, e->b);
                    emit(cg, "))); })");
                }
            }
            break;
        }

        case EX_INDEX: {
            Type* el = e->type;
            emit(cg, "QIU_IDX(");
            gen_expr(cg, e->a);
            emit(cg, ", %s, (qiu_int)(", c_type(el));
            gen_expr(cg, e->b);
            emit(cg, "))");
            break;
        }

        case EX_ARRAYLIT:
            gen_array_literal(cg, e);
            break;

        case EX_CALL: {
            bool handled = false;
            infer_builtin(cg, e, &handled);
            if (handled) {
                gen_builtin_call(cg, e);
            } else {
                emit(cg, "f_%s(", e->name);
                for (int i = 0; i < e->nitems; i++) {
                    if (i) emit(cg, ", ");
                    gen_expr(cg, e->items[i]);
                }
                emit(cg, ")");
            }
            break;
        }

        default:
            diag_fatal(cg->sf, e->line, e->col, "内部错误：无法生成表达式");
    }
}

/* ---------------------------------------------------------------- 语句生成 */
static void gen_block_body(CG* cg, Stmt* block) {
    push_scope(cg);
    cg->indent++;
    for (int i = 0; i < block->nstmts; i++) {
        emit_indent(cg);
        gen_stmt(cg, block->stmts[i]);
        emit(cg, "\n");
    }
    cg->indent--;
    pop_scope(cg);
}

static void gen_stmt(CG* cg, Stmt* s) {
    switch (s->kind) {
        case ST_LET: {
            Type* t = s->decl_type;
            if (t) {
                if (s->init) {
                    /* 允许 let xs: [int] = []; 这样的空数组初始化 */
                    if (s->init->kind == EX_ARRAYLIT && s->init->nitems == 0 &&
                        t->kind == TY_ARRAY) {
                        s->init->type = t;
                    }
                    Type* it = infer_expr(cg, s->init);
                    if (!assignable(t, it)) {
                        diag_fatal(cg->sf, s->line, s->col,
                                   "无法用 %s 初始化 %s 类型的变量 '%s'",
                                   type_name(it), type_name(t), s->name);
                    }
                }
            } else if (s->init) {
                t = infer_expr(cg, s->init);
                if (t->kind == TY_VOID) {
                    diag_fatal(cg->sf, s->line, s->col, "不能用 void 值初始化变量 '%s'", s->name);
                }
            } else {
                diag_fatal(cg->sf, s->line, s->col,
                           "变量 '%s' 缺少类型标注且没有初始值，无法推断类型", s->name);
            }

            if (s->is_global) {
                /* 全局变量已在文件顶部声明并登记，这里只做赋值 */
                if (s->init) {
                    emit(cg, "v_%s = ", s->name);
                    gen_expr(cg, s->init);
                    emit(cg, ";");
                }
                return;
            }

            declare_var(cg, s->name, t, s->let_kind == 2, s->line, s->col, false);

            emit(cg, "%s v_%s = ", c_type(t), s->name);
            if (s->init) {
                gen_expr(cg, s->init);
            } else {
                switch (t->kind) {
                    case TY_INT:    emit(cg, "0"); break;
                    case TY_FLOAT:  emit(cg, "0.0"); break;
                    case TY_BOOL:   emit(cg, "false"); break;
                    case TY_STRING: emit(cg, "\"\""); break;
                    case TY_ARRAY:
                        emit(cg, "qiu_arr_new((int32_t)sizeof(%s), 0)", c_type(t->elem));
                        break;
                    default: emit(cg, "0");
                }
            }
            emit(cg, ";");
            return;
        }

        case ST_EXPR:
            gen_expr(cg, s->expr);
            emit(cg, ";");
            return;

        case ST_IF: {
            Type* ct = infer_expr(cg, s->cond);
            if (ct->kind != TY_BOOL) {
                diag_fatal(cg->sf, s->cond->line, s->cond->col,
                           "if 的条件必须是 bool，实际是 %s", type_name(ct));
            }
            emit(cg, "if (");
            gen_expr(cg, s->cond);
            emit(cg, ") {\n");
            gen_block_body(cg, s->body);
            emit_indent(cg);
            emit(cg, "}");
            if (s->else_body) {
                emit(cg, " else ");
                if (s->else_body->kind == ST_IF) {
                    gen_stmt(cg, s->else_body);
                } else {
                    emit(cg, "{\n");
                    gen_block_body(cg, s->else_body);
                    emit_indent(cg);
                    emit(cg, "}");
                }
            }
            return;
        }

        case ST_WHILE: {
            Type* ct = infer_expr(cg, s->cond);
            if (ct->kind != TY_BOOL) {
                diag_fatal(cg->sf, s->cond->line, s->cond->col,
                           "while 的条件必须是 bool，实际是 %s", type_name(ct));
            }
            emit(cg, "while (");
            gen_expr(cg, s->cond);
            emit(cg, ") {\n");
            cg->loop_depth++;
            gen_block_body(cg, s->body);
            cg->loop_depth--;
            emit_indent(cg);
            emit(cg, "}");
            return;
        }

        case ST_FOR: {
            Type* ft = infer_expr(cg, s->from);
            Type* tt = infer_expr(cg, s->to);
            if (ft->kind != TY_INT || tt->kind != TY_INT) {
                diag_fatal(cg->sf, s->line, s->col,
                           "for 循环的范围必须是 int，实际是 %s .. %s",
                           type_name(ft), type_name(tt));
            }
            int id = ++cg->tmp;
            emit(cg, "{ qiu_int qiu__lo%d = ", id);
            gen_expr(cg, s->from);
            emit(cg, ", qiu__hi%d = ", id);
            gen_expr(cg, s->to);
            emit(cg, ";\n");
            emit_indent(cg);
            emit(cg, "  for (qiu_int v_%s = qiu__lo%d; v_%s %s qiu__hi%d; v_%s++) {\n",
                 s->var, id, s->var, s->inclusive ? "<=" : "<", id, s->var);
            push_scope(cg);
            declare_var(cg, s->var, &TY_INT_S, false, s->line, s->col, false);
            cg->loop_depth++;
            gen_block_body(cg, s->body);
            cg->loop_depth--;
            pop_scope(cg);
            emit_indent(cg);
            emit(cg, "  }\n");
            emit_indent(cg);
            emit(cg, "}");
            return;
        }

        case ST_RETURN: {
            if (!cg->cur_fn) {
                diag_fatal(cg->sf, s->line, s->col, "return 只能出现在函数内部");
            }
            Type* rt = cg->cur_fn->resolved_ret;
            if (!s->ret) {
                if (rt->kind != TY_VOID) {
                    diag_fatal(cg->sf, s->line, s->col,
                               "函数 '%s' 需要返回 %s，但此处 return 没有返回值",
                               cg->cur_fn->name, type_name(rt));
                }
                emit(cg, "return;");
                return;
            }
            Type* vt = infer_expr(cg, s->ret);
            if (rt->kind == TY_VOID) {
                diag_fatal(cg->sf, s->line, s->col,
                           "函数 '%s' 声明为 void，不能返回值", cg->cur_fn->name);
            }
            if (!assignable(rt, vt)) {
                diag_fatal(cg->sf, s->line, s->col,
                           "函数 '%s' 应返回 %s，实际返回 %s",
                           cg->cur_fn->name, type_name(rt), type_name(vt));
            }
            emit(cg, "return ");
            gen_expr(cg, s->ret);
            emit(cg, ";");
            return;
        }

        case ST_BREAK:
            if (cg->loop_depth == 0)
                diag_fatal(cg->sf, s->line, s->col, "break 只能出现在循环内部");
            emit(cg, "break;");
            return;

        case ST_CONTINUE:
            if (cg->loop_depth == 0)
                diag_fatal(cg->sf, s->line, s->col, "continue 只能出现在循环内部");
            emit(cg, "continue;");
            return;

        case ST_BLOCK:
            emit(cg, "{\n");
            gen_block_body(cg, s);
            emit_indent(cg);
            emit(cg, "}");
            return;

        default:
            diag_fatal(cg->sf, s->line, s->col, "内部错误：未知语句");
    }
}

/* ---------------------------------------------------------------- 顶层 */
static bool block_has_return(Stmt* s) {
    if (!s) return false;
    switch (s->kind) {
        case ST_RETURN: return true;
        case ST_BLOCK:
            for (int i = 0; i < s->nstmts; i++)
                if (block_has_return(s->stmts[i])) return true;
            return false;
        case ST_IF:
            return block_has_return(s->body) || block_has_return(s->else_body);
        case ST_WHILE:
        case ST_FOR:
            return false;   /* 循环内的 return 不保证执行 */
        default:
            return false;
    }
}

void codegen_program(Program* prog, FILE* out, const char* src_name) {
    CG cg;
    memset(&cg, 0, sizeof(cg));
    cg.prog = prog;
    cg.sf   = prog->sf;
    cg.out  = out;

    /* ---- 文件头 ---- */
    emit(&cg, "/* ============================================================\n");
    emit(&cg, " * 由 QIU++ 编译器 v%s 自动生成 —— 请勿手工编辑\n", QIU_VERSION);
    emit(&cg, " * 源文件: %s\n", src_name);
    emit(&cg, " * ============================================================ */\n\n");
    emit(&cg, "%s\n\n", QIU_RUNTIME_SRC);

    /* ---- 1. 收集函数签名 ---- */
    push_scope(&cg);   /* 全局作用域 */
    for (TopItem* it = prog->head; it; it = it->next) {
        if (!it->is_func) continue;
        Func* f = it->fn;
        if (lookup_func(&cg, f->name)) {
            diag_fatal(prog->sf, f->line, f->col, "函数 '%s' 重复定义", f->name);
        }
        if (strcmp(f->name, "main") == 0) {
            diag_fatal(prog->sf, f->line, f->col,
                       "'main' 是保留入口名，QIU++ 的入口就是顶层语句，请换个函数名");
        }
        for (int i = 0; i < f->nparams; i++) {
            if (f->ptypes[i]->kind == TY_VOID) {
                diag_fatal(prog->sf, f->line, f->col, "参数 '%s' 不能是 void 类型", f->pnames[i]);
            }
        }
        f->resolved_ret = f->ret_type ? f->ret_type : &TY_VOID_S;

        /* 非 void 函数必须有 return 路径 */
        if (f->resolved_ret->kind != TY_VOID && !block_has_return(f->body)) {
            diag_fatal(prog->sf, f->line, f->col,
                       "函数 '%s' 声明返回 %s，但函数体中没有 return 语句",
                       f->name, type_name(f->resolved_ret));
        }
        if (f->resolved_ret->kind == TY_VOID) {
            /* 检查是否存在带值的 return —— 由 gen_stmt 报告，这里无需处理 */
        }

        FnInfo* fi = (FnInfo*)xcalloc(1, sizeof(FnInfo));
        fi->name = f->name;
        fi->fn   = f;
        fi->ret  = f->resolved_ret;
        fi->next = cg.funcs;
        cg.funcs = fi;
    }

    /* ---- 2. 全局变量：先推断类型并登记 ---- */
    for (TopItem* it = prog->head; it; it = it->next) {
        if (it->is_func) continue;
        Stmt* s = it->stmt;
        if (s->kind != ST_LET) continue;

        Type* t = s->decl_type;
        if (t) {
            if (s->init) {
                if (s->init->kind == EX_ARRAYLIT && s->init->nitems == 0 &&
                    t->kind == TY_ARRAY) {
                    s->init->type = t;
                }
                Type* it2 = infer_expr(&cg, s->init);
                if (!assignable(t, it2)) {
                    diag_fatal(prog->sf, s->line, s->col,
                               "无法用 %s 初始化 %s 类型的全局变量 '%s'",
                               type_name(it2), type_name(t), s->name);
                }
            }
        } else if (s->init) {
            t = infer_expr(&cg, s->init);
        } else {
            diag_fatal(prog->sf, s->line, s->col,
                       "全局变量 '%s' 缺少类型标注且没有初始值", s->name);
        }
        declare_var(&cg, s->name, t, s->let_kind == 2, s->line, s->col, true);
    }

    /* ---- 3. 输出全局变量声明 ---- */
    bool any_global = false;
    for (Var* v = cg.scope->vars; v; v = v->next) {
        if (!v->is_global) continue;
        if (!any_global) { emit(&cg, "/* ---- 全局变量 ---- */\n"); any_global = true; }
        emit(&cg, "static %s v_%s;\n", c_type(v->type), v->name);
    }
    if (any_global) emit(&cg, "\n");

    /* ---- 4. 函数前向声明 ---- */
    if (cg.funcs) {
        emit(&cg, "/* ---- 函数声明 ---- */\n");
        for (FnInfo* fi = cg.funcs; fi; fi = fi->next) {
            emit(&cg, "static %s f_%s(", c_type(fi->ret), fi->name);
            if (fi->fn->nparams == 0) emit(&cg, "void");
            for (int i = 0; i < fi->fn->nparams; i++) {
                if (i) emit(&cg, ", ");
                emit(&cg, "%s v_%s", c_type(fi->fn->ptypes[i]), fi->fn->pnames[i]);
            }
            emit(&cg, ");\n");
        }
        emit(&cg, "\n");
    }

    /* ---- 5. 函数体 ---- */
    for (TopItem* it = prog->head; it; it = it->next) {
        if (!it->is_func) continue;
        Func* f = it->fn;
        cg.cur_fn = f;
        cg.loop_depth = 0;

        emit(&cg, "/* ---- %s ---- */\n", f->name);
        emit(&cg, "static %s f_%s(", c_type(f->resolved_ret), f->name);
        if (f->nparams == 0) emit(&cg, "void");
        for (int i = 0; i < f->nparams; i++) {
            if (i) emit(&cg, ", ");
            emit(&cg, "%s v_%s", c_type(f->ptypes[i]), f->pnames[i]);
        }
        emit(&cg, ") {\n");

        push_scope(&cg);
        cg.indent++;
        for (int i = 0; i < f->nparams; i++) {
            declare_var(&cg, f->pnames[i], f->ptypes[i], false, f->line, f->col, false);
        }
        for (int i = 0; i < f->body->nstmts; i++) {
            emit_indent(&cg);
            gen_stmt(&cg, f->body->stmts[i]);
            emit(&cg, "\n");
        }
        cg.indent--;
        pop_scope(&cg);

        emit(&cg, "}\n\n");
        cg.cur_fn = NULL;
    }

    /* ---- 5.5 GUI 点击分派：把用户的 on_click 接到窗口消息上 ---- */
    Func* click_fn = NULL;
    for (FnInfo* fi = cg.funcs; fi; fi = fi->next)
        if (strcmp(fi->name, "on_click") == 0) { click_fn = fi->fn; break; }

    if (click_fn) {
        if (click_fn->nparams != 1 || click_fn->ptypes[0]->kind != TY_INT ||
            click_fn->resolved_ret->kind != TY_VOID) {
            diag_fatal(prog->sf, click_fn->line, click_fn->col,
                       "on_click 的签名必须是 func on_click(id: int)");
        }
    }
    emit(&cg, "static void qiu_dispatch_click(qiu_int id) {\n");
    if (click_fn) emit(&cg, "    f_on_click(id);\n");
    else          emit(&cg, "    (void)id;\n");
    emit(&cg, "}\n\n");

    /* ---- 6. main ---- */
    emit(&cg, "int main(void) {\n");
    emit(&cg, "    qiu_runtime_init();\n");
    #ifndef QIU_LINUX_BUILD
    emit(&cg, "    qiu_set_click(qiu_dispatch_click);\n");
    #endif
    cg.indent = 1;
    cg.cur_fn = NULL;
    cg.loop_depth = 0;

    for (TopItem* it = prog->head; it; it = it->next) {
        if (it->is_func) continue;
        emit_indent(&cg);
        gen_stmt(&cg, it->stmt);
        emit(&cg, "\n");
    }

    emit(&cg, "    return 0;\n");
    emit(&cg, "}\n");
}
