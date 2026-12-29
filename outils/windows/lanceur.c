/* MusicSorter.exe : charge le Python livré à côté (moteur\python313.dll) et lui fait lancer demarrage.py.
   Volontairement minuscule : tout ce qui peut évoluer est en Python, donc arrive par une simple mise à jour. */
#ifndef UNICODE
#define UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

typedef int (*PyMain)(int, wchar_t **);

static int say(const wchar_t *what)
{
    wchar_t t[1200];
    _snwprintf(t, 1199, L"MusicSorter ne peut pas démarrer : %ls\n\nRéinstalle-le avec MusicSorter-Installer.exe. "
                        L"Ta musique, tes réglages et ta bibliothèque ne sont pas touchés.", what);
    t[1199] = 0;
    MessageBoxW(NULL, t, L"MusicSorter", MB_ICONERROR | MB_SETFOREGROUND);
    return 1;
}

int WINAPI wWinMain(HINSTANCE h, HINSTANCE prev, PWSTR cmd, int show)
{
    static wchar_t me[32768], root[32768], dll[32768], script[32768], home[32768];
    (void)h; (void)prev; (void)cmd; (void)show;
    if (!GetModuleFileNameW(NULL, me, 32767)) return say(L"dossier introuvable.");
    wcscpy(root, me);
    wchar_t *cut = wcsrchr(root, L'\\');
    if (cut) *cut = 0;
    _snwprintf(home, 32767, L"%ls\\moteur", root);
    _snwprintf(dll, 32767, L"%ls\\python313.dll", home);
    _snwprintf(script, 32767, L"%ls\\demarrage.py", root);
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) return say(L"il manque le fichier demarrage.py.");
    /* Les DLL se cherchent dans le moteur et dans Windows, jamais dans le dossier d'où on a été lancé. */
    SetDllDirectoryW(home);
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) return say(L"son moteur (python313.dll) manque ou est abîmé.");
    PyMain run = (PyMain)(void *)GetProcAddress(py, "Py_Main");
    if (!run) return say(L"son moteur est abîmé.");
    int n = 0;
    wchar_t **a = CommandLineToArgvW(GetCommandLineW(), &n);
    wchar_t **v = (wchar_t **)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(wchar_t *) * (n + 6));
    if (!a || !v) return say(L"plus de mémoire.");
    int k = 0;
    v[k++] = me;
    v[k++] = L"-X";
    v[k++] = L"utf8";
    v[k++] = script;
    for (int i = 1; i < n; i++) v[k++] = a[i];
    return run(k, v);
}
