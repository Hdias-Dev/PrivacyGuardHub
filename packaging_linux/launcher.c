/* PrivacyGuard Hub, Linux x86-64. Load only modules from the portable tree. */
#define _GNU_SOURCE
#include <Python.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void check(PyStatus status) {
    if (PyStatus_Exception(status))
        Py_ExitStatusException(status);
}

static void add_path(PyConfig *cfg, const char *root, const char *subdir) {
    char path[PATH_MAX];
    if (snprintf(path, sizeof(path), "%s/%s", root, subdir) >= (int)sizeof(path))
        exit(EXIT_FAILURE);
    wchar_t *wide = Py_DecodeLocale(path, NULL);
    if (!wide)
        exit(EXIT_FAILURE);
    check(PyWideStringList_Append(&cfg->module_search_paths, wide));
    PyMem_RawFree(wide);
}

int main(int argc, char **argv) {
    char root[PATH_MAX];
    ssize_t size = readlink("/proc/self/exe", root, sizeof(root));
    if (size <= 0 || size >= (ssize_t)sizeof(root))
        return EXIT_FAILURE;
    root[size] = '\0';
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    check(Py_PreInitialize(&pre));
    PyConfig cfg;
    PyConfig_InitIsolatedConfig(&cfg);
    cfg.write_bytecode = 0;
    cfg.site_import = 0;
    cfg.parse_argv = 0;
    cfg.module_search_paths_set = 1;
    check(PyConfig_SetBytesArgv(&cfg, argc, argv));
    check(PyConfig_SetBytesString(&cfg, &cfg.program_name, root));
    check(PyConfig_SetBytesString(&cfg, &cfg.executable, root));
    *strrchr(root, '/') = '\0';
    check(PyConfig_SetBytesString(&cfg, &cfg.home, root));
    add_path(&cfg, root, "lib/python3.12");
    add_path(&cfg, root, "lib/python3.12/lib-dynload");
    add_path(&cfg, root, "lib/python3.12/site-packages");
    add_path(&cfg, root, "app");
    check(PyConfig_SetString(&cfg, &cfg.run_module, L"portable_start"));
    check(Py_InitializeFromConfig(&cfg));
    PyConfig_Clear(&cfg);
    return Py_RunMain();
}
