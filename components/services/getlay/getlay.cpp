#include <windows.h>
#include <imm.h>
#include <iostream>
#include <iomanip>
#include <sstream>
#include <string>

#pragma comment(lib, "imm32.lib")

HKL GetActualHKL() {
    HWND hwnd = GetForegroundWindow();
    if (!hwnd) return nullptr;

    // 1. Для консольных окон (cmd / PowerShell)
    wchar_t className[64] = { 0 };
    GetClassNameW(hwnd, className, 64);

    if (wcscmp(className, L"ConsoleWindowClass") == 0) {
        HWND imeWnd = ImmGetDefaultIMEWnd(hwnd);
        if (imeWnd) {
            DWORD imeThread = GetWindowThreadProcessId(imeWnd, nullptr);
            HKL hkl = GetKeyboardLayout(imeThread);
            if (hkl) return hkl;
        }
    }

    // 2. Для Windows Terminal, UWP и обычных окон
    GUITHREADINFO gti = { sizeof(GUITHREADINFO) };
    if (GetGUIThreadInfo(0, &gti)) {
        HWND targetWnd = gti.hwndFocus ? gti.hwndFocus : gti.hwndActive;
        if (targetWnd) {
            DWORD threadId = GetWindowThreadProcessId(targetWnd, nullptr);
            HKL hkl = GetKeyboardLayout(threadId);
            if (hkl) return hkl;
        }
    }

    // 3. Резерв
    DWORD fgThread = GetWindowThreadProcessId(hwnd, nullptr);
    return GetKeyboardLayout(fgThread);
}

std::string GetLanguageName(LANGID langId) {
    wchar_t wName[128] = { 0 };
    LCID lcid = MAKELCID(langId, SORT_DEFAULT);

    // Получаем имя языка на английском (например, "English", "Russian")
    if (GetLocaleInfoW(lcid, LOCALE_SENGLISHLANGUAGENAME, wName, 128) > 0) {
        int size = WideCharToMultiByte(CP_UTF8, 0, wName, -1, nullptr, 0, nullptr, nullptr);
        if (size > 0) {
            std::string utf8Name(size - 1, '\0');
            WideCharToMultiByte(CP_UTF8, 0, wName, -1, &utf8Name[0], size, nullptr, nullptr);
            return utf8Name;
        }
    }
    return "Unknown";
}

std::string FormatLayoutJson(HKL hkl) {
    LANGID langId = LOWORD(hkl);
    std::string name = GetLanguageName(langId);

    std::ostringstream oss;
    oss << "{\"Name\": \"" << name << "\", "
        << "\"HKL\": \"0x" << std::hex << std::uppercase << std::setw(16) << std::setfill('0') << reinterpret_cast<uintptr_t>(hkl) << "\", "
        << "\"ID\": \"0x" << std::hex << std::uppercase << std::setw(4) << std::setfill('0') << langId << "\"}";

    return oss.str();
}

int main() {
    HKL lastHkl = nullptr;

    while (true) {
        HKL currentHkl = GetActualHKL();

        // Выводим только если HKL валидный и изменился с прошлого раза
        if (currentHkl != nullptr && currentHkl != lastHkl) {
            lastHkl = currentHkl;
            std::cout << FormatLayoutJson(currentHkl) << std::endl;
        }

        Sleep(100); // Опрос раз в 100 мс практически не нагружает CPU
    }

    return 0;
}
