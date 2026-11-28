/* ============================================================================
 * QIU++ 编译器驱动 qiuc
 *
 * 用法:
 * qiuc build <file.qiu> [-o out] [-k] 编译为可执行文件
 * qiuc run <file.qiu> [args...] 编译并立即运行
 * qiuc check <file.qiu> 只做语法与类型检查
 * qiuc c <file.qiu> [-o out.c] 只生成 C 代码
 * qiuc version | help 版本 / 帮助
 *
 * QIU_LINUX_BUILD: Linux 版仅用 C 后端（gcc -> ELF），禁用 Windows PE 原生后端。
 * ==========================================================================*/
#include "qiu.h"

#ifdef _WIN32
# include <windows.h>
# include <direct.h>
# include <process.h>
# define QIU_MKDIR(p) _mkdir(p)
# define QIU_GETPID() ((int)_getpid())
#else
# include <sys/stat.h>
# include <sys/wait.h>
# include <unistd.h>
# define QIU_MKDIR(p) mkdir((p), 0755)
# define QIU_GETPID() ((int)getpid())
#endif

#ifndef QIU_DEFAULT_GCC
# define QIU_DEFAULT_GCC ""
#endif

#ifdef QIU_LINUX_BUILD
# define QIU_EXE_EXT ""
# define QIU_NULL_DEV "/dev/null"
#else
# define QIU_EXE_EXT ".exe"
# define QIU_NULL_DEV "NUL"
#endif

/* ---------------------------------------------------------------- 工具 */
static bool file_exists(const char* p) {
 FILE* f = fopen(p, "rb");
 if (f) { fclose(f); return true; }
 return false;
}

static void path_swap_ext(const char* src, const char* newext, char* out, size_t n) {
 snprintf(out, n, "%s", src);
 char* dot = strrchr(out, '.');
 char* slash1 = strrchr(out, '/');
 char* slash2 = strrchr(out, '\\');
 char* slash = slash1 > slash2? slash1: slash2;
 if (dot && (!slash || dot > slash)) *dot = '\0';
 strncat(out, newext, n - strlen(out) - 1);
}

static char* find_gcc(void) {
 const char* env = getenv("QIU_GCC");
 if (env && *env && file_exists(env)) return xstrdup(env);

 if (QIU_DEFAULT_GCC[0] && file_exists(QIU_DEFAULT_GCC))
 return xstrdup(QIU_DEFAULT_GCC);

#ifdef QIU_LINUX_BUILD
 static const char* candidates[] = { "/usr/bin/gcc", "/usr/local/bin/gcc", NULL };
#else
 static const char* candidates[] = {
 "D:/MinGW/mingw64/bin/gcc.exe",
 "C:/msys64/mingw64/bin/gcc.exe",
 "C:/mingw64/bin/gcc.exe",
 "C:/MinGW/bin/gcc.exe",
 "C:/TDM-GCC-64/bin/gcc.exe",
 "C:/Program Files/mingw64/bin/gcc.exe",
 NULL
 };
#endif
 for (int i = 0; candidates[i]; i++)
 if (file_exists(candidates[i])) return xstrdup(candidates[i]);

 return xstrdup("gcc"); /* 交给 PATH */
}

static void make_temp_dir(char* buf, size_t n) {
#ifdef QIU_LINUX_BUILD
 const char* tmp = getenv("TMPDIR");
 if (!tmp ||!*tmp) tmp = "/tmp";
#else
 const char* tmp = getenv("TEMP");
 if (!tmp ||!*tmp) tmp = getenv("TMP");
 if (!tmp ||!*tmp) tmp = ".";
#endif
 snprintf(buf, n, "%s/qiu_run_%d", tmp, QIU_GETPID());
 QIU_MKDIR(buf);
}

/* 直接创建进程（不经过 cmd.exe / shell），避免引号与路径问题 */
static int spawn_prog(const char* prog, char* const* args) {
#ifdef _WIN32
 intptr_t rc = _spawnvp(_P_WAIT, prog, (const char* const*)args);
 return (int)rc;
#else
 pid_t pid = fork();
 if (pid == 0) {
 execvp(prog, args);
 _exit(127);
 }
 if (pid < 0) return -1;
 int st = 0;
 waitpid(pid, &st, 0);
 return WIFEXITED(st)? WEXITSTATUS(st): 1;
#endif
}

/* ---------------------------------------------------------------- 帮助 */
static void print_usage(void) {
 printf(
 "\n"
 " QIU++ compiler v%s\n"
 " A static-typed compiled language\n"
 "\n"
 " Usage:\n"
 " qiuc build <file.qiu> [-o out] [-k] compile to executable\n"
 " qiuc run <file.qiu> [args...] compile and run immediately\n"
 " qiuc check <file.qiu> type/syntax check only\n"
 " qiuc c <file.qiu> [-o out.c] emit C only\n"
 " qiuc version / help\n"
 "\n"
 " Options:\n"
 " -o <path> output path\n"
 " -k keep generated C file\n"
 " --gcc <path> specify gcc executable\n"
 " -v print full command\n"
 "\n"
#ifdef QIU_LINUX_BUILD
 " Backend: C backend only (gcc -> ELF); Windows PE native backend is unavailable\n"
#else
 " Backend:\n"
 " --native direct x86-64 machine code + self-built PE (no C/gcc)\n"
 " --arch <x64|x86> cross target arch (implies --native)\n"
 " --backend <native|c> explicit backend, default c\n"
#endif
 "\n"
 " gcc lookup: --gcc > QIU_GCC env > built-in default > common paths > PATH\n"
 "\n", QIU_VERSION);
}

/* ---------------------------------------------------------------- 核心编译 */
typedef struct {
 const char* src;
 const char* out;
 const char* gcc;
 bool keep_c;
 bool verbose;
 bool native; /* true = native machine code backend, false = C backend */
 bool is64;
} Options;

static void generate_c(const char* srcfile, const char* cfile) {
 SourceFile* sf = source_load(srcfile);
 Program* prog = parse_program(sf);
 optimize_program(prog);

 FILE* out = fopen(cfile, "wb");
 if (!out) {
 fprintf(stderr, "qiuc: cannot write '%s'\n", cfile);
 exit(1);
 }
 codegen_program(prog, out, srcfile);
 fclose(out);
}

#ifndef QIU_LINUX_BUILD
static void generate_native(const char* srcfile, const char* exe, int is64) {
 SourceFile* sf = source_load(srcfile);
 Program* prog = parse_program(sf);
 optimize_program(prog);

 /* 用 C 后端跑一遍完整类型检查（输出丢弃），保证两个后端语义一致 */
 FILE* sink = fopen(QIU_NULL_DEV, "w");
 if (sink) { codegen_program(prog, sink, srcfile); fclose(sink); }

 int rc = native_compile(prog, exe, is64, srcfile);
 if (rc!= 0) {
 fprintf(stderr, "\n \033[91mnative backend failed\033[0m (code=%d)\n", rc);
 exit(1);
 }
}
#endif /* !QIU_LINUX_BUILD */

static int do_compile(const Options* o, const char* exe_out, bool execute_after,
 char** run_args, int nrunargs) {
 char cfile[1024];
 char exe[1024];
 char tmpdir[1024];

 if (exe_out) {
 snprintf(exe, sizeof exe, "%s", exe_out);
 path_swap_ext(exe, ".gen.c", cfile, sizeof cfile);
 } else {
 make_temp_dir(tmpdir, sizeof tmpdir);
 char base[512];
 const char* name = o->src;
 const char* s1 = strrchr(name, '/');
 const char* s2 = strrchr(name, '\\');
 if (s2 > s1) s1 = s2;
 if (s1) name = s1 + 1;
 snprintf(base, sizeof base, "%s", name);
 char* dot = strrchr(base, '.');
 if (dot) *dot = '\0';
 snprintf(cfile, sizeof cfile, "%s/%s.gen.c", tmpdir, base);
 snprintf(exe, sizeof exe, "%s/%s%s", tmpdir, base, QIU_EXE_EXT);
 }

#ifndef QIU_LINUX_BUILD
 if (o->native) {
 printf(" \033[96mQIU++\033[0m compiling %s \033[90m[native %s]\033[0m\n",
 o->src, o->is64? "x86-64": "x86");
 generate_native(o->src, exe, o->is64);

 if (execute_after) {
 printf(" \033[92mrun\033[0m %s\n\n", exe);
 char** argv = (char**)xmalloc(sizeof(char*) * (size_t)(nrunargs + 2));
 argv[0] = exe;
 for (int i = 0; i < nrunargs; i++) argv[i + 1] = run_args[i];
 argv[nrunargs + 1] = NULL;
 int erc = spawn_prog(exe, argv);
 free(argv);
 return erc;
 }
 printf(" \033[92mdone\033[0m -> %s\n", exe);
 return 0;
 }
#endif /* !QIU_LINUX_BUILD */

 printf(" \033[96mQIU++\033[0m compiling %s\n", o->src);
 generate_c(o->src, cfile);

 if (o->verbose) {
 printf("\n \033[90m%s -std=gnu11 -O2 -w -o %s %s -lm\033[0m\n",
 o->gcc, exe, cfile);
 }

 char* gcc_argv[12];
 gcc_argv[0] = (char*)o->gcc;
 gcc_argv[1] = "-std=gnu11";
 gcc_argv[2] = "-O2";
 gcc_argv[3] = "-w";
 gcc_argv[4] = "-o";
 gcc_argv[5] = exe;
 gcc_argv[6] = cfile;
 gcc_argv[7] = "-lm";
#ifndef QIU_LINUX_BUILD
 gcc_argv[8] = "-luser32";
 gcc_argv[9] = "-lgdi32";
 gcc_argv[10] = NULL;
#else
 gcc_argv[8] = NULL;
#endif

 int rc = spawn_prog(o->gcc, gcc_argv);
 if (rc!= 0) {
 fprintf(stderr, "\n \033[91mcompile failed\033[0m (gcc returned %d)\n", rc);
 fprintf(stderr, " generated C kept at: %s\n", cfile);
 return 1;
 }

 if (!o->keep_c &&!execute_after) remove(cfile);

 if (execute_after) {
 printf(" \033[92mrun\033[0m %s\n\n", exe);
 char** argv = (char**)xmalloc(sizeof(char*) * (size_t)(nrunargs + 2));
 argv[0] = exe;
 for (int i = 0; i < nrunargs; i++) argv[i + 1] = run_args[i];
 argv[nrunargs + 1] = NULL;
 int erc = spawn_prog(exe, argv);
 free(argv);
 if (!o->keep_c) remove(cfile);
 return erc;
 }

 printf(" \033[92mdone\033[0m -> %s\n", exe);
 return 0;
}

/* ---------------------------------------------------------------- main */
int main(int argc, char** argv) {
#ifdef _WIN32
 SetConsoleOutputCP(CP_UTF8);
#endif

 if (argc < 2) { print_usage(); return 1; }

 const char* cmd = argv[1];

 if (!strcmp(cmd, "version") ||!strcmp(cmd, "-V") ||!strcmp(cmd, "--version")) {
#ifdef QIU_LINUX_BUILD
 printf("QIU++ compiler v%s (Linux C backend only / gcc -> ELF)\n", QIU_VERSION);
#else
 printf("QIU++ compiler v%s (C backend / gcc)\n", QIU_VERSION);
#endif
 return 0;
 }
 if (!strcmp(cmd, "help") ||!strcmp(cmd, "-h") ||!strcmp(cmd, "--help")) {
 print_usage();
 return 0;
 }

 bool is_build =!strcmp(cmd, "build");
 bool is_run =!strcmp(cmd, "run");
 bool is_check =!strcmp(cmd, "check");
 bool is_c =!strcmp(cmd, "c");

 if (!is_build &&!is_run &&!is_check &&!is_c) {
 fprintf(stderr, "qiuc: unknown command '%s' (build / run / check / c / version / help)\n", cmd);
 return 1;
 }

 const char* src = NULL;
 const char* out = NULL;
 const char* gcc = NULL;
 bool keep_c = false;
 bool verbose = false;
 bool native = false;
 bool is64 = true;
 int arg_start = 0;

 for (int i = 2; i < argc; i++) {
 const char* a = argv[i];
 if (!strcmp(a, "-o")) {
 if (i + 1 >= argc) { fprintf(stderr, "qiuc: -o needs a path\n"); return 1; }
 out = argv[++i];
 } else if (!strcmp(a, "-k")) {
 keep_c = true;
 } else if (!strcmp(a, "--gcc")) {
 if (i + 1 >= argc) { fprintf(stderr, "qiuc: --gcc needs a path\n"); return 1; }
 gcc = argv[++i];
 } else if (!strcmp(a, "-v")) {
 verbose = true;
 } else if (!strcmp(a, "--native")) {
#ifdef QIU_LINUX_BUILD
 fprintf(stderr, "qiuc: Linux build is C backend only; --native is unavailable\n"); return 1;
#else
 native = true;
#endif
 } else if (!strcmp(a, "--backend")) {
 if (i + 1 >= argc) { fprintf(stderr, "qiuc: --backend needs native or c\n"); return 1; }
 const char* b = argv[++i];
 if (!strcmp(b, "native")) {
#ifdef QIU_LINUX_BUILD
 fprintf(stderr, "qiuc: Linux build is C backend only; native backend is unavailable\n"); return 1;
#else
 native = true;
#endif
 }
 else if (!strcmp(b, "c")) native = false;
 else { fprintf(stderr, "qiuc: unknown backend '%s' (native / c)\n", b); return 1; }
 } else if (!strcmp(a, "--arch")) {
#ifdef QIU_LINUX_BUILD
 fprintf(stderr, "qiuc: Linux build is C backend only; --arch is unavailable\n"); return 1;
#else
 if (i + 1 >= argc) { fprintf(stderr, "qiuc: --arch needs x64 or x86\n"); return 1; }
 const char* ar = argv[++i];
 if (!strcmp(ar, "x64") ||!strcmp(ar, "x86_64") ||!strcmp(ar, "amd64")) is64 = true;
 else if (!strcmp(ar, "x86") ||!strcmp(ar, "i386") ||!strcmp(ar, "win32")) is64 = false;
 else { fprintf(stderr, "qiuc: unknown arch '%s' (x64 / x86)\n", ar); return 1; }
 native = true; /* 指定架构即隐含使用原生后端 */
#endif
 } else if (!strcmp(a, "--")) {
 arg_start = i + 1;
 break;
 } else if (a[0] == '-' && a[1]!= '\0') {
 fprintf(stderr, "qiuc: unknown option '%s'\n", a);
 return 1;
 } else {
 if (!src) src = a;
 else if (is_run) { arg_start = i; break; }
 else { fprintf(stderr, "qiuc: extra argument '%s'\n", a); return 1; }
 }
 }

 if (!src) {
 fprintf(stderr, "qiuc: missing source file (.qiu)\n\n");
 print_usage();
 return 1;
 }

 char* gcc_found = gcc? xstrdup(gcc): find_gcc();

 Options o;
 o.src = src;
 o.out = out;
 o.gcc = gcc_found;
 o.keep_c = keep_c;
 o.verbose = verbose;
 o.native = native;
 o.is64 = is64;

 if (is_check) {
 char tmp[1024];
 make_temp_dir(tmp, sizeof tmp);
 char cfile[1024];
 snprintf(cfile, sizeof cfile, "%s/check.gen.c", tmp);
 generate_c(src, cfile);
 remove(cfile);
 printf(" \033[92mcheck passed\033[0m %s\n", src);
 return 0;
 }

 if (is_c) {
 char cfile[1024];
 if (out) snprintf(cfile, sizeof cfile, "%s", out);
 else path_swap_ext(src, ".c", cfile, sizeof cfile);
 generate_c(src, cfile);
 printf(" \033[92memitted\033[0m %s\n", cfile);
 return 0;
 }

 if (is_run) {
 char** run_args = NULL;
 int nrunargs = 0;
 if (arg_start > 0 && arg_start < argc) {
 run_args = &argv[arg_start];
 nrunargs = argc - arg_start;
 }
 return do_compile(&o, NULL, true, run_args, nrunargs);
 }

 /* build */
 char exe[1024];
 if (out) snprintf(exe, sizeof exe, "%s", out);
 else path_swap_ext(src, QIU_EXE_EXT, exe, sizeof exe);
 return do_compile(&o, exe, false, NULL, 0);
}
