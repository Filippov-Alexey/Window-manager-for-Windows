#include <windows.h>
#include <string>
#include <iostream>
#include <vector>
#include <conio.h>

typedef void (*SetSWBlockedFn)(int, BOOL);
typedef void (*SetHostWindowFn)(HWND);

static HHOOK g_hCbt = NULL;
static HHOOK g_hGetMsg = NULL;
static HMODULE g_hDll = NULL;

// Уникальный ID сообщения, совпадающий с DLL
static const UINT WM_LOG_EVENT = RegisterWindowMessageA("HookLoggerEventMessage");

void PrintUtf8(const std::string &utf8)
{
    HANDLE hOut = GetStdHandle(STD_OUTPUT_HANDLE);
    if (hOut != INVALID_HANDLE_VALUE) {
        DWORD mode;
        if (GetConsoleMode(hOut, &mode)) {
            int wideLen = MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), (int)utf8.size(), NULL, 0);
            if (wideLen > 0) {
                std::wstring w(wideLen, 0);
                MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), (int)utf8.size(), &w[0], wideLen);
                DWORD written = 0;
                WriteConsoleW(hOut, w.c_str(), (DWORD)w.size(), &written, NULL);
                fflush(stdout);
                return;
            }
        }
    }
    std::cout << utf8;
    std::cout.flush();
    fflush(stdout);
}

std::string GetWindowTitle(HWND hWnd) {
    if (!IsWindow(hWnd)) return "None";
    wchar_t wbuf[1024];
    int len = GetWindowTextW(hWnd, wbuf, 1024);
    if (len <= 0) return "None";
    int outLen = WideCharToMultiByte(CP_UTF8, 0, wbuf, len, NULL, 0, NULL, NULL);
    if (outLen <= 0) return "None";
    std::string out(outLen, 0);
    WideCharToMultiByte(CP_UTF8, 0, wbuf, len, &out[0], outLen, NULL, NULL);
    for (char &c : out) { if (c == '\n' || c == '\r') c = ' '; if (c == '"') c = '\''; }
    return out;
}

const char* GetOpName(int opCode)
{
    switch (opCode)
    {
        case 0:  return "SW_HIDE";
        case 1:  return "SW_SHOWNORMAL";
        case 2:  return "SW_SHOWMINIMIZED";
        case 3:  return "SW_SHOWMAXIMIZED";
        case 4:  return "SW_SHOWNOACTIVATE";
        case 5:  return "SW_SHOW";
        case 6:  return "SW_MINIMIZE";
        case 7:  return "SW_SHOWMINNOACTIVE";
        case 8:  return "SW_SHOWNA";
        case 9:  return "SW_RESTORE";
        case 10: return "SW_SHOWDEFAULT";
        case 11: return "SW_FORCEMINIMIZE";
        case 12: return "CUSTOM_MOVE";
        case 13: return "CUSTOM_SIZE";
        case 14: return "CUSTOM_CLOSE";
        case 15: return "CUSTOM_SHOWWINDOW";
        default: return "UNKNOWN_OPERATION";
    }
}

// Оконная процедура невидимого окна, которая ловит события и форматирует JSON
LRESULT CALLBACK HostWndProc(HWND hWnd, UINT message, WPARAM wParam, LPARAM lParam)
{
    if (message == WM_LOG_EVENT)
    {
        int opCode = (int)wParam;
        HWND hwndTarget = (HWND)lParam;

        char decbuf[32];
        _ui64toa_s((unsigned long long)(uintptr_t)hwndTarget, decbuf, sizeof(decbuf), 10);

        std::string title = GetWindowTitle(hwndTarget);
        std::string opName = GetOpName(opCode);

        // Формируем чистый JSON
        std::string output = "{code:" + std::to_string(opCode) + 
                             ", name:\"" + opName + "\"" +
                             ", title:\"" + title + "\"" + 
                             ", hwnd:" + decbuf + "}\n";
        PrintUtf8(output);
        return 0;
    }
    return DefWindowProcA(hWnd, message, wParam, lParam);
}

// Поток для работы Win32 очереди сообщений окна-приемника
DWORD WINAPI WindowThread(LPVOID lpParam)
{
    WNDCLASSEXA wc = {0};
    wc.cbSize = sizeof(WNDCLASSEXA);
    wc.lpfnWndProc = HostWndProc;
    wc.hInstance = GetModuleHandleA(NULL);
    wc.lpszClassName = "HookLoggerHostClass";

    RegisterClassExA(&wc);

    // Создаем невидимое окно сообщений (Message-Only Window)
    HWND hHost = CreateWindowExA(0, wc.lpszClassName, "HookHost", 0, 0, 0, 0, 0, HWND_MESSAGE, NULL, wc.hInstance, NULL);
    
    if (hHost) {
        // Передаем HWND в DLL, чтобы она знала, куда послать PostMessage
        SetHostWindowFn setHostWindow = reinterpret_cast<SetHostWindowFn>(GetProcAddress(g_hDll, "SetHostWindow"));
        if (setHostWindow) setHostWindow(hHost);
    }

    MSG msg;
    while (GetMessageA(&msg, NULL, 0, 0))
    {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    return 0;
}

int main(int argc, char* argv[])
{
    // Загружаем DLL СТРОГО по абсолютному пути (чтобы чужие процессы её гарантированно находили)
    char dllPath[MAX_PATH];
    GetFullPathNameA("hookdll.dll", MAX_PATH, dllPath, NULL);
    g_hDll = LoadLibraryA(dllPath);
    if (!g_hDll) return 1;

    auto setSWBlocked = reinterpret_cast<SetSWBlockedFn>(GetProcAddress(g_hDll, "SetSWBlocked"));
    auto cbtProc = reinterpret_cast<HOOKPROC>(GetProcAddress(g_hDll, "CBTProc"));
    auto getMsgProc = reinterpret_cast<HOOKPROC>(GetProcAddress(g_hDll, "GetMsgProc")); // ИСПРАВЛЕНО
    if (!setSWBlocked || !cbtProc || !getMsgProc) return 1;

    if (argc > 1) {
        for (int i = 1; i < argc; ++i) {
            int code = std::atoi(argv[i]);
            setSWBlocked(code, TRUE);
        }
    }

    // Запускаем скрытое окно сбора логов
    HANDLE hThread = CreateThread(NULL, 0, WindowThread, NULL, 0, NULL);

    // Ставим хуки глобально
    g_hCbt = SetWindowsHookExA(WH_CBT, cbtProc, g_hDll, 0);
    g_hGetMsg = SetWindowsHookExA(WH_GETMESSAGE, getMsgProc, g_hDll, 0); // ИСПРАВЛЕНО
    
    // Цикл ожидания Enter для выхода
    while (true) {
        if (_kbhit()) { int c = _getch(); if (c == '\r' || c == '\n') break; }
        Sleep(50);
    }

    if (g_hCbt) UnhookWindowsHookEx(g_hCbt);
    if (g_hGetMsg) UnhookWindowsHookEx(g_hGetMsg);
    
    if (hThread) {
        PostThreadMessageA(GetThreadId(hThread), WM_QUIT, 0, 0);
        WaitForSingleObject(hThread, 1000);
        CloseHandle(hThread);
    }

    FreeLibrary(g_hDll);
    return 0;
}
