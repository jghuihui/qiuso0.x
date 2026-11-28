/* ============================================================================
 *  QIU++ 原生后端 —— x86 / x86-64 机器码编码器
 *
 *  两种架构共用同一套编码逻辑：
 *    · 整数指令在 x64 下加 REX.W 前缀即为 64 位操作
 *    · x86 下不加前缀，操作数自然是 32 位
 *    · 地址引用：x64 用 RIP 相对，x86 用绝对地址
 * ==========================================================================*/
#include "asm.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

#define GROW(arr, n, cap, need)                                                \
    do {                                                                       \
        if ((n) + (need) > (cap)) {                                            \
            int32_t nc = (cap) ? (cap) * 2 : 256;                              \
            while (nc < (n) + (need)) nc *= 2;                                 \
            (arr) = realloc((arr), sizeof(*(arr)) * (size_t)nc);               \
            if (!(arr)) { fputs("qiuc: 内存不足\n", stderr); exit(1); }        \
            (cap) = nc;                                                        \
        }                                                                      \
    } while (0)

void asm_init(Asm* a, int is64) {
    memset(a, 0, sizeof(*a));
    a->is64 = is64;
    a->last_func_end = -1;
}

void asm_free(Asm* a) {
    free(a->code);
    free(a->labels);
    free(a->fixes);
    memset(a, 0, sizeof(*a));
}

/* ---------------------------------------------------------------- 原始字节 */
static void b1(Asm* a, uint8_t v) {
    GROW(a->code, a->len, a->cap, 1);
    a->code[a->len++] = v;
}

static void b4(Asm* a, uint32_t v) {
    GROW(a->code, a->len, a->cap, 4);
    a->code[a->len++] = (uint8_t)(v & 0xff);
    a->code[a->len++] = (uint8_t)((v >> 8) & 0xff);
    a->code[a->len++] = (uint8_t)((v >> 16) & 0xff);
    a->code[a->len++] = (uint8_t)((v >> 24) & 0xff);
}

static void b8(Asm* a, uint64_t v) {
    b4(a, (uint32_t)(v & 0xffffffffu));
    b4(a, (uint32_t)(v >> 32));
}

static void rex(Asm* a, int w, int r, int x, int b) {
    if (!a->is64) return;
    if (!w && !r && !x && !b) return;
    b1(a, (uint8_t)(0x40 | (w ? 8 : 0) | (r ? 4 : 0) | (x ? 2 : 0) | (b ? 1 : 0)));
}

/* ModRM：寄存器 ← 寄存器 */
static void modrm_rr(Asm* a, int reg, int rm) {
    b1(a, (uint8_t)(0xC0 | ((reg & 7) << 3) | (rm & 7)));
}

/* ModRM：寄存器 ← [rbp + disp] */
static void modrm_mem(Asm* a, int reg, int base, int32_t disp) {
    int rm  = base & 7;
    int mod;
    if (disp == 0 && rm != (RBP & 7)) mod = 0;
    else if (disp >= -128 && disp <= 127) mod = 1;
    else mod = 2;

    b1(a, (uint8_t)((mod << 6) | ((reg & 7) << 3) | rm));
    if (mod == 1) b1(a, (uint8_t)(int8_t)disp);
    else if (mod == 2) b4(a, (uint32_t)disp);
}

static void add_fix(Asm* a, FixTarget t, int relative, int32_t idx) {
    GROW(a->fixes, a->nfixes, a->capfixes, 1);
    a->fixes[a->nfixes].off      = a->len;
    a->fixes[a->nfixes].target   = (uint8_t)t;
    a->fixes[a->nfixes].relative = (uint8_t)relative;
    a->fixes[a->nfixes].idx      = idx;
    a->nfixes++;
    b4(a, 0);
}

/* ---------------------------------------------------------------- 标签 */
int32_t asm_label(Asm* a) {
    GROW(a->labels, a->nlabels, a->caplabels, 1);
    a->labels[a->nlabels] = -1;
    return a->nlabels++;
}

void asm_bind(Asm* a, int32_t lbl) {
    if (lbl < 0 || lbl >= a->nlabels) return;
    a->labels[lbl] = a->len;
}

/* ---------------------------------------------------------------- 栈 */
void asm_push(Asm* a, int reg) {
    if (reg >= 8) rex(a, 0, 0, 0, 1);
    b1(a, (uint8_t)(0x50 + (reg & 7)));
}

void asm_pop(Asm* a, int reg) {
    if (reg >= 8) rex(a, 0, 0, 0, 1);
    b1(a, (uint8_t)(0x58 + (reg & 7)));
}

/* ---------------------------------------------------------------- 传送 */
void asm_mov_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x89);
    modrm_rr(a, src, dst);
}

void asm_mov_ri(Asm* a, int reg, int64_t imm) {
    if (a->is64) {
        rex(a, 1, 0, 0, reg >= 8);
        b1(a, (uint8_t)(0xB8 + (reg & 7)));
        b8(a, (uint64_t)imm);
    } else {
        rex(a, 0, 0, 0, reg >= 8);
        b1(a, (uint8_t)(0xB8 + (reg & 7)));
        b4(a, (uint32_t)imm);
    }
}

/* mov reg, [rbp+disp] */
void asm_mov_r_local(Asm* a, int reg, int32_t disp) {
    rex(a, a->is64, reg >= 8, 0, 0);
    b1(a, 0x8B);
    modrm_mem(a, reg, RBP, disp);
}

/* mov [rbp+disp], reg */
void asm_mov_local_r(Asm* a, int32_t disp, int reg) {
    rex(a, a->is64, reg >= 8, 0, 0);
    b1(a, 0x89);
    modrm_mem(a, reg, RBP, disp);
}

/* ---------------------------------------------------------------- 全局与常量 */
void asm_mov_r_global(Asm* a, int reg, int gid) {
    if (a->is64) {
        rex(a, 1, reg >= 8, 0, 0);
        b1(a, 0x8B);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));       /* mod=00, rm=101 → RIP+disp32 */
        add_fix(a, FIX_GVAR, 1, gid);
    } else {
        rex(a, 0, reg >= 8, 0, 0);
        b1(a, 0x8B);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_GVAR, 0, gid);
    }
}

void asm_mov_global_r(Asm* a, int gid, int reg) {
    if (a->is64) {
        rex(a, 1, reg >= 8, 0, 0);
        b1(a, 0x89);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_GVAR, 1, gid);
    } else {
        rex(a, 0, reg >= 8, 0, 0);
        b1(a, 0x89);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_GVAR, 0, gid);
    }
}

void asm_lea_str(Asm* a, int reg, int32_t sid) {
    if (a->is64) {
        rex(a, 1, reg >= 8, 0, 0);
        b1(a, 0x8D);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_STR, 1, sid);
    } else {
        rex(a, 0, reg >= 8, 0, 0);
        b1(a, 0x8D);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_STR, 0, sid);
    }
}

void asm_lea_global(Asm* a, int reg, int32_t gid) {
    if (a->is64) {
        rex(a, 1, reg >= 8, 0, 0);
        b1(a, 0x8D);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_GVAR, 1, gid);
    } else {
        rex(a, 0, reg >= 8, 0, 0);
        b1(a, 0x8D);
        b1(a, (uint8_t)(0x05 | ((reg & 7) << 3)));
        add_fix(a, FIX_GVAR, 0, gid);
    }
}

void asm_lea_local(Asm* a, int reg, int32_t disp) {
    rex(a, a->is64, reg >= 8, 0, 0);
    b1(a, 0x8D);
    modrm_mem(a, reg, RBP, disp);
}

/* ---------------------------------------------------------------- 整数运算 */
void asm_add_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x01);
    modrm_rr(a, src, dst);
}

void asm_sub_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x29);
    modrm_rr(a, src, dst);
}

void asm_imul_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, dst >= 8, 0, src >= 8);
    b1(a, 0x0F);
    b1(a, 0xAF);
    modrm_rr(a, dst, src);
}

void asm_and_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x21);
    modrm_rr(a, src, dst);
}

void asm_or_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x09);
    modrm_rr(a, src, dst);
}

void asm_xor_rr(Asm* a, int dst, int src) {
    rex(a, a->is64, src >= 8, 0, dst >= 8);
    b1(a, 0x31);
    modrm_rr(a, src, dst);
}

void asm_cmp_rr(Asm* a, int x, int y) {
    rex(a, a->is64, y >= 8, 0, x >= 8);
    b1(a, 0x39);
    modrm_rr(a, y, x);
}

void asm_test_rr(Asm* a, int x, int y) {
    rex(a, a->is64, y >= 8, 0, x >= 8);
    b1(a, 0x85);
    modrm_rr(a, y, x);
}

static void alu_imm(Asm* a, int subop, int reg, int32_t imm) {
    /* 83 /subop ib  —— imm8 符号扩展
       81 /subop id  —— imm32 */
    int use8 = (imm >= -128 && imm <= 127);
    rex(a, a->is64, 0, 0, reg >= 8);
    if (use8) {
        b1(a, 0x83);
        modrm_rr(a, subop, reg);
        b1(a, (uint8_t)(int8_t)imm);
    } else {
        b1(a, 0x81);
        modrm_rr(a, subop, reg);
        b4(a, (uint32_t)imm);
    }
}

void asm_add_imm(Asm* a, int reg, int32_t imm) { if (imm) alu_imm(a, 0, reg, imm); }
void asm_or_rr_imm_stub(Asm* a, int reg, int32_t imm);
void asm_sub_imm(Asm* a, int reg, int32_t imm) { if (imm) alu_imm(a, 5, reg, imm); }
void asm_cmp_imm(Asm* a, int reg, int32_t imm) { alu_imm(a, 7, reg, imm); }

void asm_neg(Asm* a, int reg) {
    rex(a, a->is64, 0, 0, reg >= 8);
    b1(a, 0xF7);
    modrm_rr(a, 3, reg);
}

void asm_not(Asm* a, int reg) {
    rex(a, a->is64, 0, 0, reg >= 8);
    b1(a, 0xF7);
    modrm_rr(a, 2, reg);
}

void asm_cqo(Asm* a) {
    if (a->is64) { b1(a, 0x48); b1(a, 0x99); }
    else         { b1(a, 0x99); }
}

void asm_idiv(Asm* a, int reg) {
    rex(a, a->is64, 0, 0, reg >= 8);
    b1(a, 0xF7);
    modrm_rr(a, 7, reg);
}

void asm_shl_imm(Asm* a, int reg, int imm) {
    rex(a, a->is64, 0, 0, reg >= 8);
    b1(a, 0xC1);
    modrm_rr(a, 4, reg);
    b1(a, (uint8_t)imm);
}

void asm_sar_imm(Asm* a, int reg, int imm) {
    rex(a, a->is64, 0, 0, reg >= 8);
    b1(a, 0xC1);
    modrm_rr(a, 7, reg);
    b1(a, (uint8_t)imm);
}

/* ---------------------------------------------------------------- 布尔与跳转 */
void asm_setcc(Asm* a, int cc, int reg) {
    if (reg >= 8) rex(a, 0, 0, 0, 1);
    b1(a, 0x0F);
    b1(a, (uint8_t)(0x90 + (cc & 0xF)));
    modrm_rr(a, 0, reg);
}

void asm_movzx8(Asm* a, int reg) {
    /* movzx reg32/64, reg8 */
    if (a->is64) rex(a, 1, reg >= 8, 0, reg >= 8);
    else         rex(a, 0, reg >= 8, 0, reg >= 8);
    b1(a, 0x0F);
    b1(a, 0xB6);
    modrm_rr(a, reg, reg);
}

void asm_jmp(Asm* a, int32_t lbl) {
    b1(a, 0xE9);
    add_fix(a, FIX_LABEL, 1, lbl);
}

void asm_jcc(Asm* a, int cc, int32_t lbl) {
    b1(a, 0x0F);
    b1(a, (uint8_t)(0x80 + (cc & 0xF)));
    add_fix(a, FIX_LABEL, 1, lbl);
}

void asm_call_label(Asm* a, int32_t lbl) {
    b1(a, 0xE8);
    add_fix(a, FIX_LABEL, 1, lbl);
}

void asm_call_import(Asm* a, int32_t slot) {
    b1(a, 0xFF);
    b1(a, 0x15);      /* call [rip+disp32] / call [disp32] */
    add_fix(a, FIX_IAT, a->is64 ? 1 : 0, slot);
}

void asm_call_reg(Asm* a, int reg) {
    if (reg >= 8) rex(a, 0, 0, 0, 1);
    b1(a, 0xFF);
    modrm_rr(a, 2, reg);
}

void asm_ret(Asm* a) { b1(a, 0xC3); }

void asm_nop(Asm* a) { b1(a, 0x90); }

/* ---------------------------------------------------------------- SSE2 */
static void sse_prefix(Asm* a, uint8_t p) {
    if (p) b1(a, p);
    b1(a, 0x0F);
}

void asm_movq_rx(Asm* a, int xmm, int reg) {      /* movq xmm, reg */
    b1(a, 0x66);
    if (a->is64) rex(a, 1, xmm >= 8, 0, reg >= 8);
    else         rex(a, 0, xmm >= 8, 0, reg >= 8);
    sse_prefix(a, 0);
    b1(a, 0x6E);
    modrm_rr(a, xmm, reg);
}

void asm_movq_xr(Asm* a, int reg, int xmm) {      /* movq reg, xmm */
    b1(a, 0x66);
    if (a->is64) rex(a, 1, xmm >= 8, 0, reg >= 8);
    else         rex(a, 0, xmm >= 8, 0, reg >= 8);
    sse_prefix(a, 0);
    b1(a, 0x7E);
    modrm_rr(a, xmm, reg);
}

void asm_movsd_rr(Asm* a, int dst, int src) {     /* movsd xmm, xmm */
    b1(a, 0xF2);
    rex(a, 0, dst >= 8, 0, src >= 8);
    sse_prefix(a, 0);
    b1(a, 0x10);
    modrm_rr(a, dst, src);
}

void asm_movsd_x_local(Asm* a, int xmm, int32_t disp) {    b1(a, 0xF2);
    rex(a, 0, xmm >= 8, 0, 0);
    sse_prefix(a, 0);
    b1(a, 0x10);
    modrm_mem(a, xmm, RBP, disp);
}

void asm_movsd_local_x(Asm* a, int32_t disp, int xmm) {
    b1(a, 0xF2);
    rex(a, 0, xmm >= 8, 0, 0);
    sse_prefix(a, 0);
    b1(a, 0x11);
    modrm_mem(a, xmm, RBP, disp);
}

static void sse_arith(Asm* a, uint8_t op, int dst, int src) {
    b1(a, 0xF2);
    rex(a, 0, dst >= 8, 0, src >= 8);
    sse_prefix(a, 0);
    b1(a, op);
    modrm_rr(a, dst, src);
}

void asm_addsd(Asm* a, int dst, int src) { sse_arith(a, 0x58, dst, src); }
void asm_subsd(Asm* a, int dst, int src) { sse_arith(a, 0x5C, dst, src); }
void asm_mulsd(Asm* a, int dst, int src) { sse_arith(a, 0x59, dst, src); }
void asm_divsd(Asm* a, int dst, int src) { sse_arith(a, 0x5E, dst, src); }
void asm_sqrtsd(Asm* a, int dst, int src) { sse_arith(a, 0x51, dst, src); }

void asm_ucomisd(Asm* a, int x, int y) {
    b1(a, 0x66);
    rex(a, 0, x >= 8, 0, y >= 8);
    sse_prefix(a, 0);
    b1(a, 0x2E);
    modrm_rr(a, x, y);
}

void asm_cvtsi2sd(Asm* a, int xmm, int reg) {
    b1(a, 0xF2);
    if (a->is64) rex(a, 1, xmm >= 8, 0, reg >= 8);
    else         rex(a, 0, xmm >= 8, 0, reg >= 8);
    sse_prefix(a, 0);
    b1(a, 0x2A);
    modrm_rr(a, xmm, reg);
}

void asm_cvttsd2si(Asm* a, int reg, int xmm) {
    b1(a, 0xF2);
    if (a->is64) rex(a, 1, reg >= 8, 0, xmm >= 8);
    else         rex(a, 0, reg >= 8, 0, xmm >= 8);
    sse_prefix(a, 0);
    b1(a, 0x2C);
    modrm_rr(a, reg, xmm);
}

void asm_xorpd(Asm* a, int dst, int src) {
    b1(a, 0x66);
    rex(a, 0, dst >= 8, 0, src >= 8);
    sse_prefix(a, 0);
    b1(a, 0x57);
    modrm_rr(a, dst, src);
}

void asm_subsd_self(Asm* a, int xmm) {
    asm_xorpd(a, xmm, xmm);
}
