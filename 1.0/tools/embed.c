/* ============================================================================
 *  embed —— 把运行时头文件转成 C 字符串常量
 *  用法: embed <输入文件> <输出.c>
 * ==========================================================================*/
#include <stdio.h>

int main(int argc, char** argv) {
    if (argc != 3) {
        fprintf(stderr, "用法: embed <输入文件> <输出.c>\n");
        return 1;
    }
    FILE* in = fopen(argv[1], "rb");
    if (!in) { fprintf(stderr, "embed: 无法打开输入文件 '%s'\n", argv[1]); return 1; }
    FILE* out = fopen(argv[2], "wb");
    if (!out) {
        fprintf(stderr, "embed: 无法写入输出文件 '%s'\n", argv[2]);
        fclose(in);
        return 1;
    }

    fputs("/* 由 tools/embed 自动生成，请勿手工编辑 */\n", out);
    fputs("const char QIU_RUNTIME_SRC[] =\n\"", out);

    int c;
    int col = 0;
    while ((c = fgetc(in)) != EOF) {
        switch (c) {
            case '"':  fputs("\\\"", out); col += 2; break;
            case '\\': fputs("\\\\", out); col += 2; break;
            case '\n': fputs("\\n\"\n\"", out); col = 0; break;
            case '\r': break;
            case '\t': fputs("\\t", out); col += 2; break;
            default:
                fputc(c, out);
                col++;
        }
        if (col > 3500) {
            fputs("\"\n\"", out);
            col = 0;
        }
    }
    fputs("\";\n", out);

    fclose(in);
    fclose(out);
    printf("embed: %s -> %s\n", argv[1], argv[2]);
    return 0;
}
