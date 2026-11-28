/* ============================================================================
 *  QIU++ 编译器 —— 语法分析器（递归下降 + 优先级爬升）
 * ==========================================================================*/
#include "qiu.h"

typedef struct {
    Lexer       lx;
    SourceFile* sf;
    Program*    prog;
} Parser;

/* ---------------------------------------------------------------- 基础 */
static void adv(Parser* p) { lex_next(&p->lx); }
static Token* cur(Parser* p) { return &p->lx.tok; }

static bool check(Parser* p, TokenKind k) { return p->lx.tok.kind == k; }

static bool match(Parser* p, TokenKind k) {
    if (check(p, k)) { adv(p); return true; }
    return false;
}

static void expect(Parser* p, TokenKind k, const char* what) {
    if (!check(p, k)) {
        diag_fatal(p->sf, cur(p)->line, cur(p)->col,
                   "期望 %s，实际遇到 %s", what, token_desc(cur(p)->kind));
    }
    adv(p);
}

static char* expect_ident(Parser* p, const char* what) {
    if (!check(p, TK_IDENT)) {
        diag_fatal(p->sf, cur(p)->line, cur(p)->col,
                   "期望%s，实际遇到 %s", what, token_desc(cur(p)->kind));
    }
    char* s = xstrndup(cur(p)->start, cur(p)->len);
    adv(p);
    return s;
}

/* ---------------------------------------------------------------- 类型 */
static Type* parse_type(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    switch (cur(p)->kind) {
        case TK_INT_KW:    adv(p); return &TY_INT_S;
        case TK_FLOAT_KW:  adv(p); return &TY_FLOAT_S;
        case TK_BOOL_KW:   adv(p); return &TY_BOOL_S;
        case TK_STRING_KW: adv(p); return &TY_STRING_S;
        case TK_VOID_KW:   adv(p); return &TY_VOID_S;
        case TK_LBRACKET: {
            adv(p);
            Type* elem = parse_type(p);
            expect(p, TK_RBRACKET, "']'");
            return type_array(elem);
        }
        default:
            diag_fatal(p->sf, line, col, "期望类型（int/float/bool/string/[T]），实际遇到 %s",
                       token_desc(cur(p)->kind));
            return NULL;
    }
}

/* ---------------------------------------------------------------- 前向声明 */
static Stmt* parse_stmt(Parser* p);
static Stmt* parse_block(Parser* p);
static Expr* parse_expr(Parser* p);

/* ---------------------------------------------------------------- 表达式 */
static int prec_of(TokenKind k) {
    switch (k) {
        case TK_OROR:   return 1;
        case TK_ANDAND: return 2;
        case TK_EQ: case TK_NE:   return 3;
        case TK_LT: case TK_GT: case TK_LE: case TK_GE: return 4;
        case TK_PLUS: case TK_MINUS: return 5;
        case TK_STAR: case TK_SLASH: case TK_PERCENT: return 6;
        default: return 0;
    }
}

static Expr* parse_primary(Parser* p) {
    Token* t = cur(p);
    int line = t->line, col = t->col;

    switch (t->kind) {
        case TK_INT_LIT: {
            Expr* e = expr_new(EX_INT, line, col);
            e->ival = t->ival;
            adv(p);
            return e;
        }
        case TK_FLOAT_LIT: {
            Expr* e = expr_new(EX_FLOAT, line, col);
            e->fval = t->fval;
            adv(p);
            return e;
        }
        case TK_STR_LIT: {
            Expr* e = expr_new(EX_STR, line, col);
            e->sval = xstrndup(t->sval ? t->sval : "", (int)t->ival);
            e->slen = (int)t->ival;
            adv(p);
            return e;
        }
        case TK_TRUE:
        case TK_FALSE: {
            Expr* e = expr_new(EX_BOOL, line, col);
            e->bval = (t->kind == TK_TRUE);
            adv(p);
            return e;
        }
        case TK_NIL: {
            Expr* e = expr_new(EX_STR, line, col);   /* nil 视作空字符串 */
            e->sval = xstrdup("");
            e->slen = 0;
            adv(p);
            return e;
        }
        case TK_IDENT: {
            char* name = xstrndup(t->start, t->len);
            adv(p);
            if (check(p, TK_LPAREN)) {
                adv(p);
                Expr* call = expr_new(EX_CALL, line, col);
                call->name = name;
                if (!check(p, TK_RPAREN)) {
                    for (;;) {
                        expr_add(call, parse_expr(p));
                        if (!match(p, TK_COMMA)) break;
                    }
                }
                expect(p, TK_RPAREN, "')'");
                return call;
            }
            Expr* e = expr_new(EX_IDENT, line, col);
            e->name = name;
            return e;
        }
        /* int(x) / float(x) 这类类型转换：类型名后必须紧跟 '(' */
        case TK_INT_KW:
        case TK_FLOAT_KW:
        case TK_BOOL_KW:
        case TK_STRING_KW: {
            const char* nm = (t->kind == TK_INT_KW)   ? "int"    :
                             (t->kind == TK_FLOAT_KW) ? "float"  :
                             (t->kind == TK_BOOL_KW)  ? "bool"   : "string";
            adv(p);
            if (!check(p, TK_LPAREN)) {
                diag_fatal(p->sf, line, col,
                           "'%s' 是类型名，不能当作变量；转换为字符串请用 str(...)", nm);
            }
            adv(p);
            if (t->kind == TK_STRING_KW) {
                diag_fatal(p->sf, line, col, "请使用 str(...) 而不是 string(...) 进行转换");
            }
            Expr* call = expr_new(EX_CALL, line, col);
            call->name = xstrdup(nm);
            if (!check(p, TK_RPAREN)) {
                for (;;) {
                    expr_add(call, parse_expr(p));
                    if (!match(p, TK_COMMA)) break;
                }
            }
            expect(p, TK_RPAREN, "')'");
            return call;
        }
        case TK_LPAREN: {
            adv(p);
            Expr* e = parse_expr(p);
            expect(p, TK_RPAREN, "')'");
            return e;
        }
        case TK_LBRACKET: {
            Expr* arr = expr_new(EX_ARRAYLIT, line, col);
            adv(p);
            if (!check(p, TK_RBRACKET)) {
                for (;;) {
                    expr_add(arr, parse_expr(p));
                    if (!match(p, TK_COMMA)) break;
                }
            }
            expect(p, TK_RBRACKET, "']'");
            return arr;
        }
        default:
            diag_fatal(p->sf, line, col, "无法解析的表达式起始于 %s", token_desc(t->kind));
            return NULL;
    }
}

static Expr* parse_postfix(Parser* p) {
    Expr* e = parse_primary(p);
    for (;;) {
        if (check(p, TK_LBRACKET)) {
            int line = cur(p)->line, col = cur(p)->col;
            adv(p);
            Expr* idx = parse_expr(p);
            expect(p, TK_RBRACKET, "']'");
            Expr* n = expr_new(EX_INDEX, line, col);
            n->a = e;
            n->b = idx;
            e = n;
        } else {
            break;
        }
    }
    return e;
}

static Expr* parse_unary(Parser* p) {
    if (check(p, TK_MINUS) || check(p, TK_BANG)) {
        TokenKind op = cur(p)->kind;
        int line = cur(p)->line, col = cur(p)->col;
        adv(p);
        Expr* operand = parse_unary(p);
        Expr* e = expr_new(EX_UNARY, line, col);
        e->op = op;
        e->a  = operand;
        return e;
    }
    return parse_postfix(p);
}

static Expr* parse_binary(Parser* p, int min_prec) {
    Expr* lhs = parse_unary(p);
    for (;;) {
        int prec = prec_of(cur(p)->kind);
        if (prec == 0 || prec < min_prec) break;
        TokenKind op = cur(p)->kind;
        int line = cur(p)->line, col = cur(p)->col;
        adv(p);
        Expr* rhs = parse_binary(p, prec + 1);
        Expr* e = expr_new(EX_BINARY, line, col);
        e->op = op;
        e->a  = lhs;
        e->b  = rhs;
        lhs = e;
    }
    return lhs;
}

static bool is_assign_op(TokenKind k) {
    return k == TK_ASSIGN || k == TK_PLUS_EQ || k == TK_MINUS_EQ ||
           k == TK_STAR_EQ || k == TK_SLASH_EQ;
}

static Expr* parse_expr(Parser* p) {
    Expr* lhs = parse_binary(p, 1);
    if (is_assign_op(cur(p)->kind)) {
        TokenKind op = cur(p)->kind;
        int line = cur(p)->line, col = cur(p)->col;
        if (lhs->kind != EX_IDENT && lhs->kind != EX_INDEX) {
            diag_fatal(p->sf, line, col, "赋值号左侧必须是变量或数组元素");
        }
        adv(p);
        Expr* rhs = parse_expr(p);
        Expr* e = expr_new(EX_ASSIGN, line, col);
        e->op = op;
        e->a  = lhs;
        e->b  = rhs;
        return e;
    }
    return lhs;
}

/* ---------------------------------------------------------------- 语句 */
static Stmt* parse_let(Parser* p, int let_kind) {
    int line = cur(p)->line, col = cur(p)->col;
    adv(p);
    Stmt* s = stmt_new(ST_LET, line, col);
    s->let_kind = let_kind;
    s->name = expect_ident(p, "变量名");
    if (match(p, TK_COLON)) s->decl_type = parse_type(p);
    if (match(p, TK_ASSIGN)) s->init = parse_expr(p);
    expect(p, TK_SEMI, "';'");
    if (let_kind == 2 && !s->init) {
        diag_fatal(p->sf, line, col, "常量 '%s' 必须在声明时初始化", s->name);
    }
    return s;
}

static Stmt* parse_if(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    adv(p);
    Stmt* s = stmt_new(ST_IF, line, col);
    s->cond = parse_expr(p);
    if (s->cond->kind == EX_ASSIGN) {
        diag_fatal(p->sf, s->cond->line, s->cond->col,
                   "条件中疑似误用了 '='，比较请使用 '=='");
    }
    s->body = parse_block(p);
    if (match(p, TK_ELSE)) {
        if (check(p, TK_IF)) s->else_body = parse_if(p);
        else                 s->else_body = parse_block(p);
    }
    return s;
}

static Stmt* parse_while(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    adv(p);
    Stmt* s = stmt_new(ST_WHILE, line, col);
    s->cond = parse_expr(p);
    if (s->cond->kind == EX_ASSIGN) {
        diag_fatal(p->sf, s->cond->line, s->cond->col,
                   "条件中疑似误用了 '='，比较请使用 '=='");
    }
    s->body = parse_block(p);
    return s;
}

static Stmt* parse_for(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    adv(p);
    Stmt* s = stmt_new(ST_FOR, line, col);
    s->var = expect_ident(p, "循环变量名");
    expect(p, TK_IN, "'in'");
    s->from = parse_expr(p);
    if (match(p, TK_DOTDOT))          s->inclusive = 0;
    else if (match(p, TK_DOTDOTEQ))   s->inclusive = 1;
    else diag_fatal(p->sf, cur(p)->line, cur(p)->col,
                    "for 循环范围需要 '..' 或 '..='，实际遇到 %s", token_desc(cur(p)->kind));
    s->to = parse_expr(p);
    s->body = parse_block(p);
    return s;
}

static Stmt* parse_block(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    expect(p, TK_LBRACE, "'{'");
    Stmt* b = stmt_new(ST_BLOCK, line, col);
    while (!check(p, TK_RBRACE) && !check(p, TK_EOF)) {
        stmt_add(b, parse_stmt(p));
    }
    if (check(p, TK_EOF)) {
        diag_fatal(p->sf, line, col, "代码块缺少闭合的 '}'");
    }
    expect(p, TK_RBRACE, "'}'");
    return b;
}

static Stmt* parse_stmt(Parser* p) {
    Token* t = cur(p);
    switch (t->kind) {
        case TK_LET:  return parse_let(p, 0);
        case TK_VAR:  return parse_let(p, 1);
        case TK_CONST:return parse_let(p, 2);
        case TK_IF:   return parse_if(p);
        case TK_WHILE:return parse_while(p);
        case TK_FOR:  return parse_for(p);
        case TK_LBRACE: return parse_block(p);
        case TK_RETURN: {
            Stmt* s = stmt_new(ST_RETURN, t->line, t->col);
            adv(p);
            if (!check(p, TK_SEMI)) s->ret = parse_expr(p);
            expect(p, TK_SEMI, "';'");
            return s;
        }
        case TK_BREAK: {
            Stmt* s = stmt_new(ST_BREAK, t->line, t->col);
            adv(p);
            expect(p, TK_SEMI, "';'");
            return s;
        }
        case TK_CONTINUE: {
            Stmt* s = stmt_new(ST_CONTINUE, t->line, t->col);
            adv(p);
            expect(p, TK_SEMI, "';'");
            return s;
        }
        case TK_FUNC:
            diag_fatal(p->sf, t->line, t->col, "函数必须定义在顶层，不能嵌套在代码块中");
            return NULL;
        default: {
            Stmt* s = stmt_new(ST_EXPR, t->line, t->col);
            s->expr = parse_expr(p);
            expect(p, TK_SEMI, "';'");
            return s;
        }
    }
}

/* ---------------------------------------------------------------- 顶层 */
static void parse_func(Parser* p) {
    int line = cur(p)->line, col = cur(p)->col;
    adv(p);
    char* name = expect_ident(p, "函数名");
    Func* f = func_new(name, line, col);
    free(name);

    expect(p, TK_LPAREN, "'('");
    if (!check(p, TK_RPAREN)) {
        for (;;) {
            int pl = cur(p)->line, pc = cur(p)->col;
            char* pname = expect_ident(p, "参数名");
            if (!match(p, TK_COLON)) {
                diag_fatal(p->sf, pl, pc, "参数 '%s' 缺少类型标注（如 %s: int）", pname, pname);
            }
            Type* pt = parse_type(p);
            func_add_param(f, pname, pt);
            free(pname);
            if (!match(p, TK_COMMA)) break;
        }
    }
    expect(p, TK_RPAREN, "')'");

    if (match(p, TK_ARROW)) f->ret_type = parse_type(p);
    f->body = parse_block(p);

    /* 检查重复参数 */
    for (int i = 0; i < f->nparams; i++)
        for (int j = i + 1; j < f->nparams; j++)
            if (strcmp(f->pnames[i], f->pnames[j]) == 0)
                diag_fatal(p->sf, line, col, "函数 '%s' 的参数 '%s' 重复", f->name, f->pnames[i]);

    TopItem* it = (TopItem*)xcalloc(1, sizeof(TopItem));
    it->is_func = 1;
    it->fn = f;
    if (p->prog->tail) p->prog->tail->next = it; else p->prog->head = it;
    p->prog->tail = it;
}

Program* parse_program(SourceFile* sf) {
    Parser p;
    memset(&p, 0, sizeof(p));
    p.sf = sf;
    lex_init(&p.lx, sf);

    Program* prog = (Program*)xcalloc(1, sizeof(Program));
    prog->sf = sf;
    p.prog = prog;

    while (!check(&p, TK_EOF)) {
        if (check(&p, TK_FUNC)) {
            parse_func(&p);
        } else {
            Stmt* s = parse_stmt(&p);
            if (s->kind == ST_LET) s->is_global = 1;
            TopItem* it = (TopItem*)xcalloc(1, sizeof(TopItem));
            it->is_func = 0;
            it->stmt = s;
            if (prog->tail) prog->tail->next = it; else prog->head = it;
            prog->tail = it;
        }
    }
    return prog;
}
