/* 简易屏幕截图工具：保存为 24 位 BMP（用于验证 GUI 效果） */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

#pragma pack(push, 1)
typedef struct {
    WORD  bfType;
    DWORD bfSize;
    WORD  bfReserved1;
    WORD  bfReserved2;
    DWORD bfOffBits;
} BMPFH;

#pragma pack(pop)

int main(int argc, char** argv) {
    const char* out = argc > 1 ? argv[1] : "shot.bmp";
    int w = GetSystemMetrics(SM_CXSCREEN);
    int h = GetSystemMetrics(SM_CYSCREEN);

    HDC sdc = GetDC(NULL);
    HDC mdc = CreateCompatibleDC(sdc);
    HBITMAP bmp = CreateCompatibleBitmap(sdc, w, h);
    HGDIOBJ old = SelectObject(mdc, bmp);
    BitBlt(mdc, 0, 0, w, h, sdc, 0, 0, SRCCOPY);
    SelectObject(mdc, old);

    int row = ((w * 3 + 3) / 4) * 4;
    int size = row * h;
    BYTE* pix = (BYTE*)calloc(1, (size_t)size);

    BMPIH ih;
    memset(&ih, 0, sizeof ih);
    ih.biSize = sizeof ih;
    ih.biWidth = w;
    ih.biHeight = -h;
    ih.biPlanes = 1;
    ih.biBitCount = 24;
    ih.biCompression = BI_RGB;
    ih.biSizeImage = (DWORD)size;

    BITMAPINFO bi;
    memset(&bi, 0, sizeof bi);
    bi.bmiHeader = ih;
    GetDIBits(mdc, bmp, 0, (UINT)h, pix, &bi, DIB_RGB_COLORS);

    BMPFH fh;
    memset(&fh, 0, sizeof fh);
    fh.bfType = 0x4D42;
    fh.bfOffBits = (DWORD)(sizeof fh + sizeof ih);
    fh.bfSize = fh.bfOffBits + (DWORD)size;

    FILE* f = fopen(out, "wb");
    if (!f) { fprintf(stderr, "无法写入 %s\n", out); return 1; }
    fwrite(&fh, sizeof fh, 1, f);
    fwrite(&ih, sizeof ih, 1, f);
    fwrite(pix, 1, (size_t)size, f);
    fclose(f);

    printf("saved %s (%dx%d)\n", out, w, h);
    return 0;
}
