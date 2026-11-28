/* ============================================================================
 *  QIU++ 编译器 —— 公共头文件
 *  QIU++ : a small, statically typed, compiled language
 *  编译器把 .qiu 编译为 C，再由 gcc 编译为原生可执行文件
 * ==========================================================================*/
#ifndef QIU_H
#define QIU_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdarg.h>

#define QIU_VERSION   "1.0.0"
#define QIU_EXT       ".qiu"

/* ---------------------------------------------------------------- 基础工具 */
void* xmalloc(size_t n);
void* xcalloc(size_t n, size_t sz);
void* xrealloc(void* p, size_t n);
char* xstrndup(const char* s, int n);
char* xstrdup(const char* s);

#define VEC_PUSH(arr, n, cap, item)                                            \
    do {                                                                       \
        if ((n) >= (cap)) {                                                    \
            (cap) = (cap) ? (cap) * 2 : 8;                                     \
            (arr) = xrealloc((arr), sizeof(*(arr)) * (size_t)(cap));           \
        }                                                                      \
        (arr)[(n)++] = (item);                                                 \
    } while (0)

/* ---------------------------------------------------------------- 源文件 */
typedef struct {
    const char* path;   /* 文件路径（用于诊断信息） */
    char*       src;    /* 完整源码 */
    int         len;
} SourceFile;

SourceFile* source_load(const char* path);
SourceFile* source_from_string(const char* name, const char* text);

/* 诊断：致命错误，打印源码上下文后退出 */
void diag_fatal(SourceFile* sf, int line, int col, const char* fmt, ...);
void diag_warn (SourceFile* sf, int line, int col, const char* fmt, ...);

/* ---------------------------------------------------------------- 词法分析 */
typedef enum {
    TK_EOF = 0,
    TK_IDENT, TK_INT_LIT, TK_FLOAT_LIT, TK_STR_LIT,

    /* 关键字 */
    TK_LET, TK_VAR, TK_CONST, TK_FUNC, TK_RETURN,
    TK_IF, TK_ELSE, TK_WHILE, TK_FOR, TK_IN,
    TK_BREAK, TK_CONTINUE,
    TK_TRUE, TK_FALSE, TK_NIL,
    TK_INT_KW, TK_FLOAT_KW, TK_BOOL_KW, TK_STRING_KW, TK_VOID_KW,

    /* 运算符 */
    TK_PLUS, TK_MINUS, TK_STAR, TK_SLASH, TK_PERCENT,
    TK_ASSIGN, TK_EQ, TK_NE, TK_LT, TK_GT, TK_LE, TK_GE,
    TK_ANDAND, TK_OROR, TK_BANG,
    TK_PLUS_EQ, TK_MINUS_EQ, TK_STAR_EQ, TK_SLASH_EQ,

    /* 标点 */
    TK_LPAREN, TK_RPAREN, TK_LBRACE, TK_RBRACE,
    TK_LBRACKET, TK_RBRACKET,
    TK_COMMA, TK_SEMI, TK_COLON, TK_ARROW,
    TK_DOTDOT, TK_DOTDOTEQ
} TokenKind;

typedef struct {
    TokenKind   kind;
    const char* start;   /* 指向源码，不拥有 */
    int         len;
    int         line, col;
    int64_t     ival;
    double      fval;
    char*       sval;    /* 字符串字面量：解码后的内容（拥有） */
} Token;

typedef struct {
    SourceFile* sf;
    const char* p;
    int         line, col;
    Token       tok;     /* 当前 token */
} Lexer;

void  lex_init(Lexer* lx, SourceFile* sf);
void  lex_next(Lexer* lx);
const char* token_desc(TokenKind k);

/* ---------------------------------------------------------------- 类型 */
typedef enum {
    TY_UNKNOWN = 0, TY_VOID, TY_INT, TY_FLOAT, TY_BOOL, TY_STRING, TY_ARRAY
} TypeKind;

typedef struct Type {
    TypeKind     kind;
    struct Type* elem;   /* TY_ARRAY 的元素类型 */
} Type;

extern Type TY_INT_S, TY_FLOAT_S, TY_BOOL_S, TY_STRING_S, TY_VOID_S, TY_UNKNOWN_S;
Type* type_array(Type* elem);
bool  type_eq(Type* a, Type* b);
const char* type_name(Type* t);   /* int / float / bool / string / [int] */
const char* c_type(Type* t);      /* qiu_int / qiu_float / ... */

/* ---------------------------------------------------------------- AST */
typedef enum {
    EX_INT, EX_FLOAT, EX_STR, EX_BOOL,
    EX_IDENT, EX_BINARY, EX_UNARY, EX_CALL,
    EX_INDEX, EX_ARRAYLIT, EX_ASSIGN, EX_RANGE
} ExprKind;

typedef struct Expr Expr;
struct Expr {
    ExprKind kind;
    int      line, col;
    Type*    type;        /* 类型推断结果（缓存） */

    /* 字面量 */
    int64_t  ival;
    double   fval;
    char*    sval;
    int      slen;
    bool     bval;

    /* 标识符 / 调用名 */
    char*    name;

    /* 一元 / 二元 / 赋值 的运算符 */
    TokenKind op;

    /* 通用子节点 */
    Expr*    a;
    Expr*    b;
    Expr*    c;           /* 仅 EX_RANGE 的步长，保留 */

    /* 调用参数 / 数组元素 */
    Expr**   items;
    int      nitems, capitems;

    /* 赋值目标（EX_ASSIGN 的 a 即 target，便于复用） */
};

Expr* expr_new(ExprKind k, int line, int col);
void  expr_add(Expr* owner, Expr* item);

typedef enum {
    ST_LET, ST_EXPR, ST_IF, ST_WHILE, ST_FOR,
    ST_RETURN, ST_BREAK, ST_CONTINUE, ST_BLOCK
} StmtKind;

typedef struct Stmt Stmt;
struct Stmt {
    StmtKind kind;
    int      line, col;

    /* ST_LET */
    int      let_kind;      /* 0 = let, 1 = var, 2 = const */
    char*    name;
    Type*    decl_type;     /* 可空 */
    Expr*    init;          /* 可空 */
    int      is_global;     /* 顶层时由 parser 标记 */

    /* 通用表达式槽 */
    Expr*    expr;

    /* ST_IF / ST_WHILE 条件 */
    Expr*    cond;

    /* 分支与循环体 */
    Stmt*    body;
    Stmt*    else_body;

    /* ST_FOR : for i in from .. to */
    char*    var;
    Expr*    from;
    Expr*    to;
    int      inclusive;

    /* ST_RETURN */
    Expr*    ret;

    /* ST_BLOCK */
    Stmt**   stmts;
    int      nstmts, capstmts;
};

Stmt* stmt_new(StmtKind k, int line, int col);
void  stmt_add(Stmt* block, Stmt* s);

/* 函数 */
typedef struct {
    char*   name;
    char**  pnames;
    Type**  ptypes;
    int     nparams, capparams;
    Type*   ret_type;        /* 源码中标注的返回类型，可空 */
    Type*   resolved_ret;    /* 推断后的返回类型 */
    Stmt*   body;
    int     line, col;
    int     resolved;        /* 是否已确定返回类型 */
} Func;

Func* func_new(const char* name, int line, int col);
void  func_add_param(Func* f, const char* name, Type* t);

/* 顶层项 */
typedef struct TopItem TopItem;
struct TopItem {
    int      is_func;    /* 1 = 函数，0 = 语句 */
    Func*    fn;
    Stmt*    stmt;
    TopItem* next;
};

typedef struct {
    TopItem*    head;
    TopItem*    tail;
    SourceFile* sf;
} Program;

Program* parse_program(SourceFile* sf);

/* AST 优化：常量折叠与死分支消除（两个后端共享） */
void optimize_program(Program* prog);

/* ---------------------------------------------------------------- 后端 */
void codegen_program(Program* prog, FILE* out, const char* src_name);

/* 原生后端：直接生成机器码 + PE，不经 C（Linux 版不编译此后端） */
#ifndef QIU_LINUX_BUILD
int native_compile(Program* prog, const char* outpath, int is64, const char* src_name);
#endif

/* 运行时源码（由 tools/embed 生成，嵌入到 qiuc.exe 内） */
extern const char QIU_RUNTIME_SRC[];

#endif /* QIU_H */
