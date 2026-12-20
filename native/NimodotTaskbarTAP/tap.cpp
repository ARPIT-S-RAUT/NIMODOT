// NimodotTaskbarTAP.dll — Native Windows 11 XAML Diagnostics TAP for NIMODOT
// Hooks Taskbar.TaskbarFrame -> BackgroundFill / BackgroundStroke inside explorer.exe
// via InitializeXamlDiagnosticsEx + IVisualTreeServiceCallback2.
// Controlled lock-free from Python via shared memory "Local\\NIMODOT_TASKBAR_STATE".
//
// Build (MSVC + Windows SDK):
//   cl /std:c++17 /O2 /EHsc /MD /LD /DUNICODE /D_UNICODE tap.cpp /link /DEF:tap.def /OUT:NimodotTaskbarTAP.dll ole32.lib oleaut32.lib runtimeobject.lib user32.lib kernel32.lib uuid.lib

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <unknwn.h>
#include <ocidl.h>
#include <xamlom.h>
#include <roapi.h>
#include <winstring.h>
#include <wrl/client.h>
#include <wrl/implements.h>
#include <windows.foundation.h>
#include <windows.ui.h>
#include <windows.ui.core.h>
#include <windows.ui.xaml.h>
#include <windows.ui.xaml.controls.h>
#include <windows.ui.xaml.media.h>
#include <windows.ui.xaml.shapes.h>

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cwctype>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

using Microsoft::WRL::ComPtr;
using Microsoft::WRL::Make;
using Microsoft::WRL::RuntimeClass;
using Microsoft::WRL::RuntimeClassFlags;
using Microsoft::WRL::ClassicCom;

// {8E7F6B41-3C2A-4D9E-B18F-7A5C2E9D4011}
static const CLSID CLSID_NimodotTaskbarTAP = {
    0x8E7F6B41, 0x3C2A, 0x4D9E, { 0xB1, 0x8F, 0x7A, 0x5C, 0x2E, 0x9D, 0x40, 0x11 }
};

static const wchar_t* kSharedMemName = L"Local\\NIMODOT_TASKBAR_STATE";
static const uint32_t kStateMagic = 0x4E494D4F; // 'NIMO'

#pragma pack(push, 1)
struct TaskbarSharedState {
    uint32_t magic;
    uint32_t version;
    uint32_t seq;
    uint32_t mode;      // 0=normal, 1=clear, 2=blur, 3=acrylic, 4=opaque
    uint8_t  r;
    uint8_t  g;
    uint8_t  b;
    uint8_t  a;
    uint32_t flags;     // bit0=active, bit1=restore, bit2=taskbar, bit3=start, bit4=control_center, bit5=tray_overflow
    uint32_t reserved[2];
};
#pragma pack(pop)

static std::atomic<long> g_dllRefCount{ 0 };
static std::atomic<uint8_t> g_hostKind{ 0 }; // 0=unknown, 1=explorer, 2=start, 3=control
static std::atomic<int> g_diagLogged{ 0 };

static void TapLog(const char* msg) {
    wchar_t tmp[MAX_PATH]{};
    DWORD n = GetTempPathW(MAX_PATH, tmp);
    if (!n || n >= MAX_PATH - 32) return;
    std::wstring path(tmp);
    path += L"nimodot_tap.log";
    HANDLE h = CreateFileW(path.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                           nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return;
    LARGE_INTEGER sz{};
    if (GetFileSizeEx(h, &sz) && sz.QuadPart > 128 * 1024) {
        CloseHandle(h);
        return;
    }
    DWORD written = 0;
    std::string line = std::string(msg) + "\r\n";
    WriteFile(h, line.c_str(), static_cast<DWORD>(line.size()), &written, nullptr);
    CloseHandle(h);
}

static bool ReadSharedState(TaskbarSharedState& out) {
    HANDLE hMap = OpenFileMappingW(FILE_MAP_READ, FALSE, kSharedMemName);
    if (!hMap) return false;
    void* view = MapViewOfFile(hMap, FILE_MAP_READ, 0, 0, sizeof(TaskbarSharedState));
    if (!view) {
        CloseHandle(hMap);
        return false;
    }
    memcpy(&out, view, sizeof(TaskbarSharedState));
    UnmapViewOfFile(view);
    CloseHandle(hMap);
    return out.magic == kStateMagic;
}

static HRESULT CreateSolidBrush(BYTE a, BYTE r, BYTE g, BYTE b,
                                ABI::Windows::UI::Xaml::Media::IBrush** ppBrush) {
    if (!ppBrush) return E_POINTER;
    *ppBrush = nullptr;

    HSTRING hClass = nullptr;
    const wchar_t* name = RuntimeClass_Windows_UI_Xaml_Media_SolidColorBrush;
    HRESULT hr = WindowsCreateString(name, static_cast<UINT32>(wcslen(name)), &hClass);
    if (FAILED(hr)) return hr;

    ComPtr<ABI::Windows::UI::Xaml::Media::ISolidColorBrushFactory> factory;
    hr = RoGetActivationFactory(hClass, IID_PPV_ARGS(&factory));
    WindowsDeleteString(hClass);
    if (FAILED(hr) || !factory) return hr;

    ABI::Windows::UI::Color color{};
    color.A = a;
    color.R = r;
    color.G = g;
    color.B = b;

    ComPtr<ABI::Windows::UI::Xaml::Media::ISolidColorBrush> solid;
    hr = factory->CreateInstanceWithColor(color, &solid);
    if (FAILED(hr) || !solid) return hr;

    return solid.CopyTo(ppBrush);
}

struct ElemNode {
    InstanceHandle parent = 0;
    std::wstring type;
    std::wstring name;
};

enum TargetKind : uint8_t {
    KindTaskbar = 1,
    KindStartMenu = 2,
    KindControlCenter = 3,
    KindTrayOverflow = 4,
};

struct TrackedTarget {
    InstanceHandle handle = 0;
    TargetKind kind = KindTaskbar;
    bool isStroke = false;
    bool saved = false;
    double origOpacity = 1.0;
    bool hasShapeFill = false;
    bool hasPanelBg = false;
    bool hasBorderBg = false;
    ComPtr<ABI::Windows::UI::Xaml::Media::IBrush> origBrush;
};

class NimodotVisualTreeWatcher;

class ApplyStateHandler final
    : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                          ABI::Windows::UI::Core::IDispatchedHandler> {
public:
    ApplyStateHandler(ComPtr<NimodotVisualTreeWatcher> owner, TaskbarSharedState state)
        : m_owner(std::move(owner)), m_state(state) {}

    HRESULT STDMETHODCALLTYPE Invoke() override;

private:
    ComPtr<NimodotVisualTreeWatcher> m_owner;
    TaskbarSharedState m_state;
};

class NimodotVisualTreeWatcher final
    : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                          IObjectWithSite,
                          IVisualTreeServiceCallback2> {
public:
    NimodotVisualTreeWatcher() { g_dllRefCount++; }
    ~NimodotVisualTreeWatcher() {
        StopWatcher();
        g_dllRefCount--;
    }

    // IObjectWithSite
    HRESULT STDMETHODCALLTYPE SetSite(IUnknown* pUnkSite) override {
        if (!pUnkSite) {
            StopWatcher();
            if (m_treeService) {
                m_treeService->UnadviseVisualTreeChange(this);
            }
            m_treeService.Reset();
            m_diagnostics.Reset();
            m_site.Reset();
            TapLog("SetSite(nullptr) cleaned up");
            return S_OK;
        }

        m_site = pUnkSite;
        HRESULT hr = pUnkSite->QueryInterface(IID_PPV_ARGS(&m_diagnostics));
        if (FAILED(hr)) {
            TapLog("QI IXamlDiagnostics failed");
            return hr;
        }
        hr = pUnkSite->QueryInterface(IID_PPV_ARGS(&m_treeService));
        if (FAILED(hr)) {
            TapLog("QI IVisualTreeService failed");
            return hr;
        }

        hr = m_treeService->AdviseVisualTreeChange(this);
        if (FAILED(hr)) {
            char buf[96]{};
            sprintf_s(buf, "AdviseVisualTreeChange failed hr=0x%08X", static_cast<unsigned>(hr));
            TapLog(buf);
            return hr;
        }

        TapLog("AdviseVisualTreeChange succeeded — watching Taskbar.TaskbarFrame");
        StartWatcher();
        return S_OK;
    }

    HRESULT STDMETHODCALLTYPE GetSite(REFIID riid, void** ppvSite) override {
        if (!ppvSite) return E_POINTER;
        *ppvSite = nullptr;
        if (!m_site) return E_FAIL;
        return m_site->QueryInterface(riid, ppvSite);
    }

    // IVisualTreeServiceCallback
    HRESULT STDMETHODCALLTYPE OnVisualTreeChange(
        ParentChildRelation relation,
        VisualElement element,
        VisualMutationType mutationType) override {

        if (mutationType == Add) {
            std::wstring typeStr = element.Type ? element.Type : L"";
            std::wstring nameStr = element.Name ? element.Name : L"";

            bool match = false;
            bool isStroke = false;
            TargetKind kind = KindTaskbar;

            {
                std::lock_guard<std::mutex> lock(m_mutex);
                m_nodes[element.Handle] = ElemNode{ relation.Parent, typeStr, nameStr };

                const bool isBgName =
                    nameStr == L"BackgroundFill" ||
                    nameStr == L"BackgroundStroke" ||
                    nameStr == L"AcrylicOverlay" ||
                    nameStr == L"AcrylicBorder" ||
                    nameStr == L"BackgroundBorder" ||
                    nameStr == L"TopLevelWindowBorder" ||
                    nameStr == L"InnerBorder" ||
                    nameStr == L"OuterBorder" ||
                    nameStr == L"StartMenuBackground" ||
                    nameStr == L"BackgroundControl" ||
                    nameStr == L"SurfaceBackground" ||
                    nameStr == L"ShadowBorder" ||
                    (g_hostKind.load() != 1 && nameStr == L"Background");

                if (g_hostKind.load() >= 2 && !nameStr.empty() && g_diagLogged.load() < 30) {
                    if (typeStr.find(L"Rectangle") != std::wstring::npos ||
                        typeStr.find(L"Border") != std::wstring::npos ||
                        typeStr.find(L"Grid") != std::wstring::npos) {
                        g_diagLogged++;
                        char dbuf[220]{};
                        sprintf_s(dbuf, "Host=%u elem: name=%ls type=%ls",
                                  static_cast<unsigned>(g_hostKind.load()), nameStr.c_str(), typeStr.c_str());
                        TapLog(dbuf);
                    }
                }

                if (isBgName) {
                    TargetKind detected = DetectShellKindLocked(element.Handle);
                    if (detected == 0 && g_hostKind.load() >= 2) {
                        detected = static_cast<TargetKind>(g_hostKind.load());
                    }
                    if (detected != 0) {
                        match = true;
                        kind = detected;
                        isStroke = (nameStr == L"BackgroundStroke" || nameStr == L"BackgroundBorder" ||
                                    nameStr == L"InnerBorder" || nameStr == L"OuterBorder");
                    }
                }
            }

            if (match) {
                char buf[192]{};
                sprintf_s(buf, "Matched kind=%u element: %ls (%ls)",
                          static_cast<unsigned>(kind), nameStr.c_str(), typeStr.c_str());
                TapLog(buf);

                {
                    std::lock_guard<std::mutex> lock(m_mutex);
                    bool exists = false;
                    for (auto& t : m_targets) {
                        if (t.handle == element.Handle) {
                            exists = true;
                            break;
                        }
                    }
                    if (!exists) {
                        TrackedTarget tt;
                        tt.handle = element.Handle;
                        tt.kind = kind;
                        tt.isStroke = isStroke;
                        m_targets.push_back(tt);
                    }
                }

                CacheDispatcher(element.Handle);

                TaskbarSharedState st{};
                if (ReadSharedState(st) && (st.flags & 1)) {
                    ApplyTarget(element.Handle, kind, isStroke, st);
                }
            }
        } else if (mutationType == Remove) {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_nodes.erase(element.Handle);
            for (auto it = m_targets.begin(); it != m_targets.end(); ) {
                if (it->handle == element.Handle) {
                    it = m_targets.erase(it);
                } else {
                    ++it;
                }
            }
        }

        return S_OK;
    }

    // IVisualTreeServiceCallback2
    HRESULT STDMETHODCALLTYPE OnElementStateChanged(
        InstanceHandle,
        VisualElementState,
        LPCWSTR) override {
        return S_OK;
    }

    void ApplyAllOnUIThread(const TaskbarSharedState& st) {
        struct Item { InstanceHandle h; TargetKind kind; bool isStroke; };
        std::vector<Item> copy;
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            copy.reserve(m_targets.size());
            for (const auto& t : m_targets) {
                copy.push_back(Item{ t.handle, t.kind, t.isStroke });
            }
        }
        for (const auto& it : copy) {
            ApplyTarget(it.h, it.kind, it.isStroke, st);
        }
    }

private:
    TargetKind DetectShellKindLocked(InstanceHandle h) const {
        InstanceHandle cur = h;
        for (int depth = 0; depth < 32 && cur != 0; ++depth) {
            auto it = m_nodes.find(cur);
            if (it == m_nodes.end()) break;
            const auto& tp = it->second.type;
            const auto& nm = it->second.name;
            if (tp.find(L"Overflow") != std::wstring::npos || nm.find(L"Overflow") != std::wstring::npos) {
                return KindTrayOverflow;
            }
            if (tp.find(L"StartMenu") != std::wstring::npos || tp.find(L"StartDocked") != std::wstring::npos) {
                return KindStartMenu;
            }
            if (tp.find(L"ControlCenter") != std::wstring::npos ||
                tp.find(L"QuickActions") != std::wstring::npos ||
                tp.find(L"ActionCenter") != std::wstring::npos) {
                return KindControlCenter;
            }
            if (tp.find(L"Taskbar") != std::wstring::npos) {
                return KindTaskbar;
            }
            cur = it->second.parent;
        }
        return static_cast<TargetKind>(0);
    }

    static bool IsKindEnabled(TargetKind kind, uint32_t flags) {
        // Default legacy callers (no category bits set) to Taskbar only
        bool hasCategoryBits = (flags & (4 | 8 | 16 | 32)) != 0;
        if (!hasCategoryBits) return kind == KindTaskbar;
        if (kind == KindTaskbar) return (flags & 4) != 0;
        if (kind == KindStartMenu) return (flags & 8) != 0;
        if (kind == KindControlCenter) return (flags & 16) != 0;
        if (kind == KindTrayOverflow) return (flags & 32) != 0;
        return false;
    }

    void CacheDispatcher(InstanceHandle handle) {
        if (!m_diagnostics) return;
        ComPtr<IInspectable> insp;
        if (FAILED(m_diagnostics->GetIInspectableFromHandle(handle, &insp)) || !insp) return;
        ComPtr<ABI::Windows::UI::Xaml::IDependencyObject> depObj;
        if (FAILED(insp.As(&depObj)) || !depObj) return;
        ComPtr<ABI::Windows::UI::Core::ICoreDispatcher> disp;
        if (SUCCEEDED(depObj->get_Dispatcher(&disp)) && disp) {
            std::lock_guard<std::mutex> lock(m_mutex);
            m_dispatcher = disp;
        }
    }

    void ApplyTarget(InstanceHandle handle, TargetKind kind, bool isStroke, const TaskbarSharedState& st) {
        if (!m_diagnostics) return;
        ComPtr<IInspectable> insp;
        if (FAILED(m_diagnostics->GetIInspectableFromHandle(handle, &insp)) || !insp) return;

        ComPtr<ABI::Windows::UI::Xaml::IUIElement> uiEl;
        ComPtr<ABI::Windows::UI::Xaml::Shapes::IShape> shape;
        ComPtr<ABI::Windows::UI::Xaml::Controls::IPanel> panel;
        ComPtr<ABI::Windows::UI::Xaml::Controls::IBorder> border;
        insp.As(&uiEl);
        insp.As(&shape);
        insp.As(&panel);
        insp.As(&border);

        // Snapshot original values once for clean Restore/Normal
        ComPtr<ABI::Windows::UI::Xaml::Media::IBrush> origBrush;
        double origOpacity = 1.0;
        bool restore = (st.mode == 0) || (st.flags & 2) || !IsKindEnabled(kind, st.flags);
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            for (auto& t : m_targets) {
                if (t.handle != handle) continue;
                if (!t.saved) {
                    if (uiEl) uiEl->get_Opacity(&t.origOpacity);
                    if (shape) {
                        if (SUCCEEDED(shape->get_Fill(&t.origBrush))) {
                            t.hasShapeFill = true;
                        }
                    } else if (border) {
                        if (SUCCEEDED(border->get_Background(&t.origBrush))) {
                            t.hasBorderBg = true;
                        }
                    } else if (panel) {
                        if (SUCCEEDED(panel->get_Background(&t.origBrush))) {
                            t.hasPanelBg = true;
                        }
                    }
                    t.saved = true;
                }
                origBrush = t.origBrush;
                origOpacity = t.origOpacity;
                break;
            }
        }

        if (restore) {
            if (uiEl) uiEl->put_Opacity(origOpacity);
            if (shape && origBrush) shape->put_Fill(origBrush.Get());
            else if (border && origBrush) border->put_Background(origBrush.Get());
            else if (panel && origBrush) panel->put_Background(origBrush.Get());
            return;
        }

        if (isStroke) {
            double strokeOp = 0.0;
            if (st.mode == 1) strokeOp = 0.0;       // Clear
            else if (st.mode == 2) strokeOp = 0.16; // Blur
            else if (st.mode == 3) strokeOp = 0.22; // Acrylic
            else if (st.mode == 4) strokeOp = 1.0;  // Opaque
            if (uiEl) uiEl->put_Opacity(strokeOp);
            return;
        }

        auto applyBrush = [&](ABI::Windows::UI::Xaml::Media::IBrush* brush) {
            if (shape) shape->put_Fill(brush);
            else if (border) border->put_Background(brush);
            else if (panel) panel->put_Background(brush);
        };

        // BackgroundFill / AcrylicBorder / AcrylicOverlay / BackgroundBorder
        if (st.mode == 1) {
            // Clear: fully transparent fill & opacity
            ComPtr<ABI::Windows::UI::Xaml::Media::IBrush> clearBrush;
            if (SUCCEEDED(CreateSolidBrush(0, 0, 0, 0, &clearBrush)) && clearBrush) {
                applyBrush(clearBrush.Get());
            }
            if (uiEl) uiEl->put_Opacity(0.0);
        } else if (st.mode == 2 || st.mode == 3) {
            // Blur / Acrylic: semi-transparent XAML tint so Shell_TrayWnd backdrop shines through
            BYTE a = st.mode == 2 ? (st.a > 120 ? 120 : st.a) : (st.a > 185 ? 185 : st.a);
            if (a < 10) a = 10;
            ComPtr<ABI::Windows::UI::Xaml::Media::IBrush> tintBrush;
            if (SUCCEEDED(CreateSolidBrush(a, st.r, st.g, st.b, &tintBrush)) && tintBrush) {
                applyBrush(tintBrush.Get());
            }
            if (uiEl) uiEl->put_Opacity(1.0);
        } else if (st.mode == 4) {
            // Opaque
            ComPtr<ABI::Windows::UI::Xaml::Media::IBrush> solidBrush;
            if (SUCCEEDED(CreateSolidBrush(255, st.r, st.g, st.b, &solidBrush)) && solidBrush) {
                applyBrush(solidBrush.Get());
            }
            if (uiEl) uiEl->put_Opacity(1.0);
        }
    }

    void StartWatcher() {
        bool expected = false;
        if (!m_running.compare_exchange_strong(expected, true)) return;
        m_watcher = std::thread([this]() {
            RoInitialize(RO_INIT_MULTITHREADED);
            uint32_t lastSeq = 0xFFFFFFFF;
            while (m_running.load()) {
                TaskbarSharedState st{};
                if (ReadSharedState(st) && st.seq != lastSeq) {
                    lastSeq = st.seq;
                    ComPtr<ABI::Windows::UI::Core::ICoreDispatcher> disp;
                    {
                        std::lock_guard<std::mutex> lock(m_mutex);
                        disp = m_dispatcher;
                    }
                    if (disp) {
                        ComPtr<NimodotVisualTreeWatcher> self(this);
                        auto handler = Make<ApplyStateHandler>(self, st);
                        ComPtr<ABI::Windows::Foundation::IAsyncAction> act;
                        disp->RunAsync(ABI::Windows::UI::Core::CoreDispatcherPriority_Normal,
                                       handler.Get(), &act);
                    }
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(80));
            }
            RoUninitialize();
        });
    }

    void StopWatcher() {
        m_running.store(false);
        if (m_watcher.joinable()) {
            m_watcher.join();
        }
    }

    ComPtr<IUnknown> m_site;
    ComPtr<IXamlDiagnostics> m_diagnostics;
    ComPtr<IVisualTreeService> m_treeService;
    ComPtr<ABI::Windows::UI::Core::ICoreDispatcher> m_dispatcher;

    std::mutex m_mutex;
    std::unordered_map<InstanceHandle, ElemNode> m_nodes;
    std::vector<TrackedTarget> m_targets;

    std::atomic<bool> m_running{ false };
    std::thread m_watcher;
};

HRESULT STDMETHODCALLTYPE ApplyStateHandler::Invoke() {
    if (m_owner) {
        m_owner->ApplyAllOnUIThread(m_state);
    }
    return S_OK;
}

class NimodotTAPClassFactory final
    : public RuntimeClass<RuntimeClassFlags<ClassicCom>, IClassFactory> {
public:
    NimodotTAPClassFactory() { g_dllRefCount++; }
    ~NimodotTAPClassFactory() { g_dllRefCount--; }

    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* pUnkOuter, REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = nullptr;
        if (pUnkOuter) return CLASS_E_NOAGGREGATION;
        auto obj = Make<NimodotVisualTreeWatcher>();
        if (!obj) return E_OUTOFMEMORY;
        return obj.CopyTo(riid, ppv);
    }

    HRESULT STDMETHODCALLTYPE LockServer(BOOL fLock) override {
        if (fLock) g_dllRefCount++;
        else g_dllRefCount--;
        return S_OK;
    }
};

extern "C" HRESULT STDMETHODCALLTYPE DllGetClassObject(REFCLSID rclsid, REFIID riid, LPVOID* ppv) {
    if (!ppv) return E_POINTER;
    *ppv = nullptr;
    if (rclsid != CLSID_NimodotTaskbarTAP) return CLASS_E_CLASSNOTAVAILABLE;
    auto factory = Make<NimodotTAPClassFactory>();
    if (!factory) return E_OUTOFMEMORY;
    return factory.CopyTo(riid, ppv);
}

extern "C" HRESULT STDMETHODCALLTYPE DllCanUnloadNow() {
    return g_dllRefCount.load() == 0 ? S_OK : S_FALSE;
}

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        wchar_t exePath[MAX_PATH]{};
        GetModuleFileNameW(nullptr, exePath, MAX_PATH);
        std::wstring low(exePath);
        for (auto& ch : low) ch = towlower(ch);
        if (low.find(L"startmenuexperiencehost") != std::wstring::npos) {
            g_hostKind.store(KindStartMenu);
            TapLog("NimodotTaskbarTAP v2 attached to StartMenuExperienceHost.exe");
        } else if (low.find(L"shellexperiencehost") != std::wstring::npos) {
            g_hostKind.store(KindControlCenter);
            TapLog("NimodotTaskbarTAP v2 attached to ShellExperienceHost.exe");
        } else {
            g_hostKind.store(KindTaskbar);
            TapLog("NimodotTaskbarTAP v2 attached to explorer.exe");
        }
    }
    return TRUE;
}
