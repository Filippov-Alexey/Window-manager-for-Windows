#include <windows.h>

#pragma section(".shared", read, write, shared)
// Разделяемая память: флаги блокировки и HWND главного окна-приемника логов
__declspec(allocate(".shared")) volatile BOOL g_BlockedOps[32] = { FALSE };
__declspec(allocate(".shared")) volatile HWND g_hHostWnd = NULL;

// Уникальный ID сообщения в Windows для нашего логгера
static const UINT WM_LOG_EVENT = RegisterWindowMessageA("HookLoggerEventMessage");

extern "C" __declspec(dllexport) void SetSWBlocked(int opCode, BOOL block)
{
    if (opCode >= 0 && opCode < 32) g_BlockedOps[opCode] = block;
}

// Новая функция для инициализации хост-окна из основного приложения
extern "C" __declspec(dllexport) void SetHostWindow(HWND hHost)
{
    g_hHostWnd = hHost;
}

// Полностью безопасное и мгновенное логирование (не блокирует чужой поток)
static void LogToHostAsync(int opCode, HWND hwndTarget)
{
    HWND hHost = g_hHostWnd;
    if (hHost && IsWindow(hHost))
    {
        // Передаем opCode в wParam, а HWND целевого окна в lParam.
        // PostMessage просто кидает данные в очередь и возвращает управление за 0 миллисекунд.
        PostMessageA(hHost, WM_LOG_EVENT, (WPARAM)opCode, (LPARAM)hwndTarget);
    }
}

static const char* GetOpName(int opCode)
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

extern "C" __declspec(dllexport) LRESULT CALLBACK CBTProc(int nCode, WPARAM wParam, LPARAM lParam)
{
    if (nCode >= 0)
    {
        HWND hwnd = (HWND)wParam;

        // 1. Сворачивание / Разворачивание
        if (nCode == HCBT_MINMAX)
        {
            int swCode = (int)lParam;
            if (swCode >= 0 && swCode < 12)
            {
                LogToHostAsync(swCode, hwnd);
                if (g_BlockedOps[swCode]) return 1; // Блокируем
            }
        }

        // 2. Перемещение и изменение размеров мышью (Безопасный метод через стили)
        if (nCode == HCBT_MOVESIZE)
        {
            int currentCode = 12; // По умолчанию Move
            
            LONG_PTR style = GetWindowLongPtrW(hwnd, GWL_STYLE);
            // Если у окна есть рамка для изменения размеров (WS_THICKFRAME), 
            // велика вероятность, что его ресайзят, а не просто двигают.
            if ((style & WS_THICKFRAME) && (GetAsyncKeyState(VK_LBUTTON) & 0x8000))
            {
                currentCode = 13; // Трактуем как Size
            }

            LogToHostAsync(currentCode, hwnd);
            if (g_BlockedOps[currentCode]) return 1; // Замораживает действие
        }
    }
    return CallNextHookEx(NULL, nCode, wParam, lParam);
}

// ИСПРАВЛЕНО: Вместо CallWndProc используем GetMsgProc (WH_GETMESSAGE)
extern "C" __declspec(dllexport) LRESULT CALLBACK GetMsgProc(int nCode, WPARAM wParam, LPARAM lParam)
{
    // PM_REMOVE означает, что сообщение извлекается из очереди, обрабатываем только один раз
    if (nCode >= 0 && wParam == PM_REMOVE && lParam)
    {
        MSG* pMsg = reinterpret_cast<MSG*>(lParam);
        if (pMsg)
        {
            // 3. Обработка закрытия окон (14)
            if (pMsg->message == WM_CLOSE)
            {
                LogToHostAsync(14, pMsg->hwnd);
                if (g_BlockedOps[14]) 
                {
                    pMsg->message = WM_NULL; // ТЕПЕРЬ ЭТО ЛЕГАЛЬНО И РАБОТАЕТ
                }
            }

            // 4. Программный показ / скрытие через сообщения (15)
            if (pMsg->message == WM_SHOWWINDOW)
            {
                LogToHostAsync(15, pMsg->hwnd);
                if (g_BlockedOps[15]) 
                {
                    pMsg->message = WM_NULL; // ТЕПЕРЬ ЭТО ЛЕГАЛЬНО И РАБОТАЕТ
                }
            }
        }
    }
    return CallNextHookEx(NULL, nCode, wParam, lParam);
}

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(hinst);
    return TRUE;
}
