/* ============================================================================
 *  QIU++ 原生后端 —— PE32 / PE32+ 可执行文件写出器
 * ==========================================================================*/
#include "pe.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FILE_ALIGN  0x200
#define SECT_ALIGN  0x1000
#define TEXT_RVA    0x1000

static int32_t align_up(int32_t v, int32_t a) { return ((v + a - 1) / a) * a; }

static void p16(uint8_t* p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xff);
    p[1] = (uint8_t)((v >> 8) & 0xff);
}
static void p32(uint8_t* p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xff);
    p[1] = (uint8_t)((v >> 8) & 0xff);
    p[2] = (uint8_t)((v >> 16) & 0xff);
    p[3] = (uint8_t)((v >> 24) & 0xff);
}
static void p64(uint8_t* p, uint64_t v) {
    p32(p, (uint32_t)(v & 0xffffffffu));
    p32(p + 4, (uint32_t)(v >> 32));
}

/* ------------------------------------------------------------------ 导入表 */
typedef struct {
    int32_t idata_rva;
    int32_t ilt_off;
    int32_t iat_off;
    int32_t hint_off[PE_MAX_IMPORTS];
    int32_t name_rva;
    int32_t total;
} ImportLayout;

static void build_imports(PeInput* in, int32_t idata_rva, ImportLayout* il,
                          uint8_t** out, int32_t* out_len) {
    int      n    = in->nimports;
    int      ptr  = in->is64 ? 8 : 4;
    int32_t  size = 40 + (n + 1) * ptr * 2;   /* 描述符(含结束项) + ILT + IAT */

    memset(il, 0, sizeof(*il));
    il->idata_rva = idata_rva;

    /* hint/name 表：每个 2 字节 hint + 名字 + 0 */
    int32_t off = size;
    for (int i = 0; i < n; i++) {
        il->hint_off[i] = off;
        off += 2 + (int32_t)strlen(in->imports[i]) + 1;
        if (off & 1) off++;                    /* 保持 2 字节对齐 */
    }
    int32_t dllname_off = off;
    off += (int32_t)strlen("msvcrt.dll") + 1;
    int32_t total = align_up(off, 4);

    uint8_t* buf = (uint8_t*)calloc(1, (size_t)total);
    if (!buf) { *out = NULL; *out_len = 0; return; }

    /* --- 导入描述符 --- */
    int32_t ilt_off = 40;
    int32_t iat_off = ilt_off + (n + 1) * ptr;

    uint8_t* d = buf;
    p32(d + 0,  (uint32_t)(idata_rva + ilt_off));   /* OriginalFirstThunk */
    p32(d + 4,  0);                                 /* TimeDateStamp */
    p32(d + 8,  0);                                 /* ForwarderChain */
    p32(d + 12, (uint32_t)(idata_rva + dllname_off));/* Name */
    p32(d + 16, (uint32_t)(idata_rva + iat_off));   /* FirstThunk */

    /* --- ILT / IAT --- */
    for (int i = 0; i < n; i++) {
        uint64_t hint_va = (uint64_t)(uint32_t)(idata_rva + il->hint_off[i]);
        if (in->is64) {
            p64(buf + ilt_off + i * 8, hint_va);
            p64(buf + iat_off + i * 8, hint_va);
        } else {
            p32(buf + ilt_off + i * 4, (uint32_t)hint_va);
            p32(buf + iat_off + i * 4, (uint32_t)hint_va);
        }
    }

    /* --- Hint/Name --- */
    for (int i = 0; i < n; i++) {
        uint8_t* h = buf + il->hint_off[i];
        p16(h, 0);
        memcpy(h + 2, in->imports[i], strlen(in->imports[i]) + 1);
    }

    /* --- DLL 名 --- */
    memcpy(buf + dllname_off, "msvcrt.dll", 11);

    il->ilt_off = ilt_off;
    il->iat_off = iat_off;
    il->name_rva = idata_rva + dllname_off;
    il->total = total;

    *out = buf;
    *out_len = total;
}

/* ------------------------------------------------------------------ 主入口 */
int pe_write_exe(const char* path, PeInput* in, Asm* code) {
    const int is64      = in->is64;
    const int opt_size  = is64 ? 240 : 224;
    const int ptr_size  = is64 ? 8 : 4;
    const uint64_t image_base = is64 ? 0x140000000ULL : 0x400000ULL;

    /* --- 1. 计算各节 RVA --- */
    int32_t text_rva  = TEXT_RVA;
    int32_t text_vsz  = align_up(in->text_len ? in->text_len : 1, SECT_ALIGN);
    int32_t rdata_rva = text_rva + text_vsz;
    int32_t rdata_vsz = align_up(in->rdata_len ? in->rdata_len : 1, SECT_ALIGN);
    int32_t data_rva  = rdata_rva + rdata_vsz;
    int32_t data_vsz  = align_up(in->data_len ? in->data_len : 1, SECT_ALIGN);
    int32_t idata_rva = data_rva + data_vsz;

    /* --- 2. 构造导入表 --- */
    ImportLayout il;
    uint8_t* idata = NULL;
    int32_t  idata_len = 0;
    build_imports(in, idata_rva, &il, &idata, &idata_len);
    if (!idata) return 1;
    int32_t idata_vsz = align_up(idata_len, SECT_ALIGN);

    /* --- 3. 回填所有重定位 --- */
    for (int32_t i = 0; i < code->nfixes; i++) {
        Fixup* f = &code->fixes[i];
        int64_t target = 0;

        switch (f->target) {
            case FIX_LABEL: {
                if (f->idx < 0 || f->idx >= code->nlabels) { free(idata); return 2; }
                int32_t lp = code->labels[f->idx];
                if (lp < 0) { free(idata); return 3; }
                target = text_rva + lp;
                break;
            }
            case FIX_STR:
                if (!in->str_offs || f->idx < 0 || f->idx >= in->nstr) { free(idata); return 4; }
                target = rdata_rva + in->str_offs[f->idx];
                break;
            case FIX_GVAR:
                if (!in->gvar_offs || f->idx < 0 || f->idx >= in->ngvar) { free(idata); return 5; }
                target = data_rva + in->gvar_offs[f->idx];
                break;
            case FIX_IAT:
                if (f->idx < 0 || f->idx >= in->nimports) { free(idata); return 6; }
                target = idata_rva + il.iat_off + (int64_t)f->idx * ptr_size;
                break;
            case FIX_FUNC:
                target = text_rva;   /* 未使用 */
                break;
            default:
                free(idata);
                return 7;
        }

        int32_t val;
        if (f->relative) {
            int64_t next = (int64_t)text_rva + f->off + 4;
            int64_t d    = target - next;
            if (d > 0x7fffffffLL || d < -0x80000000LL) { free(idata); return 8; }
            val = (int32_t)d;
        } else {
            int64_t a = target + (int64_t)image_base;
            if (is64) { free(idata); return 9; }      /* x64 不用绝对地址 */
            if (a > 0xffffffffLL) { free(idata); return 10; }
            val = (int32_t)(uint32_t)a;
        }

        if (f->off < 0 || f->off + 4 > code->len) { free(idata); return 11; }
        code->code[f->off + 0] = (uint8_t)(val & 0xff);
        code->code[f->off + 1] = (uint8_t)((val >> 8) & 0xff);
        code->code[f->off + 2] = (uint8_t)((val >> 16) & 0xff);
        code->code[f->off + 3] = (uint8_t)((val >> 24) & 0xff);
    }

    /* --- 4. 节表 --- */
    PeSection secs[4];
    memset(secs, 0, sizeof(secs));

    int32_t raw = 0;

    #define SET_SEC(IDX, NM, RVA, BUF, LN)                                     \
        do {                                                                   \
            memset(secs[IDX].name, 0, 8);                                      \
            strncpy(secs[IDX].name, NM, 7);                                    \
            secs[IDX].virtual_addr   = (RVA);                                  \
            secs[IDX].virtual_size   = (LN) ? (LN) : 1;                        \
            secs[IDX].raw_size       = align_up((LN) ? (LN) : 0, FILE_ALIGN);  \
            secs[IDX].raw_ptr        = raw;                                    \
            secs[IDX].data           = (BUF);                                  \
            secs[IDX].len            = (LN);                                   \
            raw += secs[IDX].raw_size;                                         \
        } while (0)

    SET_SEC(0, ".text",  text_rva,  in->text,  in->text_len);
    SET_SEC(1, ".rdata", rdata_rva, in->rdata, in->rdata_len);
    SET_SEC(2, ".data",  data_rva,  in->data,  in->data_len);
    SET_SEC(3, ".idata", idata_rva, idata,     idata_len);

    #undef SET_SEC

    secs[0].characteristics = 0x60000020;   /* CODE | EXECUTE | READ */
    secs[1].characteristics = 0x40000040;   /* INITIALIZED_DATA | READ */
    secs[2].characteristics = 0xC0000040;   /* INITIALIZED_DATA | READ | WRITE */
    secs[3].characteristics = 0xC0000040;

    int32_t size_of_image = idata_rva + idata_vsz;
    int32_t headers_size  = 0x40 + 4 + 20 + opt_size + 4 * 40;
    int32_t size_of_headers = align_up(headers_size, FILE_ALIGN);

    /* 修正 raw_ptr：第一个节从 headers 之后开始 */
    int32_t cursor = size_of_headers;
    for (int i = 0; i < 4; i++) {
        secs[i].raw_ptr = cursor;
        cursor += secs[i].raw_size;
    }

    /* --- 5. 头部 --- */
    uint8_t* hdr = (uint8_t*)calloc(1, (size_t)size_of_headers);
    if (!hdr) { free(idata); return 12; }

    /* DOS 头 */
    hdr[0] = 'M'; hdr[1] = 'Z';
    p32(hdr + 0x3C, 0x40);

    /* PE 签名 */
    memcpy(hdr + 0x40, "PE\0\0", 4);

    uint8_t* coff = hdr + 0x44;
    p16(coff + 0,  is64 ? 0x8664 : 0x014C);   /* Machine */
    p16(coff + 2,  4);                        /* NumberOfSections */
    p32(coff + 4,  0);                        /* TimeDateStamp */
    p32(coff + 8,  0);                        /* PointerToSymbolTable */
    p32(coff + 12, 0);                        /* NumberOfSymbols */
    p16(coff + 16, (uint32_t)opt_size);       /* SizeOfOptionalHeader */
    p16(coff + 18, is64 ? 0x0022 : 0x0102);   /* Characteristics */

    uint8_t* opt = hdr + 0x58;
    if (is64) {
        p16(opt + 0, 0x20B);                  /* PE32+ */
        opt[2] = 1;                           /* MajorLinkerVersion */
        p32(opt + 4,  (uint32_t)text_vsz);    /* SizeOfCode */
        p32(opt + 8,  (uint32_t)(rdata_vsz + data_vsz + idata_vsz));
        p32(opt + 12, 0);
        p32(opt + 16, (uint32_t)(text_rva + in->entry_off));  /* AddressOfEntryPoint */
        p32(opt + 20, TEXT_RVA);              /* BaseOfCode */
        p64(opt + 24, image_base);
        p32(opt + 32, SECT_ALIGN);
        p32(opt + 36, FILE_ALIGN);
        p16(opt + 40, 6); p16(opt + 42, 0);   /* OS 版本 */
        p16(opt + 44, 0); p16(opt + 46, 0);
        p16(opt + 48, 6); p16(opt + 50, 0);   /* Subsystem 版本 */
        p32(opt + 52, 0);
        p32(opt + 56, (uint32_t)size_of_image);
        p32(opt + 60, (uint32_t)size_of_headers);
        p32(opt + 64, 0);
        p16(opt + 68, 3);                     /* CONSOLE */
        p16(opt + 70, 0);
        p64(opt + 72, 0x800000);              /* 栈保留 8MB */
        p64(opt + 80, 0x4000);
        p64(opt + 88, 0x100000);
        p64(opt + 96, 0x4000);
        p32(opt + 104, 0);
        p32(opt + 108, 16);
        /* 导入表目录项 */
        p32(opt + 112 + 8,  (uint32_t)idata_rva);
        p32(opt + 112 + 12, (uint32_t)(20 + (in->nimports + 1) * 16));
    } else {
        p16(opt + 0, 0x10B);                  /* PE32 */
        opt[2] = 1;
        p32(opt + 4,  (uint32_t)text_vsz);
        p32(opt + 8,  (uint32_t)(rdata_vsz + data_vsz + idata_vsz));
        p32(opt + 12, 0);
        p32(opt + 16, (uint32_t)(text_rva + in->entry_off));
        p32(opt + 20, TEXT_RVA);
        p32(opt + 24, rdata_rva);             /* BaseOfData */
        p32(opt + 28, (uint32_t)image_base);
        p32(opt + 32, SECT_ALIGN);
        p32(opt + 36, FILE_ALIGN);
        p16(opt + 40, 6); p16(opt + 42, 0);
        p16(opt + 44, 0); p16(opt + 46, 0);
        p16(opt + 48, 6); p16(opt + 50, 0);
        p32(opt + 52, 0);
        p32(opt + 56, (uint32_t)size_of_image);
        p32(opt + 60, (uint32_t)size_of_headers);
        p32(opt + 64, 0);
        p16(opt + 68, 3);
        p16(opt + 70, 0);
        p32(opt + 72, 0x800000);
        p32(opt + 76, 0x4000);
        p32(opt + 80, 0x100000);
        p32(opt + 84, 0x4000);
        p32(opt + 88, 0);
        p32(opt + 92, 16);
        p32(opt + 96 + 8,  (uint32_t)idata_rva);
        p32(opt + 96 + 12, (uint32_t)(20 + (in->nimports + 1) * 8));
    }

    /* --- 6. 节表 --- */
    uint8_t* sh = hdr + 0x58 + opt_size;
    for (int i = 0; i < 4; i++) {
        uint8_t* s = sh + i * 40;
        memcpy(s, secs[i].name, 8);
        p32(s + 8,  (uint32_t)secs[i].virtual_size);
        p32(s + 12, (uint32_t)secs[i].virtual_addr);
        p32(s + 16, (uint32_t)secs[i].raw_size);
        p32(s + 20, (uint32_t)secs[i].raw_ptr);
        p32(s + 24, 0);
        p32(s + 28, 0);
        p16(s + 32, 0);
        p16(s + 34, 0);
        p32(s + 36, secs[i].characteristics);
    }

    /* --- 7. 写入文件 --- */
    FILE* f = fopen(path, "wb");
    if (!f) { free(hdr); free(idata); return 13; }

    fwrite(hdr, 1, (size_t)size_of_headers, f);

    uint8_t zero[FILE_ALIGN];
    memset(zero, 0, sizeof(zero));

    for (int i = 0; i < 4; i++) {
        if (secs[i].len > 0) fwrite(secs[i].data, 1, (size_t)secs[i].len, f);
        int32_t pad = secs[i].raw_size - secs[i].len;
        while (pad > 0) {
            int32_t chunk = pad > FILE_ALIGN ? FILE_ALIGN : pad;
            fwrite(zero, 1, (size_t)chunk, f);
            pad -= chunk;
        }
    }

    fclose(f);
    free(hdr);
    free(idata);
    return 0;
}
