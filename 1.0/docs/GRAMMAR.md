# QIU++ 语法规范（EBNF）

```
program     = { top_item } EOF ;
top_item    = func_decl | statement ;

(* ---------- 声明 ---------- *)
func_decl   = "func" IDENT "(" [ params ] ")" [ "->" type ] block ;
params      = param { "," param } ;
param       = IDENT ":" type ;

type        = "int" | "float" | "bool" | "string" | "void"
            | "[" type "]" ;

let_stmt    = ( "let" | "var" | "const" ) IDENT [ ":" type ]
              [ "=" expr ] ";" ;

(* ---------- 语句 ---------- *)
statement   = let_stmt
            | if_stmt
            | while_stmt
            | for_stmt
            | return_stmt
            | break_stmt
            | continue_stmt
            | block
            | expr_stmt ;

if_stmt     = "if" expr block [ "else" ( if_stmt | block ) ] ;
while_stmt  = "while" expr block ;
for_stmt    = "for" IDENT "in" range ;

range       = expr ( ".." | "..=" ) expr ;

return_stmt = "return" [ expr ] ";" ;
break_stmt  = "break" ";" ;
continue_stmt = "continue" ";" ;

block       = "{" { statement } "}" ;
expr_stmt   = expr ";" ;

(* ---------- 表达式（按优先级从低到高） ---------- *)
expr        = assign ;
assign      = logic_or [ assign_op assign ] ;
assign_op   = "=" | "+=" | "-=" | "*=" | "/=" ;

logic_or    = logic_and { "||" logic_and } ;
logic_and   = equality  { "&&" equality } ;
equality    = relational { ( "==" | "!=" ) relational } ;
relational  = additive { ( "<" | ">" | "<=" | ">=" ) additive } ;
additive    = multiply { ( "+" | "-" ) multiply } ;
multiply    = unary { ( "*" | "/" | "%" ) unary } ;
unary       = ( "-" | "!" ) unary | postfix ;
postfix     = primary { "[" expr "]" } ;

primary     = INT_LIT
            | FLOAT_LIT
            | STRING_LIT
            | "true" | "false" | "nil"
            | IDENT
            | IDENT "(" [ args ] ")"
            | "int" "(" expr ")"
            | "float" "(" expr ")"
            | "(" expr ")"
            | array_lit ;

array_lit   = "[" [ expr { "," expr } ] "]" ;
args        = expr { "," expr } ;

(* ---------- 词法 ---------- *)
IDENT       = letter { letter | digit | "_" } ;
INT_LIT     = decimal | hex ;
FLOAT_LIT   = decimal "." decimal [ exponent ] ;
STRING_LIT  = '"' { any_char | escape } '"' ;
escape      = "\n" | "\t" | "\r" | "\0" | "\\" | '\"' | "\'" ;
comment     = "//" { any_char } newline
            | "/*" { any_char } "*/" ;
```

## 优先级表

| 优先级 | 运算符 | 结合性 |
|--------|--------|--------|
| 1 (最低) | `=` `+=` `-=` `*=` `/=` | 右结合 |
| 2 | `\|\|` | 左结合 |
| 3 | `&&` | 左结合 |
| 4 | `==` `!=` | 左结合 |
| 5 | `<` `>` `<=` `>=` | 左结合 |
| 6 | `+` `-` | 左结合 |
| 7 | `*` `/` `%` | 左结合 |
| 8 | 一元 `-` `!` | 右结合 |
| 9 (最高) | `[]` `()` | 左结合 |

## 类型规则摘要

| 运算 | 操作数 | 结果 |
|------|--------|------|
| `+ - * /` | int×int | int |
| `+ - * /` | 含 float | float |
| `+` | 任一侧为 string | string（另一侧自动转字符串） |
| `%` | int×int | int |
| `== != < > <= >=` | 数值 / string / bool | bool |
| `&& \|\| !` | bool | bool |

隐式转换只允许 `int → float`。反向必须写 `int(x)`。

## 编译器阶段

```
source ──lexer.c──► tokens ──parser.c──► AST ──codegen.c──► C11 ──gcc──► exe
                                    │
                                    └─ 类型推断与检查（同文件）
```
