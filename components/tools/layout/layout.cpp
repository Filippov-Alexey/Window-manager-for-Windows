#include <windows.h>
#include <iostream>
#include <string>
#include <vector>
#include <unordered_set>
#include <algorithm>
#include <sstream>

// Очистка строки от пробелов и кавычек (' и ")
std::string CleanString(const std::string& str) {
    size_t start = str.find_first_not_of(" \t\r\n'\"");
    if (start == std::string::npos) return "";
    size_t end = str.find_last_not_of(" \t\r\n'\"");
    return str.substr(start, end - start + 1);
}

// Безопасный парсинг числа (DEC или HEX с 0x)
unsigned long long ParseNumber(const std::string& raw) {
    std::string clean = CleanString(raw);
    if (clean.empty()) {
        throw std::invalid_argument("empty numeric argument");
    }
    return std::stoull(clean, nullptr, 0);
}

// Приведение ключа к нижнему регистру и замена '-' на '/'
std::string NormalizeFlag(std::string flag) {
    flag = CleanString(flag);
    std::transform(flag.begin(), flag.end(), flag.begin(), ::tolower);
    if (!flag.empty() && flag[0] == '-') {
        flag[0] = '/';
    }
    return flag;
}

// Отправка раскладки конкретному окну и его элементу в фокусе
bool SendLayoutToWindow(HWND hwnd, LPARAM hkl) {
    if (!hwnd || !IsWindow(hwnd)) return false;

    bool ok = PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, hkl) != 0;

    DWORD threadId = GetWindowThreadProcessId(hwnd, nullptr);
    GUITHREADINFO gti{};
    gti.cbSize = sizeof(GUITHREADINFO);
    if (GetGUIThreadInfo(threadId, &gti) && gti.hwndFocus && gti.hwndFocus != hwnd) {
        PostMessageW(gti.hwndFocus, WM_INPUTLANGCHANGEREQUEST, 0, hkl);
    }

    return ok;
}

struct BroadcastContext {
    LPARAM hkl;
    const std::unordered_set<HWND>* excluded;
    int sentCount;
};

BOOL CALLBACK EnumWindowsProc(HWND hwnd, LPARAM lParam) {
    auto* ctx = reinterpret_cast<BroadcastContext*>(lParam);

    if (!IsWindowVisible(hwnd)) return TRUE;

    // Пропускаем окна из списка исключений
    if (ctx->excluded->count(hwnd) > 0) {
        return TRUE;
    }

    if (SendLayoutToWindow(hwnd, ctx->hkl)) {
        ctx->sentCount++;
    }
    return TRUE;
}

void PrintUsage() {
    std::cout << "Usage:\n"
              << "  l.exe /all /hkl <hkl> [/exc <hwnd1> [/exc <hwnd2>...]]\n"
              << "  l.exe /hwnd <hwnd> /hkl <hkl>\n\n"
              << "Examples:\n"
              << "  l.exe /all /hkl 0x04190419\n"
              << "  l.exe /all /hkl 0x04190419 /exc 1575516 /exc 0x001A0B2C\n"
              << "  l.exe /all /hkl 0x04190419 /exc 1575516,0x001A0B2C\n"
              << "  l.exe /hwnd 1575516 /hkl 0x04090409\n";
}

int main(int argc, char* argv[]) {
    if (argc < 2) {
        PrintUsage();
        return 1;
    }

    bool modeAll = false;
    bool hasHwnd = false;
    bool hasHkl = false;
    HWND targetHwnd = nullptr;
    LPARAM targetHkl = 0;
    std::unordered_set<HWND> excludedHwnds;

    try {
        for (int i = 1; i < argc; ++i) {
            std::string arg = NormalizeFlag(argv[i]);

            if (arg == "/?" || arg == "/help" || arg == "/h") {
                PrintUsage();
                return 0;
            }
            else if (arg == "/all") {
                modeAll = true;
            }
            else if (arg == "/hwnd") {
                if (i + 1 >= argc) throw std::invalid_argument("missing value for /hwnd");
                targetHwnd = reinterpret_cast<HWND>(ParseNumber(argv[++i]));
                hasHwnd = true;
            }
            else if (arg == "/hkl") {
                if (i + 1 >= argc) throw std::invalid_argument("missing value for /hkl");
                targetHkl = static_cast<LPARAM>(ParseNumber(argv[++i]));
                hasHkl = true;
            }
            else if (arg == "/exc") {
                if (i + 1 >= argc) throw std::invalid_argument("missing value for /exc");
                std::string rawList = CleanString(argv[++i]);

                // Поддержка списка через запятую: /exc 123,456
                std::stringstream ss(rawList);
                std::string item;
                while (std::getline(ss, item, ',')) {
                    if (!CleanString(item).empty()) {
                        HWND exHwnd = reinterpret_cast<HWND>(ParseNumber(item));
                        excludedHwnds.insert(exHwnd);
                    }
                }
            }
            else {
                throw std::invalid_argument("unknown argument: " + std::string(argv[i]));
            }
        }

        // Валидация комбинации флагов
        if (!hasHkl) {
            std::cerr << "Error: /hkl parameter is required.\n";
            return 1;
        }
        if (!modeAll && !hasHwnd) {
            std::cerr << "Error: specify either /all or /hwnd <hwnd>.\n";
            return 1;
        }
        if (modeAll && hasHwnd) {
            std::cerr << "Error: /all and /hwnd cannot be used together.\n";
            return 1;
        }

        // Выполнение: режим /all
        if (modeAll) {
            HWND fg = GetForegroundWindow();
            if (fg && excludedHwnds.count(fg) == 0) {
                SendLayoutToWindow(fg, targetHkl);
            }

            BroadcastContext ctx{ targetHkl, &excludedHwnds, 0 };
            EnumWindows(EnumWindowsProc, reinterpret_cast<LPARAM>(&ctx));

            std::cout << "Success: Broadcast sent to " << ctx.sentCount << " window(s)";
            if (!excludedHwnds.empty()) {
                std::cout << " (excluded: " << excludedHwnds.size() << ")";
            }
            std::cout << ".\n";
            return 0;
        }

        // Выполнение: режим /hwnd
        if (IsWindow(targetHwnd)) {
            if (SendLayoutToWindow(targetHwnd, targetHkl)) {
                std::cout << "Success: Layout change request sent to HWND " 
                          << reinterpret_cast<unsigned long long>(targetHwnd) << ".\n";
                return 0;
            } else {
                std::cerr << "Error: PostMessage failed. Code: " << GetLastError() << "\n";
                return 1;
            }
        } else {
            std::cerr << "Error: Window with HWND " 
                      << reinterpret_cast<unsigned long long>(targetHwnd) << " not found.\n";
            return 1;
        }

    } catch (const std::exception& e) {
        std::cerr << "Argument error: " << e.what() << "\n";
        return 1;
    }
}
