/* ============================================================================
 *  QIU++ 编译器 —— AST 优化
 *
 *  当前包含：
 *    1. 常量折叠   —— 1 + 2 * 3 在编译期算成 7
 *    2. 一元常量   —— -5、!true
 *    3. 死分支消除 —— if true/false 直接保留确定的那一支
 *
 *  优化在语法分析之后、任一后端之前执行，两个后端共享同一份结果。
 * ==========================================================================*/
#include "qiu.h"

static void fold_expr(Expr* e);

/* 判断是否为数值常量，并取出值 */
static bool num_of(Expr* e, bool* is_float, int64_t* iv, double* dv) {
    if (!e) return false;
    if (e->kind == EX_INT)   { *is_float = false; *iv = e->ival; *dv = (double)e->ival; return true; }
    if (e->kind == EX_FLOAT) { *is_float = true;  *iv = (int64_t)e->fval; *dv = e->fval; return true; }
    return false;
}

static void make_int(Expr* e, int64_t v) {
    e->kind = EX_INT;
    e->ival = v;
    e->fval = 0;
    e->a = e->b = NULL;
    e->nitems = 0;
    e->type = NULL;
}

static void make_float(Expr* e, double v) {
    e->kind = EX_FLOAT;
    e->fval = v;
    e->ival = 0;
    e->a = e->b = NULL;
    e->nitems = 0;
    e->type = NULL;
}

static void make_bool(Expr* e, bool v) {
    e->kind = EX_BOOL;
    e->bval = v;
    e->a = e->b = NULL;
    e->nitems = 0;
    e->type = NULL;
}

static void fold_binary(Expr* e) {
    bool af = false, bf = false;
    int64_t ai = 0, bi = 0;
    double ad = 0, bd = 0;

    /* 布尔逻辑 */
    if (e->a->kind == EX_BOOL && e->b->kind == EX_BOOL) {
        switch (e->op) {
            case TK_ANDAND: make_bool(e, e->a->bval && e->b->bval); return;
            case TK_OROR:   make_bool(e, e->a->bval || e->b->bval); return;
            case TK_EQ:     make_bool(e, e->a->bval == e->b->bval); return;
            case TK_NE:     make_bool(e, e->a->bval != e->b->bval); return;
            default: break;
        }
    }

    /* 字符串比较是运行期的（内容比较），不折叠 */
    if (e->a->kind == EX_STR || e->b->kind == EX_STR) return;

    bool an = num_of(e->a, &af, &ai, &ad);
    bool bn = num_of(e->b, &bf, &bi, &bd);
    if (!an || !bn) return;

    bool both_int = (!af && !bf);

    switch (e->op) {
        case TK_PLUS:
            if (both_int) make_int(e, (int64_t)((uint64_t)ai + (uint64_t)bi));
            else          make_float(e, ad + bd);
            return;
        case TK_MINUS:
            if (both_int) make_int(e, (int64_t)((uint64_t)ai - (uint64_t)bi));
            else          make_float(e, ad - bd);
            return;
        case TK_STAR:
            if (both_int) make_int(e, (int64_t)((uint64_t)ai * (uint64_t)bi));
            else          make_float(e, ad * bd);
            return;
        case TK_SLASH:
            if (both_int) {
                if (bi == 0) return;                    /* 运行期报错，不折叠 */
                if (ai == INT64_MIN && bi == -1) return;
                make_int(e, ai / bi);
            } else {
                make_float(e, ad / bd);
            }
            return;
        case TK_PERCENT:
            if (both_int) {
                if (bi == 0) return;
                if (ai == INT64_MIN && bi == -1) return;
                make_int(e, ai % bi);
            }
            return;
        case TK_EQ: case TK_NE: case TK_LT: case TK_GT: case TK_LE: case TK_GE: {
            bool r;
            if (both_int) {
                switch (e->op) {
                    case TK_EQ: r = (ai == bi); break;
                    case TK_NE: r = (ai != bi); break;
                    case TK_LT: r = (ai <  bi); break;
                    case TK_GT: r = (ai >  bi); break;
                    case TK_LE: r = (ai <= bi); break;
                    default:    r = (ai >= bi); break;
                }
            } else {
                switch (e->op) {
                    case TK_EQ: r = (ad == bd); break;
                    case TK_NE: r = (ad != bd); break;
                    case TK_LT: r = (ad <  bd); break;
                    case TK_GT: r = (ad >  bd); break;
                    case TK_LE: r = (ad <= bd); break;
                    default:    r = (ad >= bd); break;
                }
            }
            make_bool(e, r);
            return;
        }
        default:
            return;
    }
}

static void fold_expr(Expr* e) {
    if (!e) return;

    fold_expr(e->a);
    fold_expr(e->b);
    for (int i = 0; i < e->nitems; i++) fold_expr(e->items[i]);

    if (e->kind == EX_UNARY) {
        if (e->op == TK_MINUS) {
            if (e->a && e->a->kind == EX_INT)   { make_int(e, -(int64_t)((uint64_t)e->a->ival)); return; }
            if (e->a && e->a->kind == EX_FLOAT) { make_float(e, -e->a->fval); return; }
        } else if (e->op == TK_BANG) {
            if (e->a && e->a->kind == EX_BOOL) { make_bool(e, !e->a->bval); return; }
        }
        return;
    }

    if (e->kind == EX_BINARY && e->a && e->b) {
        fold_binary(e);
    }
}

/* ---------------- 语句级：死分支消除 ---------------- */
static void fold_stmt(Stmt* s) {
    if (!s) return;

    switch (s->kind) {
        case ST_LET:   fold_expr(s->init); break;
        case ST_EXPR:  fold_expr(s->expr); break;
        case ST_RETURN:fold_expr(s->ret);  break;

        case ST_IF: {
            fold_expr(s->cond);
            fold_stmt(s->body);
            fold_stmt(s->else_body);

            if (s->cond && s->cond->kind == EX_BOOL) {
                /* 条件已确定：把 if 直接改成对应的块 */
                Stmt* keep = s->cond->bval ? s->body : s->else_body;
                if (keep) *s = *keep;   /* 浅拷贝节点内容即可（AST 为堆分配，不再复用原节点） */
                else {
                    s->kind = ST_BLOCK;
                    s->body = s->else_body = NULL;
                    s->stmts = NULL;
                    s->nstmts = 0;
                }
            }
            break;
        }
        case ST_WHILE:
            fold_expr(s->cond);
            fold_stmt(s->body);
            break;

        case ST_FOR:
            fold_expr(s->from);
            fold_expr(s->to);
            fold_stmt(s->body);
            break;

        case ST_BLOCK:
            for (int i = 0; i < s->nstmts; i++) fold_stmt(s->stmts[i]);
            break;

        default:
            break;
    }
}

void optimize_program(Program* prog) {
    if (!prog) return;

    for (TopItem* it = prog->head; it; it = it->next) {
        if (it->is_func) {
            Func* f = it->fn;
            /* 参数类型已知，先清掉可能缓存的表达式类型 */
            if (f->body) {
                for (int i = 0; i < f->body->nstmts; i++) fold_stmt(f->body->stmts[i]);
            }
        } else {
            fold_stmt(it->stmt);
        }
    }
}
