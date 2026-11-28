/* ============================================================================
 *  QIU++ 原生后端 —— 机器码编码器接口
 *
 *  同一套 API 同时支持：
 *    - x86-64（AMD64 / PE32+）
 *    - x86   （i386   / PE32）
 *
 *  设计：代码生成器（native.c）只调用这里的抽象指令，
 *        架构差异全部由编码器内部消化。
 * ==========================================================================*/
#ifndef QIU_ASM_H
#define QIU_ASM_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

/* 通用寄存器编号（x64 语义；x86 只使用 0..7） */
enum {
    RAX = 0, RCX = 1, RDX = 2, RBX = 3,
    RSP = 4, RBP = 5, RSI = 6, RDI = 7,
    R8 = 8, R9 = 9, R10 = 10, R11 = 11,
    R12 = 12, R13 = 13, R14 = 14, R15 = 15
};

/* 条件码（与 x86 Jcc 的 4 位编码一致） */
enum {
    CC_O  = 0x0, CC_NO = 0x1,
    CC_B  = 0x2, CC_AE = 0x3,
    CC_E  = 0x4, CC_NE = 0x5,
    CC_BE = 0x6, CC_A  = 0x7,
    CC_S  = 0x8, CC_NS = 0x9,
    CC_L  = 0xC, CC_GE = 0xD,
    CC_LE = 0xE, CC_G  = 0xF
};

/* 重定位种类 —— 节区地址只有在最后才能确定 */
typedef enum {
    FIX_LABEL = 0,   /* 相对跳转，目标是内部标签 */
    FIX_STR,         /* 字符串常量地址 */
    FIX_GVAR,        /* 全局变量地址 */
    FIX_IAT,         /* 导入函数槽（IAT） */
    FIX_FUNC         /* 用户函数入口 */
} FixTarget;

typedef struct {
    int32_t  off;      /* 待回填的 4 字节位置 */
    uint8_t  target;   /* FixTarget */
    uint8_t  relative; /* 1 = rel32（相对下一条指令），0 = 绝对地址 */
    int32_t  idx;      /* 目标索引 */
} Fixup;

typedef struct {
    uint8_t* code;
    int32_t  len, cap;
    int      is64;

    int32_t* labels;      /* 标签位置，-1 表示尚未绑定 */
    int32_t  nlabels, caplabels;

    Fixup*   fixes;
    int32_t  nfixes, capfixes;

    int32_t  nimports;    /* IAT 槽数量（由代码生成器登记） */
    int32_t  last_func_end;
} Asm;

void asm_init(Asm* a, int is64);
void asm_free(Asm* a);

int32_t asm_label(Asm* a);
void    asm_bind(Asm* a, int32_t lbl);

/* ---- 栈与数据传送 ---- */
void asm_push(Asm* a, int reg);
void asm_pop(Asm* a, int reg);
void asm_mov_rr(Asm* a, int dst, int src);
void asm_mov_ri(Asm* a, int reg, int64_t imm);
void asm_mov_r_local(Asm* a, int reg, int32_t disp);
void asm_mov_local_r(Asm* a, int32_t disp, int reg);
void asm_mov_r_global(Asm* a, int reg, int gid);
void asm_mov_global_r(Asm* a, int gid, int reg);
void asm_lea_str(Asm* a, int reg, int32_t sid);
void asm_lea_global(Asm* a, int reg, int32_t gid);
void asm_lea_local(Asm* a, int reg, int32_t disp);

/* ---- 整数运算 ---- */
void asm_add_rr(Asm* a, int dst, int src);
void asm_sub_rr(Asm* a, int dst, int src);
void asm_imul_rr(Asm* a, int dst, int src);
void asm_and_rr(Asm* a, int dst, int src);
void asm_or_rr(Asm* a, int dst, int src);
void asm_xor_rr(Asm* a, int dst, int src);
void asm_cmp_rr(Asm* a, int x, int y);
void asm_add_imm(Asm* a, int reg, int32_t imm);
void asm_sub_imm(Asm* a, int reg, int32_t imm);
void asm_cmp_imm(Asm* a, int reg, int32_t imm);
void asm_neg(Asm* a, int reg);
void asm_not(Asm* a, int reg);
void asm_cqo(Asm* a);          /* x64: cqo / x86: cdq */
void asm_idiv(Asm* a, int reg);
void asm_shl_imm(Asm* a, int reg, int imm);
void asm_sar_imm(Asm* a, int reg, int imm);

/* ---- 布尔与跳转 ---- */
void asm_setcc(Asm* a, int cc, int reg);
void asm_movzx8(Asm* a, int reg);
void asm_test_rr(Asm* a, int x, int y);
void asm_jmp(Asm* a, int32_t lbl);
void asm_jcc(Asm* a, int cc, int32_t lbl);
void asm_call_label(Asm* a, int32_t lbl);
void asm_call_import(Asm* a, int32_t slot);
void asm_call_reg(Asm* a, int reg);
void asm_ret(Asm* a);

/* ---- 浮点 / SSE2 ---- */
void asm_movq_rx(Asm* a, int xmm, int reg);    /* movq xmm, reg */
void asm_movq_xr(Asm* a, int reg, int xmm);    /* movq reg, xmm */
void asm_movsd_rr(Asm* a, int dst, int src);   /* movsd xmm, xmm */
void asm_movsd_x_local(Asm* a, int xmm, int32_t disp);
void asm_movsd_local_x(Asm* a, int32_t disp, int xmm);
void asm_addsd(Asm* a, int dst, int src);
void asm_subsd(Asm* a, int dst, int src);
void asm_mulsd(Asm* a, int dst, int src);
void asm_divsd(Asm* a, int dst, int src);
void asm_sqrtsd(Asm* a, int dst, int src);
void asm_ucomisd(Asm* a, int x, int y);
void asm_cvtsi2sd(Asm* a, int xmm, int reg);
void asm_cvttsd2si(Asm* a, int reg, int xmm);
void asm_xorpd(Asm* a, int dst, int src);
void asm_subsd_self(Asm* a, int xmm);          /* xmm = 0.0 */

#endif /* QIU_ASM_H */
