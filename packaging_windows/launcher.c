/* Portable GUI entry point. Python searches only paths listed in python313._pth. */
typedef unsigned short wchar_t;
__declspec(dllimport) int __cdecl Py_Main(int argc, wchar_t **argv);
__declspec(dllimport) __declspec(noreturn) void __stdcall ExitProcess(unsigned long status);

void mainCRTStartup(void) {
    static wchar_t name[] = L"PrivacyGuardHub.exe";
    static wchar_t no_cache[] = L"-B";
    static wchar_t module[] = L"-m";
    static wchar_t entry[] = L"main";
    static wchar_t *args[] = {name, no_cache, module, entry, 0};
    ExitProcess((unsigned long)Py_Main(4, args));
}
