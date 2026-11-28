/* ============================================================================
 *  QIU++ IDE —— 本地服务 (qiuide)
 *
 *  一个零依赖的小型 HTTP 服务：
 *    GET  /                     → IDE 页面 (ide/index.html)
 *    GET  /api/tree             → 工作区 .qiu 文件列表 (JSON)
 *    GET  /api/file?name=xxx    → 读取文件内容
 *    POST /api/save             → 保存文件（原始 body + X-File-Name 头）
 *    POST /api/run?arch=&backend= → 编译并运行，返回输出
 *    POST /api/build?arch=      → 编译为 exe，返回输出
 *
 *  编译/运行通过 CreateProcess 完成，输出重定向到临时文件后回传，
 *  不使用 cmd.exe，避免 shell 转义问题。
 * ==========================================================================*/
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <shellapi.h>
#include <ws2tcpip.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <stdbool.h>

#define DEFAULT_PORT   8765
#define REQ_MAX        (1 << 20)      /* 1 MB 请求体上限 */
#define HDR_MAX        16384

static char  g_root[MAX_PATH];        /* 工作区根目录 */
static char  g_qiuc[MAX_PATH];        /* qiuc.exe 完整路径 */
static char  g_ide[MAX_PATH];         /* index.html 路径 */
static char  g_tmp[MAX_PATH];         /* 临时目录 */
static int   g_port = DEFAULT_PORT;

/* ------------------------------------------------------------------ 小工具 */
static void path_join(char* out, size_t n, const char* a, const char* b) {
    snprintf(out, n, "%s\\%s", a, b);
}

static bool file_exists(const char* p) {
    DWORD a = GetFileAttributesA(p);
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static char* read_file(const char* path, long* out_len) {
    FILE* f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long len = ftell(f);
    if (len < 0) { fclose(f); return NULL; }
    rewind(f);
    char* buf = (char*)malloc((size_t)len + 1);
    if (!buf) { fclose(f); return NULL; }
    size_t got = fread(buf, 1, (size_t)len, f);
    fclose(f);
    buf[got] = '\0';
    if (out_len) *out_len = (long)got;
    return buf;
}

static bool write_file(const char* path, const char* data, long len) {
    FILE* f = fopen(path, "wb");
    if (!f) return false;
    if (len > 0) fwrite(data, 1, (size_t)len, f);
    fclose(f);
    return true;
}

/* URL 解码（%XX 与 +） */
static void url_decode(char* s) {
    char* d = s;
    for (; *s; s++) {
        if (*s == '+') { *d++ = ' '; }
        else if (*s == '%' && isxdigit((unsigned char)s[1]) && isxdigit((unsigned char)s[2])) {
            char hex[3] = { s[1], s[2], 0 };
            *d++ = (char)strtol(hex, NULL, 16);
            s += 2;
        } else *d++ = *s;
    }
    *d = '\0';
}

/* 取查询参数 ?k=v */
static bool query_param(const char* query, const char* key, char* out, size_t n) {
    char pat[64];
    snprintf(pat, sizeof pat, "%s=", key);
    const char* p = query;
    size_t kl = strlen(pat);
    while (p && *p) {
        if (strncmp(p, pat, kl) == 0) {
            const char* v = p + kl;
            size_t i = 0;
            while (v[i] && v[i] != '&' && i < n - 1) { out[i] = v[i]; i++; }
            out[i] = '\0';
            url_decode(out);
            return true;
        }
        p = strchr(p, '&');
        if (p) p++;
    }
    return false;
}

/* JSON 字符串转义 */
static void json_escape(const char* s, char* out, size_t n) {
    size_t k = 0;
    for (; *s && k + 7 < n; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') { out[k++] = '\\'; out[k++] = (char)c; }
        else if (c == '\n') { out[k++] = '\\'; out[k++] = 'n'; }
        else if (c == '\r') { out[k++] = '\\'; out[k++] = 'r'; }
        else if (c == '\t') { out[k++] = '\\'; out[k++] = 't'; }
        else if (c < 0x20) { k += (size_t)snprintf(out + k, n - k, "\\u%04x", c); }
        else out[k++] = (char)c;
    }
    out[k] = '\0';
}

/* ------------------------------------------------------------------ HTTP */
typedef struct {
    char method[8];
    char path[1024];
    char query[1024];
    char file_name[512];
    long content_length;
    char* body;
} Request;

static int send_all(SOCKET s, const char* buf, int len) {
    int sent = 0;
    while (sent < len) {
        int n = send(s, buf + sent, len - sent, 0);
        if (n <= 0) return -1;
        sent += n;
    }
    return sent;
}

static void send_response(SOCKET s, int status, const char* ctype,
                          const char* extra_headers, const char* body, long len) {
    const char* reason = status == 200 ? "OK" :
                         status == 400 ? "Bad Request" :
                         status == 404 ? "Not Found" : "Error";
    char hdr[2048];
    int n = snprintf(hdr, sizeof hdr,
        "HTTP/1.1 %d %s\r\n"
        "Content-Type: %s\r\n"
        "Content-Length: %ld\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n"
        "%s"
        "\r\n",
        status, reason, ctype, len, extra_headers ? extra_headers : "");
    if (send_all(s, hdr, n) < 0) return;
    if (len > 0) send_all(s, body, (int)len);
}

/* 读一行（到 \n），去掉 \r */
static int read_line(SOCKET s, char* buf, int cap, char* carry, int* carry_len) {
    int i = 0;
    while (i < cap - 1) {
        if (*carry_len > 0) {
            buf[i] = carry[0];
            memmove(carry, carry + 1, (size_t)(*carry_len - 1));
            (*carry_len)--;
        } else {
            int n = recv(s, &buf[i], 1, 0);
            if (n <= 0) break;
        }
        if (buf[i] == '\n') { buf[i] = '\0'; break; }
        i++;
    }
    buf[i] = '\0';
    int l = (int)strlen(buf);
    while (l > 0 && (buf[l - 1] == '\r' || buf[l - 1] == '\n')) buf[--l] = '\0';
    return l;
}

static void handle_client(SOCKET s) {
    char hdr[HDR_MAX];
    int  hlen = 0;

    /* 一次读入头部（直到 \r\n\r\n） */
    while (hlen < HDR_MAX - 1) {
        int n = recv(s, hdr + hlen, HDR_MAX - 1 - hlen, 0);
        if (n <= 0) return;
        hlen += n;
        hdr[hlen] = '\0';
        if (strstr(hdr, "\r\n\r\n")) break;
    }
    hdr[hlen] = '\0';

    char* body_start = strstr(hdr, "\r\n\r\n");
    if (!body_start) {
        send_response(s, 400, "text/plain", NULL, "bad request", 11);
        return;
    }
    body_start += 4;
    long already = hlen - (long)(body_start - hdr);

    Request rq;
    memset(&rq, 0, sizeof rq);

    /* 请求行 */
    char* line_end = strstr(hdr, "\r\n");
    if (!line_end) return;
    char reqline[1200];
    int rl = (int)(line_end - hdr);
    if (rl > (int)sizeof(reqline) - 1) rl = (int)sizeof(reqline) - 1;
    memcpy(reqline, hdr, (size_t)rl);
    reqline[rl] = '\0';

    char target[1100] = {0};
    sscanf(reqline, "%7s %1099s", rq.method, target);

    char* q = strchr(target, '?');
    if (q) {
        *q = '\0';
        snprintf(rq.query, sizeof rq.query, "%s", q + 1);
    }
    snprintf(rq.path, sizeof rq.path, "%s", target);

    /* 头部字段 */
    char* scan = line_end + 2;
    while (*scan && strncmp(scan, "\r\n", 2) != 0) {
        char* e = strstr(scan, "\r\n");
        if (!e) break;
        int ll = (int)(e - scan);
        char one[1024];
        if (ll > (int)sizeof(one) - 1) ll = (int)sizeof(one) - 1;
        memcpy(one, scan, (size_t)ll);
        one[ll] = '\0';

        char* colon = strchr(one, ':');
        if (colon) {
            *colon = '\0';
            char* v = colon + 1;
            while (*v == ' ') v++;
            if (_stricmp(one, "Content-Length") == 0) rq.content_length = atol(v);
            else if (_stricmp(one, "X-File-Name") == 0) {
                snprintf(rq.file_name, sizeof rq.file_name, "%s", v);
                url_decode(rq.file_name);
            }
        }
        scan = e + 2;
    }

    /* 读 body */
    if (rq.content_length > 0) {
        if (rq.content_length > REQ_MAX) {
            send_response(s, 400, "text/plain", NULL, "body too large", 14);
            return;
        }
        rq.body = (char*)malloc((size_t)rq.content_length + 1);
        if (!rq.body) return;
        long got = 0;
        if (already > 0) {
            got = already > rq.content_length ? rq.content_length : already;
            memcpy(rq.body, body_start, (size_t)got);
        }
        while (got < rq.content_length) {
            int n = recv(s, rq.body + got, (int)(rq.content_length - got), 0);
            if (n <= 0) break;
            got += n;
        }
        rq.body[got] = '\0';
        rq.content_length = got;
    }

    /* ---------------- 路由 ---------------- */
    char abs[MAX_PATH * 2];
    char extra[512] = "";

    if (strcmp(rq.path, "/") == 0 || strcmp(rq.path, "/index.html") == 0) {
        long len = 0;
        char* page = read_file(g_ide, &len);
        if (!page) {
            const char* msg = "QIU++ IDE: 找不到 ide/index.html";
            send_response(s, 404, "text/plain; charset=utf-8", NULL, msg, (long)strlen(msg));
            return;
        }
        send_response(s, 200, "text/html; charset=utf-8", NULL, page, len);
        free(page);
        return;
    }

    if (strcmp(rq.path, "/api/tree") == 0) {
        char json[8192];
        int k = 0;
        k += snprintf(json + k, sizeof(json) - (size_t)k, "{\"files\":[");
        bool first = true;

        /* 根目录下的 .qiu */
        WIN32_FIND_DATAA fd;
        char pat[MAX_PATH];
        path_join(pat, sizeof pat, g_root, "*.qiu");
        HANDLE h = FindFirstFileA(pat, &fd);
        if (h != INVALID_HANDLE_VALUE) {
            do {
                if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
                char esc[256];
                json_escape(fd.cFileName, esc, sizeof esc);
                k += snprintf(json + k, sizeof(json) - (size_t)k,
                              "%s\"%s\"", first ? "" : ",", esc);
                first = false;
            } while (FindNextFileA(h, &fd));
            FindClose(h);
        }
        /* examples 目录 */
        {
            char exdir[MAX_PATH];
            path_join(exdir, sizeof exdir, g_root, "examples");
            char pat2[MAX_PATH];
            path_join(pat2, sizeof pat2, exdir, "*.qiu");
            HANDLE h2 = FindFirstFileA(pat2, &fd);
            if (h2 != INVALID_HANDLE_VALUE) {
                do {
                    if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
                    char esc[256];
                    json_escape(fd.cFileName, esc, sizeof esc);
                    k += snprintf(json + k, sizeof(json) - (size_t)k,
                                  "%s\"examples/%s\"", first ? "" : ",", esc);
                    first = false;
                } while (FindNextFileA(h2, &fd));
                FindClose(h2);
            }
        }
        k += snprintf(json + k, sizeof(json) - (size_t)k, "]}");
        send_response(s, 200, "application/json; charset=utf-8", NULL, json, k);
        return;
    }

    if (strcmp(rq.path, "/api/file") == 0) {
        char name[512] = {0};
        if (!query_param(rq.query, "name", name, sizeof name)) {
            send_response(s, 400, "text/plain", NULL, "missing name", 12);
            return;
        }
        snprintf(abs, sizeof abs, "%s\\%s", g_root, name);
        long len = 0;
        char* data = read_file(abs, &len);
        if (!data) {
            send_response(s, 404, "text/plain; charset=utf-8", NULL, "not found", 9);
            return;
        }
        send_response(s, 200, "text/plain; charset=utf-8", NULL, data, len);
        free(data);
        return;
    }

    if (strcmp(rq.path, "/api/save") == 0 && strcmp(rq.method, "POST") == 0) {
        if (!rq.file_name[0]) {
            send_response(s, 400, "text/plain", NULL, "missing file name", 17);
            return;
        }
        snprintf(abs, sizeof abs, "%s\\%s", g_root, rq.file_name);
        if (!write_file(abs, rq.body ? rq.body : "", rq.content_length)) {
            send_response(s, 500, "text/plain; charset=utf-8", NULL, "save failed", 11);
            return;
        }
        send_response(s, 200, "text/plain; charset=utf-8", NULL, "ok", 2);
        return;
    }

    if ((strcmp(rq.path, "/api/run") == 0 || strcmp(rq.path, "/api/build") == 0)
        && strcmp(rq.method, "POST") == 0) {
        bool is_build = (strcmp(rq.path, "/api/build") == 0);
        char arch[16] = "x64";
        char backend[16] = "";
        query_param(rq.query, "arch", arch, sizeof arch);
        query_param(rq.query, "backend", backend, sizeof backend);

        /* 写临时源文件 */
        char src[MAX_PATH], exe[MAX_PATH], log[MAX_PATH];
        snprintf(src, sizeof src, "%s\\qiu_ide_src.qiu", g_tmp);
        snprintf(exe, sizeof exe, "%s\\qiu_ide_out.exe", g_tmp);
        snprintf(log, sizeof log, "%s\\qiu_ide_log.txt", g_tmp);
        write_file(src, rq.body ? rq.body : "", rq.content_length);

        DWORD t0 = GetTickCount();

        /* 先删旧 exe，避免编译失败时误用 */
        DeleteFileA(exe);

        char args[1600];
        if (strcmp(backend, "native") == 0 || strcmp(arch, "x86") == 0 || strcmp(arch, "x64") == 0) {
            snprintf(args, sizeof args, "build \"%s\" --arch %s -o \"%s\"", src, arch, exe);
        } else {
            snprintf(args, sizeof args, "build \"%s\" -o \"%s\"", src, exe);
        }

        char cmd[2200];
        snprintf(cmd, sizeof cmd, "\"%s\" %s", g_qiuc, args);

        int rc = -1;
        {
            SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
            HANDLE hOut = CreateFileA(log, GENERIC_WRITE, FILE_SHARE_READ, &sa,
                                      CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
            HANDLE hNul = CreateFileA("NUL", GENERIC_READ, FILE_SHARE_READ, &sa,
                                      OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
            if (hOut != INVALID_HANDLE_VALUE) {
                STARTUPINFOA si;
                ZeroMemory(&si, sizeof si);
                si.cb = sizeof si;
                si.dwFlags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW;
                si.wShowWindow = SW_HIDE;
                si.hStdOutput = hOut;
                si.hStdError  = hOut;
                si.hStdInput  = hNul;

                PROCESS_INFORMATION pi;
                ZeroMemory(&pi, sizeof pi);
                if (CreateProcessA(NULL, cmd, NULL, NULL, TRUE, CREATE_NO_WINDOW,
                                   NULL, g_root, &si, &pi)) {
                    WaitForSingleObject(pi.hProcess, 20000);
                    DWORD code = 0;
                    GetExitCodeProcess(pi.hProcess, &code);
                    rc = (int)code;
                    CloseHandle(pi.hProcess);
                    CloseHandle(pi.hThread);
                }
                CloseHandle(hOut);
            }
            if (hNul != INVALID_HANDLE_VALUE) CloseHandle(hNul);
        }

        long loglen = 0;
        char* logtxt = read_file(log, &loglen);
        DWORD elapsed = GetTickCount() - t0;

        if (rc != 0) {
            char hdrs[128];
            snprintf(hdrs, sizeof hdrs, "X-Exit-Code: %d\r\nX-Elapsed-Ms: %lu\r\n", rc, (unsigned long)elapsed);
            const char* msg = logtxt ? logtxt : "编译失败";
            send_response(s, 200, "text/plain; charset=utf-8", hdrs, msg,
                          logtxt ? loglen : (long)strlen(msg));
            free(logtxt);
            return;
        }

        /* 编译成功：运行或仅编译 */
        if (is_build) {
            char hdrs[256];
            snprintf(hdrs, sizeof hdrs,
                     "X-Exit-Code: 0\r\nX-Elapsed-Ms: %lu\r\nX-Output: %s\r\n",
                     (unsigned long)elapsed, exe);
            const char* msg = "构建成功";
            send_response(s, 200, "text/plain; charset=utf-8", hdrs, msg, (long)strlen(msg));
            free(logtxt);
            return;
        }

        /* 运行（限制 10 秒） */
        DeleteFileA(log);
        {
            SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
            HANDLE hOut = CreateFileA(log, GENERIC_WRITE, FILE_SHARE_READ, &sa,
                                      CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
            HANDLE hNul = CreateFileA("NUL", GENERIC_READ, FILE_SHARE_READ, &sa,
                                      OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
            int erc = -1;
            if (hOut != INVALID_HANDLE_VALUE) {
                STARTUPINFOA si;
                ZeroMemory(&si, sizeof si);
                si.cb = sizeof si;
                si.dwFlags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW;
                si.wShowWindow = SW_HIDE;
                si.hStdOutput = hOut;
                si.hStdError  = hOut;
                si.hStdInput  = hNul;

                char runcmd[1400];
                snprintf(runcmd, sizeof runcmd, "\"%s\"", exe);

                PROCESS_INFORMATION pi;
                ZeroMemory(&pi, sizeof pi);
                if (CreateProcessA(NULL, runcmd, NULL, NULL, TRUE, CREATE_NO_WINDOW,
                                   NULL, g_root, &si, &pi)) {
                    DWORD wr = WaitForSingleObject(pi.hProcess, 10000);
                    DWORD code = 0;
                    if (wr == WAIT_TIMEOUT) {
                        TerminateProcess(pi.hProcess, 124);
                        code = 124;
                    } else {
                        GetExitCodeProcess(pi.hProcess, &code);
                    }
                    erc = (int)code;
                    CloseHandle(pi.hProcess);
                    CloseHandle(pi.hThread);
                }
                CloseHandle(hOut);
            }
            if (hNul != INVALID_HANDLE_VALUE) CloseHandle(hNul);

            long rlen = 0;
            char* txt = read_file(log, &rlen);
            char hdrs[160];
            snprintf(hdrs, sizeof hdrs, "X-Exit-Code: %d\r\nX-Elapsed-Ms: %lu\r\n",
                     erc, (unsigned long)(GetTickCount() - t0));
            const char* msg = txt ? txt : "";
            send_response(s, 200, "text/plain; charset=utf-8", hdrs, msg,
                          txt ? rlen : 0);
            free(txt);
        }
        free(logtxt);
        return;
    }

    send_response(s, 404, "text/plain; charset=utf-8", NULL, "not found", 9);
}

/* ------------------------------------------------------------------ 启动 */
static void resolve_paths(void) {
    char self[MAX_PATH];
    GetModuleFileNameA(NULL, self, MAX_PATH);

    /* qiuc.exe 与 qiuide.exe 同目录 */
    snprintf(g_qiuc, sizeof g_qiuc, "%s", self);
    char* slash = strrchr(g_qiuc, '\\');
    if (slash) {
        strcpy(slash + 1, "qiuc.exe");
    }

    /* 工作区：默认当前目录 */
    if (!g_root[0]) {
        GetCurrentDirectoryA(MAX_PATH, g_root);
    }

    snprintf(g_ide, sizeof g_ide, "%s\\ide\\index.html", g_root);

    char tmp[MAX_PATH];
    DWORD n = GetTempPathA(MAX_PATH, tmp);
    if (n > 0) {
        snprintf(g_tmp, sizeof g_tmp, "%s", tmp);
        size_t l = strlen(g_tmp);
        while (l > 0 && (g_tmp[l - 1] == '\\' || g_tmp[l - 1] == '/')) g_tmp[--l] = '\0';
    } else {
        strcpy(g_tmp, ".");
    }
}

int main(int argc, char** argv) {
    SetConsoleOutputCP(CP_UTF8);
    bool open_browser = true;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--no-browser") == 0) open_browser = false;
        else if (strcmp(argv[i], "--port") == 0 && i + 1 < argc) g_port = atoi(argv[++i]);
        else if (strcmp(argv[i], "--root") == 0 && i + 1 < argc) {
            snprintf(g_root, sizeof g_root, "%s", argv[++i]);
        } else if (strcmp(argv[i], "-h") == 0 || strcmp(argv[i], "--help") == 0) {
            printf("用法: qiuide [--port 8765] [--root 工作区] [--no-browser]\n");
            return 0;
        }
    }

    resolve_paths();

    if (!file_exists(g_qiuc)) {
        fprintf(stderr, "qiuide: 找不到编译器 %s\n", g_qiuc);
        return 1;
    }
    if (!file_exists(g_ide)) {
        fprintf(stderr, "qiuide: 找不到界面文件 %s\n", g_ide);
        return 1;
    }

    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        fprintf(stderr, "qiuide: 网络初始化失败\n");
        return 1;
    }

    SOCKET srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv == INVALID_SOCKET) { fprintf(stderr, "qiuide: 创建套接字失败\n"); return 1; }

    BOOL yes = TRUE;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, (const char*)&yes, sizeof yes);

    struct sockaddr_in addr;
    ZeroMemory(&addr, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons((u_short)g_port);

    if (bind(srv, (struct sockaddr*)&addr, sizeof addr) != 0) {
        fprintf(stderr, "qiuide: 端口 %d 被占用，试试 --port 其他端口\n", g_port);
        return 1;
    }
    listen(srv, 16);

    printf("\n  QIU++ IDE\n");
    printf("  工作区: %s\n", g_root);
    printf("  地址:   http://127.0.0.1:%d\n", g_port);
    printf("  按 Ctrl+C 停止\n\n");

    if (open_browser) {
        char url[128];
        snprintf(url, sizeof url, "http://127.0.0.1:%d", g_port);
        ShellExecuteA(NULL, "open", url, NULL, NULL, SW_SHOWNORMAL);
    }

    for (;;) {
        SOCKET cli = accept(srv, NULL, NULL);
        if (cli == INVALID_SOCKET) break;
        handle_client(cli);
        closesocket(cli);
    }

    closesocket(srv);
    WSACleanup();
    return 0;
}
