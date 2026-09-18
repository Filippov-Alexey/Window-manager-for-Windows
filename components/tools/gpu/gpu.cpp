#include <windows.h>

typedef int (*nvml_int_f)();
typedef int (*nvml_dev_f)(unsigned int, void**);
typedef int (*nvml_util_f)(void*, void*);
typedef int (*nvml_temp_f)(void*, int, unsigned int*);

struct nvmlUtilization_t { unsigned int gpu; unsigned int memory; };

// Быстрая функция перевода числа в строку вручную
char* uint_to_str(unsigned int val, char* buf) {
    char* p = buf + 15;
    *p = '\0';
    if (val == 0) { *(--p) = '0'; return p; }
    while (val > 0) {
        *(--p) = '0' + (val % 10);
        val /= 10;
    }
    return p;
}

// Новая точка входа вместо main()
void custom_entry() {
    HMODULE h = LoadLibraryA("nvml.dll");
    if (!h) {
        HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
        const char err[] = "{\"error\":\"NVML.dll not found\"}\n";
        DWORD written;
        WriteFile(out, err, sizeof(err) - 1, &written, NULL);
        ExitProcess(1);
    }

    auto init = (nvml_int_f)GetProcAddress(h, "nvmlInit");
    auto getHandle = (nvml_dev_f)GetProcAddress(h, "nvmlDeviceGetHandleByIndex");
    auto getUtil = (nvml_util_f)GetProcAddress(h, "nvmlDeviceGetUtilizationRates");
    auto getTemp = (nvml_temp_f)GetProcAddress(h, "nvmlDeviceGetTemperature");

    if (!init || !getHandle || !getUtil || !getTemp || init() != 0) {
        ExitProcess(1);
    }

    void* device = nullptr;
    if (getHandle(0, &device) != 0) ExitProcess(1);

    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    unsigned int last_t = 0, last_u = 0;

    while (true) {
        nvmlUtilization_t util = {0, 0};
        unsigned int temp = 0;

        if (getUtil(device, &util) == 0 && getTemp(device, 0, &temp) == 0) {
            if (temp != last_t || util.gpu != last_u) {
                // Выделяем буферы фиксированного размера (исправлено)
                char json_buf[128];
                char t_buf[16];
                char u_buf[16];
                
                char* u_str = uint_to_str(util.gpu, u_buf);
                char* t_str = uint_to_str(temp, t_buf);

                int len = 0;
                // Заменяем лямбду на обычный цикл для 100% совместимости без CRT
                const char* s1 = "{\"gpu_load_pct\":";
                while (*s1) json_buf[len++] = *s1++;
                
                while (*u_str) json_buf[len++] = *u_str++;
                
                const char* s2 = ",\"gpu_temp_c\":";
                while (*s2) json_buf[len++] = *s2++;
                
                while (*t_str) json_buf[len++] = *t_str++;
                
                json_buf[len++] = '}';
                json_buf[len++] = '\n';

                DWORD written;
                WriteFile(out, json_buf, len, &written, NULL);

                last_t = temp; 
                last_u = util.gpu;
            }
        }
        
        // Сбрасываем ОЗУ каждый шаг
        typedef BOOL(WINAPI* EWS)(HANDLE);
        HMODULE hPsapi = LoadLibraryA("psapi.dll");
        if (hPsapi) {
            auto ews = (EWS)GetProcAddress(hPsapi, "EmptyWorkingSet");
            if (ews) ews(GetCurrentProcess());
            FreeLibrary(hPsapi);
        }

        Sleep(1000);
    }
}
