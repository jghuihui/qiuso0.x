/* ============================================================================
 *  QIU++ 原生后端 —— PE32 / PE32+ 可执行文件写出器
 *
 *  自己拼装：DOS 头 → PE 签名 → COFF 头 → 可选头 → 节表 → 节数据
 *  并生成完整的导入表（IAT），把 msvcrt.dll 的函数接进来。
 *  不依赖任何链接器。
 * ==========================================================================*/
#ifndef QIU_PE_H
#define QIU_PE_H

#include <stdint.h>
#include <stdbool.h>
#include "asm.h"

#define PE_MAX_IMPORTS 64

typedef struct {
    int32_t virtual_size;
    int32_t virtual_addr;
    int32_t raw_size;
    int32_t raw_ptr;
    uint32_t characteristics;
    uint8_t* data;
    int32_t len;
    char     name[8];
} PeSection;

typedef struct {
    int      is64;

    uint8_t* text;   int32_t text_len;
    uint8_t* rdata;  int32_t rdata_len;
    uint8_t* data;   int32_t data_len;

    const int32_t* str_offs;   int nstr;
    const int32_t* gvar_offs;  int ngvar;

    const char* const* imports;   /* msvcrt 函数名 */
    int      nimports;

    int32_t  entry_off;           /* 入口点在 .text 内的偏移 */
} PeInput;

/* 返回：0 成功，非 0 失败 */
int pe_write_exe(const char* path, PeInput* in, Asm* code);

#endif
