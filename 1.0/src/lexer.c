/* ============================================================================
 *  QIU++ 编译器 —— 基础设施 + 词法分析器
 * ==========================================================================*/
#include "qiu.h"
#include <ctype.h>

/* ---------------------------------------------------------------- 内存工具 */
void* xmalloc(size_t n) {
    void* p = malloc(n ? n : 1);
    if (!p) { fprintf(stderr, "qiuc: 内存不足\n"); exit(1); }
    return p;
}
void* xcalloc(size_t n, size_t sz) {
    void* p = calloc(n ? n : 1, sz ? sz : 1);
    if (!p) { fprintf(stderr, "qiuc: 内存不足\n"); exit(1); }
    return p;
}
void* xrealloc(void* p, size_t n) {
    void* q = realloc(p, n ? n : 1);
    if (!q) { fprintf(stderr, "qiuc: 内存不足\n"); exit(1); }
    return q;
}
char* xstrndup(const char* s, int n) {
    char* r = (char*)xmalloc((size_t)n + 1);
    memcpy(r, s, (size_t)n);
    r[n] = '\0';
    return r;
}
char* xstrdup(const char* s) { return xstrndup(s, (int)strlen(s)); }

/* ---------------------------------------------------------------- 源文件 */
static char* read_whole_file(const char* path, int* out_len) {
    FILE* f = fopen(path, "rb");
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long sz = ftell(f);
    if (sz < 0) { fclose(f); return NULL; }
    rewind(f);
    char* buf = (char*)xmalloc((size_t)sz + 2);
    size_t got = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    buf[got] = '\0';
    *out_len = (int)got;
    return buf;
}

SourceFile* source_load(const char* path) {
    int len = 0;
    char* text = read_whole_file(path, &len);
    if (!text) {
        fprintf(stderr, "qiuc: 无法打开源文件 '%s'\n", path);
        exit(1);
    }
    SourceFile* sf = (SourceFile*)xcalloc(1, sizeof(SourceFile));
    sf->path = xstrdup(path);
    sf->src  = text;
    sf->len  = len;
    return sf;
}

SourceFile* source_from_string(const char* name, const char* text) {
    SourceFile* sf = (SourceFile*)xcalloc(1, sizeof(SourceFile));
    sf->path = xstrdup(name);
    sf->src  = xstrdup(text);
    sf->len  = (int)strlen(text);
    return sf;
}

/* ---------------------------------------------------------------- 诊断 */
/* 取第 line 行的内容（1 基），写入 out；返回是否成功 */
static bool get_source_line(SourceFile* sf, int line, char* out, int outsz) {
    if (!sf || line <= 0) return false;
    const char* p = sf->src;
    int cur = 1;
    while (cur < line && *p) {
        if (*p == '\n') cur++;
        p++;
    }
    if (cur != line) return false;
    int i = 0;
    while (*p && *p != '\n' && *p != '\r' && i < outsz - 1) out[i++] = *p++;
    out[i] = '\0';
    return true;
}

static void print_tab_expanded(const char* s) {
    for (; *s; s++) {
        if (*s == '\t') fputs("    ", stderr);
        else fputc(*s, stderr);
    }
}

static void diag_emit(const char* level, SourceFile* sf, int line, int col,
                      const char* fmt, va_list ap) {
    fflush(stdout);
    if (sf && sf->path)
        fprintf(stderr, "\n%s:%d:%d: %s: ", sf->path, line, col, level);
    else
        fprintf(stderr, "\n%s: ", level);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);

    char buf[512];
    if (get_source_line(sf, line, buf, (int)sizeof(buf))) {
        fprintf(stderr, "  %4d | ", line);
        print_tab_expanded(buf);
        fputc('\n', stderr);
        fprintf(stderr, "       | ");
        for (int i = 1; i < col; i++) {
            char sc = (i - 1 < (int)strlen(buf)) ? buf[i - 1] : ' ';
            fputc(sc == '\t' ? '\t' : ' ', stderr);
        }
        fputs("^\n", stderr);
    }
    fputc('\n', stderr);
}

void diag_fatal(SourceFile* sf, int line, int col, const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    diag_emit("错误", sf, line, col, fmt, ap);
    va_end(ap);
    exit(1);
}

void diag_warn(SourceFile* sf, int line, int col, const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    diag_emit("警告", sf, line, col, fmt, ap);
    va_end(ap);
}

/* ---------------------------------------------------------------- 类型 */
Type TY_INT_S    = { TY_INT,    NULL };
Type TY_FLOAT_S  = { TY_FLOAT,  NULL };
Type TY_BOOL_S   = { TY_BOOL,   NULL };
Type TY_STRING_S = { TY_STRING, NULL };
Type TY_VOID_S   = { TY_VOID,   NULL };
Type TY_UNKNOWN_S= { TY_UNKNOWN,NULL };

Type* type_array(Type* elem) {
    Type* t = (Type*)xcalloc(1, sizeof(Type));
    t->kind = TY_ARRAY;
    t->elem = elem;
    return t;
}

bool type_eq(Type* a, Type* b) {
    if (a == b) return true;
    if (!a || !b) return false;
    if (a->kind != b->kind) return false;
    if (a->kind == TY_ARRAY) return type_eq(a->elem, b->elem);
    return true;
}

const char* type_name(Type* t) {
    if (!t) return "?";
    switch (t->kind) {
        case TY_INT:    return "int";
        case TY_FLOAT:  return "float";
        case TY_BOOL:   return "bool";
        case TY_STRING: return "string";
        case TY_VOID:   return "void";
        case TY_ARRAY: {
            static char bufs[8][64];
            static int idx = 0;
            char* buf = bufs[idx++ & 7];
            snprintf(buf, 64, "[%s]", type_name(t->elem));
            return buf;
        }
        default: return "unknown";
    }
}

const char* c_type(Type* t) {
    if (!t) return "qiu_int";
    switch (t->kind) {
        case TY_INT:    return "qiu_int";
        case TY_FLOAT:  return "qiu_float";
        case TY_BOOL:   return "qiu_bool";
        case TY_STRING: return "qiu_str";
        case TY_VOID:   return "void";
        case TY_ARRAY:  return "qiu_arr";
        default:        return "qiu_int";
    }
}

/* ---------------------------------------------------------------- 词法 */
typedef struct { const char* word; TokenKind kind; } Keyword;
static const Keyword KEYWORDS[] = {
    { "let",    TK_LET      }, { "var",    TK_VAR      },
    { "const",  TK_CONST    }, { "func",   TK_FUNC     },
    { "return", TK_RETURN   }, { "if",     TK_IF       },
    { "else",   TK_ELSE     }, { "while",  TK_WHILE    },
    { "for",    TK_FOR      }, { "in",     TK_IN       },
    { "break",  TK_BREAK    }, { "continue", TK_CONTINUE },
    { "true",   TK_TRUE     }, { "false",  TK_FALSE    },
    { "nil",    TK_NIL      },
    { "int",    TK_INT_KW   }, { "float",  TK_FLOAT_KW },
    { "bool",   TK_BOOL_KW  }, { "string", TK_STRING_KW },
    { "void",   TK_VOID_KW  },
};
static const int NKEYWORDS = (int)(sizeof(KEYWORDS) / sizeof(KEYWORDS[0]));

void lex_init(Lexer* lx, SourceFile* sf) {
    memset(lx, 0, sizeof(*lx));
    lx->sf   = sf;
    lx->p    = sf->src;
    lx->line = 1;
    lx->col  = 1;
    lex_next(lx);
}

static bool is_alpha_ch(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}
static bool is_digit_ch(char c) { return c >= '0' && c <= '9'; }

static TokenKind keyword_lookup(const char* s, int len) {
    for (int i = 0; i < NKEYWORDS; i++) {
        if ((int)strlen(KEYWORDS[i].word) == len && memcmp(KEYWORDS[i].word, s, (size_t)len) == 0)
            return KEYWORDS[i].kind;
    }
    return TK_IDENT;
}

/* 把源码里的字符串字面量解码进 sval（处理转义） */
static char* decode_string(SourceFile* sf, const char* s, int len, int line, int col, int* out_len) {
    char* out = (char*)xmalloc((size_t)len + 1);
    int k = 0;
    for (int i = 0; i < len; i++) {
        char c = s[i];
        if (c != '\\') { out[k++] = c; continue; }
        i++;
        if (i >= len) diag_fatal(sf, line, col, "字符串末尾出现孤立的反斜杠");
        switch (s[i]) {
            case 'n':  out[k++] = '\n'; break;
            case 't':  out[k++] = '\t'; break;
            case 'r':  out[k++] = '\r'; break;
            case '0':  out[k++] = '\0'; break;
            case '\\': out[k++] = '\\'; break;
            case '"':  out[k++] = '"';  break;
            case '\'': out[k++] = '\''; break;
            default:
                diag_fatal(sf, line, col, "未知的转义字符 '\\%c'", s[i]);
        }
    }
    out[k] = '\0';
    *out_len = k;
    return out;
}

void lex_next(Lexer* lx) {
    SourceFile* sf = lx->sf;

    /* ---- 跳过空白与注释 ---- */
    for (;;) {
        char c = *lx->p;
        if (c == ' ' || c == '\t' || c == '\r') { lx->p++; lx->col++; continue; }
        if (c == '\n') { lx->p++; lx->line++; lx->col = 1; continue; }
        if (c == '/' && lx->p[1] == '/') {
            while (*lx->p && *lx->p != '\n') lx->p++;
            continue;
        }
        if (c == '/' && lx->p[1] == '*') {
            int sl = lx->line, sc = lx->col;
            lx->p += 2; lx->col += 2;
            for (;;) {
                if (!*lx->p) diag_fatal(sf, sl, sc, "块注释 /* 缺少闭合的 */");
                if (lx->p[0] == '*' && lx->p[1] == '/') { lx->p += 2; lx->col += 2; break; }
                if (*lx->p == '\n') { lx->p++; lx->line++; lx->col = 1; }
                else { lx->p++; lx->col++; }
            }
            continue;
        }
        break;
    }

    Token* t = &lx->tok;
    memset(t, 0, sizeof(*t));
    t->line  = lx->line;
    t->col   = lx->col;
    t->start = lx->p;

    char c = *lx->p;
    if (c == '\0') { t->kind = TK_EOF; t->len = 0; return; }

    /* ---- 标识符 / 关键字 ---- */
    if (is_alpha_ch(c)) {
        const char* s = lx->p;
        while (is_alpha_ch(*lx->p) || is_digit_ch(*lx->p)) { lx->p++; lx->col++; }
        int len = (int)(lx->p - s);
        t->len  = len;
        t->kind = keyword_lookup(s, len);
        return;
    }

    /* ---- 数字 ---- */
    if (is_digit_ch(c)) {
        const char* s = lx->p;
        bool is_float = false;

        if (c == '0' && (lx->p[1] == 'x' || lx->p[1] == 'X')) {
            lx->p += 2; lx->col += 2;
            const char* hs = lx->p;
            while (isxdigit((unsigned char)*lx->p) || *lx->p == '_') { lx->p++; lx->col++; }
            if (lx->p == hs) diag_fatal(sf, t->line, t->col, "十六进制字面量缺少数字");
            char tmp[64];
            int n = 0;
            for (const char* q = hs; q < lx->p && n < 63; q++)
                if (*q != '_') tmp[n++] = *q;
            tmp[n] = '\0';
            t->kind = TK_INT_LIT;
            t->ival = (int64_t)strtoull(tmp, NULL, 16);
            t->len  = (int)(lx->p - s);
            return;
        }

        while (is_digit_ch(*lx->p) || (*lx->p == '_' && is_digit_ch(lx->p[1]))) { lx->p++; lx->col++; }

        if (*lx->p == '.' && is_digit_ch(lx->p[1])) {
            is_float = true;
            lx->p++; lx->col++;
            while (is_digit_ch(*lx->p) || (*lx->p == '_' && is_digit_ch(lx->p[1]))) { lx->p++; lx->col++; }
        }
        if (*lx->p == 'e' || *lx->p == 'E') {
            char n1 = lx->p[1];
            if (is_digit_ch(n1) || ((n1 == '+' || n1 == '-') && is_digit_ch(lx->p[2]))) {
                is_float = true;
                lx->p++; lx->col++;
                if (*lx->p == '+' || *lx->p == '-') { lx->p++; lx->col++; }
                while (is_digit_ch(*lx->p)) { lx->p++; lx->col++; }
            }
        }

        int len = (int)(lx->p - s);
        char tmp[128];
        int n = 0;
        for (int i = 0; i < len && n < 127; i++)
            if (s[i] != '_') tmp[n++] = s[i];
        tmp[n] = '\0';
        t->len = len;
        if (is_float) {
            t->kind = TK_FLOAT_LIT;
            t->fval = strtod(tmp, NULL);
        } else {
            t->kind = TK_INT_LIT;
            t->ival = (int64_t)strtoll(tmp, NULL, 10);
        }
        return;
    }

    /* ---- 字符串 ---- */
    if (c == '"') {
        int sl = lx->line, sc = lx->col;
        lx->p++; lx->col++;
        const char* s = lx->p;
        while (*lx->p && *lx->p != '"') {
            if (*lx->p == '\n') diag_fatal(sf, sl, sc, "字符串字面量不能跨行（缺少收尾的 \"）");
            if (*lx->p == '\\' && lx->p[1]) { lx->p += 2; lx->col += 2; }
            else { lx->p++; lx->col++; }
        }
        if (!*lx->p) diag_fatal(sf, sl, sc, "字符串字面量缺少收尾的 \"");
        int rawlen = (int)(lx->p - s);
        lx->p++; lx->col++;
        t->kind = TK_STR_LIT;
        t->len  = (int)(lx->p - t->start);
        int decoded_len = 0;
        t->sval = decode_string(sf, s, rawlen, sl, sc, &decoded_len);
        t->ival = decoded_len;
        return;
    }

    /* ---- 运算符与标点（最长匹配） ---- */
    lx->p++; lx->col++;
    switch (c) {
        case '+':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_PLUS_EQ; }
            else t->kind = TK_PLUS;
            break;
        case '-':
            if (*lx->p == '>') { lx->p++; lx->col++; t->kind = TK_ARROW; }
            else if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_MINUS_EQ; }
            else t->kind = TK_MINUS;
            break;
        case '*':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_STAR_EQ; }
            else t->kind = TK_STAR;
            break;
        case '/':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_SLASH_EQ; }
            else t->kind = TK_SLASH;
            break;
        case '%': t->kind = TK_PERCENT; break;
        case '=':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_EQ; }
            else t->kind = TK_ASSIGN;
            break;
        case '!':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_NE; }
            else t->kind = TK_BANG;
            break;
        case '<':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_LE; }
            else t->kind = TK_LT;
            break;
        case '>':
            if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_GE; }
            else t->kind = TK_GT;
            break;
        case '&':
            if (*lx->p == '&') { lx->p++; lx->col++; t->kind = TK_ANDAND; }
            else diag_fatal(sf, t->line, t->col, "单个 '&' 不是合法运算符，请使用 '&&'");
            break;
        case '|':
            if (*lx->p == '|') { lx->p++; lx->col++; t->kind = TK_OROR; }
            else diag_fatal(sf, t->line, t->col, "单个 '|' 不是合法运算符，请使用 '||'");
            break;
        case '(': t->kind = TK_LPAREN;   break;
        case ')': t->kind = TK_RPAREN;   break;
        case '{': t->kind = TK_LBRACE;   break;
        case '}': t->kind = TK_RBRACE;   break;
        case '[': t->kind = TK_LBRACKET; break;
        case ']': t->kind = TK_RBRACKET; break;
        case ',': t->kind = TK_COMMA;    break;
        case ';': t->kind = TK_SEMI;     break;
        case ':': t->kind = TK_COLON;    break;
        case '.':
            if (*lx->p == '.') {
                lx->p++; lx->col++;
                if (*lx->p == '=') { lx->p++; lx->col++; t->kind = TK_DOTDOTEQ; }
                else t->kind = TK_DOTDOT;
            } else {
                diag_fatal(sf, t->line, t->col, "孤立的 '.'（QIU++ 暂不支持成员访问）");
            }
            break;
        default:
            diag_fatal(sf, t->line, t->col, "无法识别的字符 '%c' (0x%02X)", c, (unsigned char)c);
    }
    t->len = (int)(lx->p - t->start);
}

const char* token_desc(TokenKind k) {
    switch (k) {
        case TK_EOF:        return "文件结尾";
        case TK_IDENT:      return "标识符";
        case TK_INT_LIT:    return "整数字面量";
        case TK_FLOAT_LIT:  return "浮点数字面量";
        case TK_STR_LIT:    return "字符串字面量";
        case TK_LET:        return "'let'";
        case TK_VAR:        return "'var'";
        case TK_CONST:      return "'const'";
        case TK_FUNC:       return "'func'";
        case TK_RETURN:     return "'return'";
        case TK_IF:         return "'if'";
        case TK_ELSE:       return "'else'";
        case TK_WHILE:      return "'while'";
        case TK_FOR:        return "'for'";
        case TK_IN:         return "'in'";
        case TK_BREAK:      return "'break'";
        case TK_CONTINUE:   return "'continue'";
        case TK_TRUE:       return "'true'";
        case TK_FALSE:      return "'false'";
        case TK_NIL:        return "'nil'";
        case TK_INT_KW:     return "'int'";
        case TK_FLOAT_KW:   return "'float'";
        case TK_BOOL_KW:    return "'bool'";
        case TK_STRING_KW:  return "'string'";
        case TK_VOID_KW:    return "'void'";
        case TK_PLUS:       return "'+'";
        case TK_MINUS:      return "'-'";
        case TK_STAR:       return "'*'";
        case TK_SLASH:      return "'/'";
        case TK_PERCENT:    return "'%'";
        case TK_ASSIGN:     return "'='";
        case TK_EQ:         return "'=='";
        case TK_NE:         return "'!='";
        case TK_LT:         return "'<'";
        case TK_GT:         return "'>'";
        case TK_LE:         return "'<='";
        case TK_GE:         return "'>='";
        case TK_ANDAND:     return "'&&'";
        case TK_OROR:       return "'||'";
        case TK_BANG:       return "'!'";
        case TK_PLUS_EQ:    return "'+='";
        case TK_MINUS_EQ:   return "'-='";
        case TK_STAR_EQ:    return "'*='";
        case TK_SLASH_EQ:   return "'/='";
        case TK_LPAREN:     return "'('";
        case TK_RPAREN:     return "')'";
        case TK_LBRACE:     return "'{'";
        case TK_RBRACE:     return "'}'";
        case TK_LBRACKET:   return "'['";
        case TK_RBRACKET:   return "']'";
        case TK_COMMA:      return "','";
        case TK_SEMI:       return "';'";
        case TK_COLON:      return "':'";
        case TK_ARROW:      return "'->'";
        case TK_DOTDOT:     return "'..'";
        case TK_DOTDOTEQ:   return "'..='";
        default:            return "未知 token";
    }
}

/* ---------------------------------------------------------------- AST 构造 */
Expr* expr_new(ExprKind k, int line, int col) {
    Expr* e = (Expr*)xcalloc(1, sizeof(Expr));
    e->kind = k;
    e->line = line;
    e->col  = col;
    return e;
}

void expr_add(Expr* owner, Expr* item) {
    VEC_PUSH(owner->items, owner->nitems, owner->capitems, item);
}

Stmt* stmt_new(StmtKind k, int line, int col) {
    Stmt* s = (Stmt*)xcalloc(1, sizeof(Stmt));
    s->kind = k;
    s->line = line;
    s->col  = col;
    return s;
}

void stmt_add(Stmt* block, Stmt* s) {
    VEC_PUSH(block->stmts, block->nstmts, block->capstmts, s);
}

Func* func_new(const char* name, int line, int col) {
    Func* f = (Func*)xcalloc(1, sizeof(Func));
    f->name = xstrdup(name);
    f->line = line;
    f->col  = col;
    return f;
}

void func_add_param(Func* f, const char* name, Type* t) {
    if (f->nparams >= f->capparams) {
        f->capparams = f->capparams ? f->capparams * 2 : 8;
        f->pnames = (char**)xrealloc(f->pnames, sizeof(char*) * (size_t)f->capparams);
        f->ptypes = (Type**)xrealloc(f->ptypes, sizeof(Type*) * (size_t)f->capparams);
    }
    f->pnames[f->nparams] = xstrdup(name);
    f->ptypes[f->nparams] = t;
    f->nparams++;
}
