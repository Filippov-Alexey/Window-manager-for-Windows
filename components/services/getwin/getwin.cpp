#include <windows.h>
#include <dwmapi.h>
#include <iostream>
#include <string>
#include <vector>
#include <unordered_set>
#include <cstdio>

#pragma comment(lib, "dwmapi.lib")

static std::string WideToUtf8(const std::wstring &ws)
{
    if (ws.empty()) return std::string();
    int srcLen = static_cast<int>(ws.size());
    int needed = WideCharToMultiByte(CP_UTF8, 0, ws.data(), srcLen, nullptr, 0, nullptr, nullptr);
    if (needed <= 0) return std::string();
    std::string dst(needed, '\0');
    WideCharToMultiByte(CP_UTF8, 0, ws.data(), srcLen, &dst[0], needed, nullptr, nullptr);
    return dst;
}

static std::string EscapeForJSON(const std::string &s)
{
    std::string out;
    out.reserve(static_cast<size_t>(s.size() * 1.2));
    for (unsigned char ch : s) {
        switch (ch) {
            case '\"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b";  break;
            case '\f': out += "\\f";  break;
            case '\n': out += "\\n";  break;
            case '\r': out += "\\r";  break;
            case '\t': out += "\\t";  break;
            default:
                if (ch < 0x20) {
                    char buf[8];
                    sprintf_s(buf, "\\u%04x", ch);
                    out += buf;
                } else {
                    out += static_cast<char>(ch);
                }
        }
    }
    return out;
}

static std::string GetProcessPathFromHwndUtf8(HWND hwnd)
{
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid == 0) return "<unknown>";

    HANDLE h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (h) {
        wchar_t buf[1024];
        DWORD size = 1024;
        if (QueryFullProcessImageNameW(h, 0, buf, &size)) {
            CloseHandle(h);
            return WideToUtf8(std::wstring(buf, size));
        }
        CloseHandle(h);
    }
    return "<unknown>";
}

struct EnumData {
    std::vector<std::string>* items;
    const std::string* filter;
    std::unordered_set<HWND> processed_hwnds;
    HWND foreground_hwnd;
};

bool IsWindowSkippable(HWND hwnd) {
    if (!IsWindowVisible(hwnd)) return true;

    int cloaked = 0;
    if (SUCCEEDED(DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, &cloaked, sizeof(cloaked)))) {
        if (cloaked != 0) return true;
    }

    LONG_PTR exStyle = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
    if (exStyle & WS_EX_TOOLWINDOW) return true;

    wchar_t clsBuf[256];
    if (GetClassNameW(hwnd, clsBuf, 256)) {
        std::wstring cls(clsBuf);
        if (cls == L"Progman" || cls == L"Shell_TrayWnd" ||
            cls == L"Windows.UI.Core.CoreWindow" ||
            cls == L"EdgeUiInputTopWndClass") {
            return true;
        }
    }
    if (GetWindowTextLengthW(hwnd) == 0) return true;

    return false;
}

BOOL CALLBACK EnumWndProc(HWND hwnd, LPARAM lParam) {
    if (IsWindowSkippable(hwnd)) return TRUE;
    EnumData* d = reinterpret_cast<EnumData*>(lParam);

    std::string winType = "normal";
    wchar_t clsCheck[256] = {0};
    GetClassNameW(hwnd, clsCheck, 256);
    std::wstring wclsCheck(clsCheck);

    HWND rootOwner = GetWindow(hwnd, GW_OWNER);
    HWND rootAncestor = GetAncestor(hwnd, GA_ROOTOWNER);
    if (!rootAncestor) {
        rootAncestor = GetAncestor(hwnd, GA_ROOT);
    }

    if (wclsCheck == L"#32770" || rootOwner != NULL || (rootAncestor && rootAncestor != hwnd)) {
        winType = "main";

        HWND curr = hwnd;
        while (HWND nextOwner = GetWindow(curr, GW_OWNER)) {
            if (nextOwner == curr || !IsWindowVisible(nextOwner)) break;
            if (GetWindowLongPtrW(nextOwner, GWL_EXSTYLE) & WS_EX_TOOLWINDOW) break;
            curr = nextOwner;
        }

        if (curr != hwnd) {
            hwnd = curr;
        } else if (rootAncestor && rootAncestor != hwnd && IsWindowVisible(rootAncestor)) {
            hwnd = rootAncestor;
        }

        if (IsWindowSkippable(hwnd)) return TRUE;

        ZeroMemory(clsCheck, sizeof(clsCheck));
        GetClassNameW(hwnd, clsCheck, 256);
        wclsCheck = clsCheck;
    }

    if (d->processed_hwnds.count(hwnd) > 0) {
        return TRUE;
    }
    d->processed_hwnds.insert(hwnd);

    int isActive = 0;
    HWND fg = d->foreground_hwnd;
    if (hwnd == fg) {
        isActive = 1;
    } else if (fg != NULL) {
        HWND fgOwner = GetWindow(fg, GW_OWNER);
        HWND fgAncestor = GetAncestor(fg, GA_ROOTOWNER);
        if (fgOwner == hwnd || fgAncestor == hwnd) {
            isActive = 1;
        } else {
            while (fgOwner != NULL) {
                if (fgOwner == hwnd) {
                    isActive = 1;
                    break;
                }
                HWND next = GetWindow(fgOwner, GW_OWNER);
                if (next == fgOwner) break;
                fgOwner = next;
            }
        }
    }

    wchar_t titleBuf[512] = {0};
    GetWindowTextW(hwnd, titleBuf, 512);
    std::wstring wtitle(titleBuf);
    if (wtitle.empty()) wtitle = wclsCheck;

    std::string titleUtf8 = WideToUtf8(wtitle);
    if (d->filter && !d->filter->empty()) {
        if (titleUtf8.find(*d->filter) == std::string::npos) {
            return TRUE;
        }
    }

    std::string procPathUtf8 = GetProcessPathFromHwndUtf8(hwnd);
    RECT rc = {0};
    if (FAILED(DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, &rc, sizeof(rc)))) {
        GetWindowRect(hwnd, &rc);
    }

    HMONITOR hMonitor = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
    MONITORINFO mi = { sizeof(mi) };
    int isFullscreen = 0;
    if (GetMonitorInfoW(hMonitor, &mi)) {
        if (rc.left <= mi.rcMonitor.left && rc.top <= mi.rcMonitor.top &&
            rc.right >= mi.rcMonitor.right && rc.bottom >= mi.rcMonitor.bottom) {
            isFullscreen = 1;
        }
    }

    HICON hIcon = nullptr;
    DWORD_PTR iconRes = 0;
    if (SendMessageTimeoutW(hwnd, WM_GETICON, ICON_BIG, 0, SMTO_ABORTIFHUNG, 30, &iconRes) && iconRes) {
        hIcon = reinterpret_cast<HICON>(iconRes);
    } else if (SendMessageTimeoutW(hwnd, WM_GETICON, ICON_SMALL, 0, SMTO_ABORTIFHUNG, 30, &iconRes) && iconRes) {
        hIcon = reinterpret_cast<HICON>(iconRes);
    }
    if (!hIcon) hIcon = reinterpret_cast<HICON>(GetClassLongPtrW(hwnd, GCLP_HICON));
    if (!hIcon) hIcon = reinterpret_cast<HICON>(GetClassLongPtrW(hwnd, GCLP_HICONSM));

    std::string dictEntry = "{"
        "\"active\":"   + std::to_string(isActive) + ","
        "\"hwnd\":"     + std::to_string(reinterpret_cast<uintptr_t>(hwnd)) + ","
        "\"hicon\":"    + std::to_string(reinterpret_cast<uintptr_t>(hIcon)) + ","
        "\"title\":\""  + EscapeForJSON(titleUtf8) + "\","
        "\"path\":\""   + EscapeForJSON(procPathUtf8) + "\","
        "\"type\":\""   + winType + "\","
        "\"rect\":["    + std::to_string(rc.left) + "," + std::to_string(rc.top) + "," + std::to_string(rc.right) + "," + std::to_string(rc.bottom) + "],"
        "\"full\":"     + std::to_string(isFullscreen) +
        "}";

    d->items->push_back(dictEntry);
    return TRUE;
}

int wmain(int argc, wchar_t* argv[])
{
    SetConsoleOutputCP(CP_UTF8);

    std::string filterUtf8;
    const std::string* filterPtr = nullptr;
    if (argc > 1) {
        filterUtf8 = WideToUtf8(std::wstring(argv[1]));
        filterPtr = &filterUtf8;
    }

    std::string lastOut = "";

    while (true) {
        std::vector<std::string> items;
        EnumData data{ &items, filterPtr, std::unordered_set<HWND>(), GetForegroundWindow() };
        EnumWindows(EnumWndProc, reinterpret_cast<LPARAM>(&data));

        std::string currentOut = "[";
        for (size_t i = 0; i < items.size(); ++i) {
            currentOut += items[i];
            if (i + 1 < items.size()) currentOut += ", ";
        }
        currentOut += "]";

        if (currentOut != lastOut) {
            std::cout << currentOut << std::endl;
            lastOut = currentOut;
        }

        Sleep(100);
    }

    return 0;
}
